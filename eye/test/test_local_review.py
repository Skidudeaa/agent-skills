"""Exercise the installed CLI contract for current-session review and OMC admission."""
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import unittest

from PIL import Image


HERE = Path(__file__).resolve().parent
EYE = HERE.parent / "eye.py"
PAID = HERE.parent / "eye_paid.py"
BRIEF = "Make the action easy to find"


class OfflineReviewTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.network_log = self.root / "network.log"
        # Record Python network attempts even if Eye catches a provider exception and continues.
        (self.root / "sitecustomize.py").write_text(
            "import os, socket, sys\n"
            "def deny_network(event, args):\n"
            "    if event == 'socket.connect' and args[0].family in (socket.AF_INET, socket.AF_INET6):\n"
            "        with open(os.environ['EYE_TEST_NETWORK_LOG'], 'a') as log:\n"
            "            print(args[1], file=log)\n"
            "        raise PermissionError('network disabled by test')\n"
            "sys.addaudithook(deny_network)\n"
        )
        self.env = {**os.environ, "OPENAI_API_KEY": "canary", "GEMINI_API_KEY": "canary",
                    "EYE_OPENAI_BASE": "http://127.0.0.1:9", "EYE_GEMINI_BASE": "http://127.0.0.1:9",
                    "EYE_TEST_NETWORK_LOG": str(self.network_log), "EYE_FEED": str(self.root / "private-feed"),
                    "PYTHONPATH": os.pathsep.join([str(self.root), os.environ.get("PYTHONPATH", "")])}
        self.env.pop("EYE_PROXY", None)

    def packet(self, args, kind, expected_exit=0):
        cmd = [sys.executable, str(EYE), *map(str, args), "--out", str(self.root / "review"), "--brief", BRIEF]
        run = subprocess.run(cmd, cwd=self.root, env=self.env, capture_output=True, text=True, timeout=90)
        self.assertFalse(self.network_log.exists(), "the offline entrypoint tried to open a network connection")
        self.assertEqual(run.returncode, expected_exit, run.stderr)
        report = json.loads(run.stdout)
        self.assertEqual(report["review"]["status"], "awaiting_review")
        self.assertFalse(report.get("models"))
        self.assertFalse(report.get("findings"))
        path = Path(report["review"]["packet"])
        self.assertTrue(path.is_absolute())
        packet = json.loads(path.read_text())
        self.assertEqual(packet["kind"], kind)
        self.assertIn(BRIEF, packet["prompt"])
        self.assertTrue(packet["schema"])
        views = {}
        for view in packet["views"]:
            pixels = []
            for image in view["images"]:
                self.assertTrue(image["label"])
                frame = Path(image["path"])
                self.assertFalse(frame.is_absolute())
                with Image.open(path.parent / frame) as saved:
                    saved.load()
                    pixels.append(saved.convert("RGB").tobytes())
            self.assertTrue(pixels)
            views[view["id"]] = pixels
        return report, views

    def test_screenshot_review_prepares_real_images_for_session(self):
        report, views = self.packet(["review", HERE / "bad_1x.png", "--ref", HERE / "ref_1x.png"], "ui_review")
        self.assertIsNone(report.get("verdict"))
        self.assertEqual(len(views), 1)
        self.assertGreater(len(next(iter(views.values()))), 1)  # full frame and measured crops

    def test_ab_packet_reverses_images_without_casting_a_vote(self):
        report, views = self.packet(["ab", HERE / "ref_1x.png", HERE / "bad_1x.png"], "ui_ab")
        self.assertIsNone(report.get("verdict"))
        self.assertEqual(set(views), {"AB", "BA"})
        self.assertEqual(len(views["AB"]), 2)
        self.assertNotEqual(views["AB"][0], views["AB"][1])
        self.assertEqual(views["AB"], list(reversed(views["BA"])))

    def test_check_review_preserves_the_pixel_verdict(self):
        for file, code, verdict in [("turn2.html", 0, "PASS"), ("turn1.html", 1, "FAIL")]:
            with self.subTest(file=file):
                report, views = self.packet(["check", HERE / "app" / file, "--focus", ".filter-bar",
                                             "--json", "--review"], "ui_check", code)
                self.assertEqual(report["verdict"], verdict)
                self.assertTrue(Path(report["proof"]["png"]).is_file())
                self.assertEqual(len(views), 1)
                clean, tagged = next(iter(views.values()))
                self.assertNotEqual(clean, tagged)

    def test_paid_entrypoint_refuses_a_supervised_session_before_processing(self):
        for marker in ({"OMC_PAIR_ACTIVE": "1"}, {"GOV_STATE_DIR": str(self.root / "night")}):
            with self.subTest(marker=marker):
                run = subprocess.run([sys.executable, str(PAID), "review", str(HERE / "ref_1x.png")],
                                     cwd=self.root, env={**self.env, **marker},
                                     text=True, capture_output=True, timeout=30)
                self.assertEqual(run.returncode, 2)
                self.assertIn("OMC", run.stderr)
                self.assertFalse(self.network_log.exists())
                self.assertFalse((self.root / "eye_out").exists())


class GuardAdmissionTests(unittest.TestCase):
    def test_guard_admits_pixel_and_session_review_commands_but_denies_paid_executable(self):
        override = os.environ.get("EYE_TEST_OMC_GUARD")
        manifest = Path.home() / ".local/share/omc-runtime-kit/active.json"
        if override:
            guard = Path(override)
        elif manifest.is_file():
            guard = Path(json.loads(manifest.read_text())["active_runtime"]) / "subscription_guard.py"
        else:
            self.skipTest("OMC guard unavailable. Set EYE_TEST_OMC_GUARD to run against a source checkout.")
        commands = [
            (EYE, ["measure", "shot.png"]), (EYE, ["check", "page.html"]),
            (EYE, ["check", "page.html", "--review"]), (EYE, ["review", "shot.png"]),
            (EYE, ["ab", "a.png", "b.png"]), (EYE, ["gate"]), (EYE, ["serve"]),
            (PAID, ["review", "shot.png"]), (PAID, ["ab", "a.png", "b.png"]),
            (PAID, ["check", "page.html", "--review"]),
        ]
        for script, args in commands:
            for tool, key, prefix in [("Bash", "command", []), ("exec_command", "cmd", ["python3"])]:
                cmd = shlex.join([*prefix, str(script), *args])
                with self.subTest(command=cmd, tool=tool):
                    hook = {"tool_name": tool, "tool_input": {key: cmd}}
                    run = subprocess.run([sys.executable, str(guard)], input=json.dumps(hook), text=True,
                                         capture_output=True, check=True, timeout=10)
                    decision = json.loads(run.stdout).get("hookSpecificOutput", {}).get("permissionDecision")
                    self.assertEqual(decision, "deny" if script == PAID else None)


if __name__ == "__main__":
    unittest.main()
