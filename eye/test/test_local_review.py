"""Exercise Eye's pixel capture, Codex subscription reviewer and OMC admission."""
import hashlib
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest

from PIL import Image


HERE = Path(__file__).resolve().parent
EYE = HERE.parent / "eye.py"
REVIEWER = HERE.parent / "eye_codex.py"
DESIGN_BAR = HERE.parents[1] / "no-mud" / "references" / "design-bar.md"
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
        self.bin = self.root / "bin"
        self.bin.mkdir()
        fake = self.bin / "codex"
        shutil.copyfile(HERE / "fake_codex.py", fake)
        fake.chmod(0o700)
        self.scenario()
        codex_home = self.root / "codex-home"
        codex_home.mkdir()
        self.reviewer_home = self.root / "fake-home"
        self.reviewer_home.mkdir()
        (codex_home / "config.toml").write_text('model_provider="untrusted_fixture"\nforced_login_method="api"\n')
        keep = ("HOME", "LANG", "TMPDIR", "PLAYWRIGHT_BROWSERS_PATH", "LD_LIBRARY_PATH")
        self.env = {name: os.environ[name] for name in keep if name in os.environ}
        self.env.update(PATH=os.pathsep.join([str(self.bin), os.environ["PATH"]]), CODEX_HOME=str(codex_home),
                        EYE_TEST_NETWORK_LOG=str(self.network_log), EYE_FEED=str(self.root / "private-feed"),
                        PYTHONPATH=str(self.root))
        for key in ("OPENAI_API_KEY", "CODEX_API_KEY", "OPENAI_BASE_URL", "OPENAI_ACCESS_TOKEN",
                    "GEMINI_API_KEY", "ANTHROPIC_API_KEY", "EYE_OPENAI_BASE", "EYE_GEMINI_BASE"):
            self.env[key] = "eye-test-canary"

    def scenario(self, **fields):
        (self.bin / "scenario.json").write_text(json.dumps(fields))

    def calls(self):
        path = self.bin / "calls.jsonl"
        return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []

    def codex(self, packet, *, extra=None):
        run = subprocess.run([sys.executable, str(REVIEWER), str(packet)], cwd=self.root,
                             env={**self.env, "HOME": str(self.reviewer_home), **(extra or {})},
                             text=True, capture_output=True, timeout=30)
        self.assertFalse(self.network_log.exists())
        return run

    def packet(self, args, kind, expected_exit=0):
        cmd = [sys.executable, str(EYE), *map(str, args), "--out", str(self.root / "review"), "--brief", BRIEF]
        run = subprocess.run(cmd, cwd=self.root, env=self.env, capture_output=True, text=True, timeout=90)
        self.assertFalse(self.network_log.exists(), "the offline entrypoint tried to open a network connection")
        self.assertFalse(self.calls(), "packet preparation launched Codex")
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
        self.assertIn(DESIGN_BAR.read_text(encoding="utf-8"), packet["prompt"])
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

    def test_check_review_attaches_the_pre_change_crop(self):
        report, views = self.packet(["check", HERE / "app" / "turn2.html", "--focus", ".filter-bar",
                                     "--ref", HERE / "app" / "turn1.html", "--json", "--review"], "ui_check")
        current, tagged, before = views["current"]
        self.assertNotEqual(current, before)
        self.assertNotEqual(current, tagged)
        with Image.open(Path(report["proof"]["html"]).with_name("before.png")) as proof_before:
            self.assertEqual(before, proof_before.convert("RGB").tobytes())

    def test_account_reviewer_uses_chatgpt_and_receives_pixels_and_schema(self):
        report, _ = self.packet(["check", HERE / "app" / "turn2.html", "--focus", ".filter-bar",
                                 "--json", "--review"], "ui_check")
        packet = Path(report["review"]["packet"])
        run = self.codex(packet)
        self.assertEqual(run.returncode, 0, run.stderr)
        result = json.loads(run.stdout)
        self.assertEqual(json.loads((packet.parent / "codex-review.json").read_text()), result)
        self.assertEqual(result["status"], "complete")
        self.assertEqual(result["reviewer"], "codex-chatgpt")
        self.assertEqual(result["findings"][0]["region"], "#3")
        login, review = self.calls()
        self.assertEqual(login["args"][-2:], ["login", "status"])
        self.assertFalse(login["canaries"] or review["canaries"])
        self.assertEqual(len(review["images"]), 2)
        self.assertIn(BRIEF, review["prompt"])
        self.assertIn("unmistakable visual hierarchy", review["prompt"])
        self.assertIn("findings", review["schema"]["properties"])
        for setting in ('forced_login_method="chatgpt"', 'model_provider="openai"',
                        "read-only", "--ignore-user-config"):
            self.assertIn(setting, review["args"])
        cached = self.codex(packet)
        self.assertEqual(cached.returncode, 0, cached.stderr)
        self.assertEqual(json.loads(cached.stdout), result)
        self.assertEqual(len(self.calls()), 2, "an unchanged review consumed another Codex call")

    def test_api_login_unknown_status_and_logged_out_halt_before_inference(self):
        report, _ = self.packet(["ab", HERE / "ref_1x.png", HERE / "bad_1x.png"], "ui_ab")
        packet = Path(report["review"]["packet"])
        for text, exit_code in [("Logged in using an API key", 0), ("Logged in using ChatGPT proxy", 0),
                                ("Not logged in", 1), ("Logged in using ChatGPT", 1)]:
            with self.subTest(text=text, exit_code=exit_code):
                self.scenario(login=text, login_exit=exit_code)
                run = self.codex(packet)
                self.assertEqual(run.returncode, 2, run.stdout)
                self.assertFalse((packet.parent / "codex-review.json").exists())
                self.assertTrue(all("exec" not in call["args"] for call in self.calls()))
        self.assertEqual(len(self.calls()), 4)
        without_codex = self.root / "empty-bin"
        without_codex.mkdir()
        run = self.codex(packet, extra={"PATH": str(without_codex)})
        self.assertEqual(run.returncode, 2)
        self.assertFalse((packet.parent / "codex-review.json").exists())

    def test_noninteractive_shell_finds_subscription_client_in_user_bin(self):
        report, _ = self.packet(["review", HERE / "ref_1x.png"], "ui_review")
        fallback = self.reviewer_home / ".local" / "bin"
        shutil.copytree(self.bin, fallback)
        minimal_path = self.root / "python-only"
        minimal_path.mkdir()
        (minimal_path / "python3").symlink_to(sys.executable)
        run = self.codex(Path(report["review"]["packet"]), extra={"PATH": str(minimal_path)})
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(json.loads(run.stdout)["reviewer"], "codex-chatgpt")
        login, review = [json.loads(line) for line in (fallback / "calls.jsonl").read_text().splitlines()]
        self.assertEqual(login["args"][-2:], ["login", "status"])
        self.assertIn("exec", review["args"])

    def test_ab_reviewer_compares_both_orders_and_discards_position_bias(self):
        report, _ = self.packet(["ab", HERE / "ref_1x.png", HERE / "bad_1x.png"], "ui_ab")
        packet = Path(report["review"]["packet"])
        forward = next(view for view in json.loads(packet.read_text())["views"] if view["id"] == "AB")
        hashes = [hashlib.sha256((packet.parent / image["path"]).read_bytes()).hexdigest()
                  for image in forward["images"]]
        expected = "A" if hashes[0] < hashes[1] else "B"
        for pick_first in (False, True):
            with self.subTest(pick_first=pick_first):
                self.scenario(pick_first=pick_first)
                before = len(self.calls())
                isolated = self.root / f"case-{pick_first}"
                shutil.copytree(packet.parent, isolated)
                run = self.codex(isolated / packet.name)
                self.assertEqual(run.returncode, 0, run.stderr)
                result = json.loads(run.stdout)
                first, second = [call for call in self.calls()[before:] if "exec" in call["args"]]
                self.assertEqual(first["images"], list(reversed(second["images"])))
                self.assertIn(hashes, [first["images"], second["images"]])
                self.assertEqual(result["verdict"], "no_call" if pick_first else expected)

    def test_malformed_or_failed_reviews_do_not_acquire_a_verdict(self):
        report, _ = self.packet(["review", HERE / "ref_1x.png"], "ui_review")
        packet = Path(report["review"]["packet"])
        for scenario in ({"response": "{}"}, {"exec_exit": 1}):
            with self.subTest(scenario=scenario):
                self.scenario(**scenario)
                run = self.codex(packet)
                self.assertEqual(run.returncode, 2, run.stdout)
                self.assertFalse((packet.parent / "codex-review.json").exists())

    def test_supervised_session_cannot_launch_a_direct_child(self):
        report, _ = self.packet(["ab", HERE / "ref_1x.png", HERE / "bad_1x.png"], "ui_ab")
        packet = Path(report["review"]["packet"])
        for marker in ({"OMC_PAIR_ACTIVE": "1"}, {"GOV_STATE_DIR": str(self.root / "night")}):
            with self.subTest(marker=marker):
                run = self.codex(packet, extra=marker)
                self.assertEqual(run.returncode, 2)
                self.assertFalse(self.calls(), "a supervised call launched an unmanaged Codex child")
                self.assertFalse((packet.parent / "codex-review.json").exists())


class GuardAdmissionTests(unittest.TestCase):
    def test_guard_admits_capture_and_preserves_the_direct_child_prohibition(self):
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
            ("codex", ["exec", "review"]),
        ]
        for script, args in commands:
            for tool, key, prefix in [("Bash", "command", []), ("exec_command", "cmd", ["python3"] if script == EYE else [])]:
                cmd = shlex.join([*prefix, str(script), *args])
                with self.subTest(command=cmd, tool=tool):
                    hook = {"tool_name": tool, "tool_input": {key: cmd}}
                    run = subprocess.run([sys.executable, str(guard)], input=json.dumps(hook), text=True,
                                         capture_output=True, check=True, timeout=10)
                    decision = json.loads(run.stdout).get("hookSpecificOutput", {}).get("permissionDecision")
                    self.assertEqual(decision, None if script == EYE else "deny")


if __name__ == "__main__":
    unittest.main()
