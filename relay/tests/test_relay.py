"""Tests for the relay ledger tool and the SKILL.md contract."""
from __future__ import annotations

import importlib.util
import io
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[1]
SCRIPT = SKILL_DIR / "scripts" / "relay.py"
SKILL_MD = SKILL_DIR / "SKILL.md"

spec = importlib.util.spec_from_file_location("relay", SCRIPT)
relay = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(relay)


def run(*argv: str) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = relay.main(list(argv))
    return code, out.getvalue(), err.getvalue()


class Workspace:
    """A throwaway workspace with an initialized mission."""

    def __init__(self, git_repo: bool = False) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="relay-"))
        (self.root / "src").mkdir()
        (self.root / "verify").mkdir()
        self.write("src/census.css", "body { background: #111 }\n")
        self.write("src/census.js", "export const rows = 'brown';\n")
        if git_repo:
            subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
            subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", "add", "-A"], cwd=self.root, check=True)
            subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "seed"], cwd=self.root, check=True)
        code, out, err = run(
            "init", "-w", str(self.root), "--preset", "option-b",
            "--designer-owns", "src/*", "--verifier-owns", "verify/*",
            "--exclude", "legacy/option-b2/*", "--viewport", "390x844", "1280x800",
            "--verify-command", "./verify/run.sh",
        )
        assert code == 0, err
        self.counter = 0

    def write(self, rel: str, text: str) -> str:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return rel

    def payload(self, path: str, data: dict) -> str:
        self.counter += 1
        rel = f".orchestration/option-b/inbox/{self.counter}-{path}.json"
        self.write(rel, json.dumps(data))
        return str(self.root / rel)

    def relay(self, *argv: str) -> tuple[int, str, str]:
        return run(*argv, "-w", str(self.root), "-m", "option-b")

    def handoff(self, data: dict) -> tuple[int, str, str]:
        return self.relay("handoff", "-i", self.payload(data["from"], data))

    def designer(self, **overrides) -> dict:
        self.write("src/census.css", f"body {{ background: #{self.counter:06x} }}\n")
        artifact = self.write(f"src/notes-{self.counter}.md", f"increment {self.counter}\n")
        base = {
            "from": "designer", "to": "verifier",
            "changed_files": ["src/census.css", artifact],
            "artifacts": [artifact],
            "commands": [{"cmd": "npm run lint", "exit": 0, "output": "clean"}],
            "gates": {},
            "next_action": "Measure lifted-brown-rows and legibility at both viewports on live Census",
            "expected_artifact": "verify/report.md",
            "cause_verdict": "confirmed",
        }
        base.update(overrides)
        return base

    def verifier(self, revision: str, failing: list[str] | None = None, **overrides) -> dict:
        failing = failing or []
        gates = {g: ("fail" if g in failing else "pass") for g in [
            "lifted-brown-rows", "live-real-data", "interactions-intact",
            "legible-at-viewports", "checks-clean", "repeatable-command",
        ]}
        self.counter += 1
        shots = [self.write(f"verify/shot-{self.counter}-{i}.png", f"png {self.counter} {i}") for i in range(2)]
        report = self.write(f"verify/report-{self.counter}.md", f"report {self.counter} {failing}\n")
        base = {
            "from": "verifier", "to": "designer" if failing else "final",
            "revision": revision,
            "changed_files": [report],
            "artifacts": [report],
            "commands": [{"cmd": "./verify/run.sh", "exit": 1 if failing else 0, "output": "measured"}],
            "screenshots": shots,
            "gates": gates,
            "cause": f"{failing[0]}: hypothesis {self.counter} in src/census.css" if failing else "",
            "next_action": ("Raise the card contrast on the lifted surface at 390x844" if failing else "Recommend release of this revision"),
            "expected_artifact": "src/census.css at a new revision" if failing else "orchestrator inspection",
        }
        base.update(overrides)
        return base

    def cleanup(self) -> None:
        shutil.rmtree(self.root, ignore_errors=True)


class InitTests(unittest.TestCase):
    def test_init_creates_state_and_refuses_twice(self):
        ws = Workspace()
        self.addCleanup(ws.cleanup)
        state = ws.root / ".orchestration" / "option-b"
        self.assertTrue((state / "mission.json").is_file())
        self.assertTrue((state / "relay.jsonl").is_file())
        self.assertTrue((state / "relay.md").is_file())
        mission = json.loads((state / "mission.json").read_text())
        self.assertEqual([], mission["discover"])
        code, _, err = run("init", "-w", str(ws.root), "--preset", "option-b")
        self.assertEqual(1, code)
        self.assertIn("already exists", err)

    def test_preset_lists_what_must_be_discovered(self):
        root = Path(tempfile.mkdtemp(prefix="relay-"))
        self.addCleanup(lambda: shutil.rmtree(root, ignore_errors=True))
        code, out, _ = run("init", "-w", str(root), "--preset", "option-b")
        self.assertEqual(0, code)
        self.assertIn("undiscovered: designer.owns, verifier.owns, exclude, viewports, verify_command", out)
        payload = root / "reply.json"
        payload.write_text(json.dumps({"from": "designer", "to": "verifier", "changed_files": ["x"], "artifacts": [], "commands": [], "next_action": "", "expected_artifact": ""}))
        code, _, err = run("handoff", "-w", str(root), "-i", str(payload))
        self.assertEqual(2, code)
        self.assertIn("ownership not set", err)

    def test_overlapping_ownership_is_refused(self):
        root = Path(tempfile.mkdtemp(prefix="relay-"))
        self.addCleanup(lambda: shutil.rmtree(root, ignore_errors=True))
        code, _, err = run("init", "-w", str(root), "--preset", "option-b", "--designer-owns", "src/*", "--verifier-owns", "src/*")
        self.assertEqual(1, code)
        self.assertIn("disjoint", err)


class HandoffContractTests(unittest.TestCase):
    def setUp(self):
        self.ws = Workspace()
        self.addCleanup(self.ws.cleanup)

    def reject(self, data: dict, *fragments: str) -> str:
        code, _, err = self.ws.handoff(data)
        self.assertEqual(2, code, err)
        for fragment in fragments:
            self.assertIn(fragment, err)
        self.assertEqual("", (self.ws.root / ".orchestration/option-b/relay.jsonl").read_text().strip(), "rejection must not write")
        return err

    def test_missing_artifact_is_rejected(self):
        self.reject(self.ws.designer(artifacts=["src/does-not-exist.md"]), "does not exist")

    def test_status_only_next_action_is_rejected(self):
        self.reject(self.ws.designer(next_action="please continue"), "next_action must be one executable action")

    def test_missing_expected_artifact_is_rejected(self):
        self.reject(self.ws.designer(expected_artifact=""), "expected_artifact")

    def test_ownership_conflict_is_rejected(self):
        self.ws.write("verify/page.html", "<html>")
        self.reject(self.ws.designer(changed_files=["src/census.css", "verify/page.html"]), "belongs to the verifier")

    def test_excluded_rival_work_is_rejected(self):
        self.ws.write("legacy/option-b2/x.css", "x")
        self.reject(self.ws.designer(changed_files=["src/census.css", "legacy/option-b2/x.css"]), "excluded from the relay")

    def test_designer_needs_a_self_check_command(self):
        self.reject(self.ws.designer(commands=[]), "self-check command")

    def test_designer_cannot_reach_final(self):
        self.reject(self.ws.designer(to="final"), "designer cannot hand off to final")

    def test_verifier_without_assignment_is_rejected(self):
        self.reject(self.ws.verifier("manifest:000000000000"), "no designer revision has been assigned")

    def test_claimed_revision_must_match_observed(self):
        self.reject(self.ws.designer(revision="git:deadbeefcafe"), "revision mismatch")


class RelayCycleTests(unittest.TestCase):
    def setUp(self):
        self.ws = Workspace()
        self.addCleanup(self.ws.cleanup)

    def accept(self, data: dict) -> str:
        code, out, err = self.ws.handoff(data)
        self.assertEqual(0, code, err)
        return re.search(r"revision (\S+)", out).group(1)

    def test_designer_then_verifier_round_trip(self):
        rev = self.accept(self.ws.designer())
        self.assertTrue(rev.startswith("manifest:"), rev)
        manifest = json.loads(next((self.ws.root / ".orchestration/option-b/manifests").glob("*.json")).read_text())
        # owned scope: the undeclared src/census.js is in the manifest too
        self.assertEqual({"src/census.css", "src/census.js", "src/notes-0.md"}, {f["path"] for f in manifest["files"]})
        code, out, _ = self.ws.relay("status")
        self.assertIn("baton: verifier", out)
        self.assertIn(f"revision: {rev}", out)
        code, out, _ = self.ws.relay("packet")
        self.assertIn("to: verifier", out)
        self.assertIn(f"Measure revision {rev} exactly", out)
        self.assertIn("Designer claims (self-reported, unmeasured): none", out)
        self.assertIn("390x844", out)
        self.assertIn("Leave the orchestrator's inspection gate untested", out)
        self.assertIn(str(self.ws.root / ".orchestration/option-b/inbox/2-verifier.json"), out)
        self.accept(self.ws.verifier(rev, failing=["legible-at-viewports"]))
        code, out, _ = self.ws.relay("packet")
        self.assertIn("to: designer", out)
        self.assertIn("Open gates (claim every one your increment reaches; a claim needs its instrument fired at exit 0):", out)
        self.assertIn("  - legible-at-viewports:", out)
        self.assertIn("finish the whole feature before asking for measurement", out)
        self.assertIn("Raise the card contrast", out)
        code, out, _ = self.ws.relay("report")
        lines = out.strip().splitlines()
        self.assertEqual(4, len(lines))
        self.assertTrue(lines[0].startswith("Revision: "))
        self.assertIn("legible-at-viewports untested->fail", lines[2])
        self.assertTrue(lines[3].startswith("Next action: Raise the card contrast"))

    def test_verifier_must_report_every_measurement_gate(self):
        rev = self.accept(self.ws.designer())
        data = self.ws.verifier(rev, failing=["checks-clean"])
        del data["gates"]["repeatable-command"]
        code, _, err = self.ws.handoff(data)
        self.assertEqual(2, code)
        self.assertIn("missing: repeatable-command", err)

    def test_verifier_cannot_claim_inspection(self):
        rev = self.accept(self.ws.designer())
        data = self.ws.verifier(rev)
        data["gates"]["inspection"] = "pass"
        code, _, err = self.ws.handoff(data)
        self.assertEqual(2, code)
        self.assertIn("leaves it untested", err)

    def test_all_pass_must_go_to_final_and_fail_must_go_to_designer(self):
        rev = self.accept(self.ws.designer())
        code, _, err = self.ws.handoff(self.ws.verifier(rev, to="designer"))
        self.assertEqual(2, code)
        self.assertIn("must go to final", err)
        code, _, err = self.ws.handoff(self.ws.verifier(rev, failing=["checks-clean"], to="final"))
        self.assertEqual(2, code)
        self.assertIn("release recommendation requires", err)

    def test_release_handoff_needs_a_screenshot_per_viewport(self):
        rev = self.accept(self.ws.designer())
        data = self.ws.verifier(rev)
        data["screenshots"] = data["screenshots"][:1]
        code, _, err = self.ws.handoff(data)
        self.assertEqual(2, code)
        self.assertIn("release handoff", err)
        self.assertIn("2 viewports, 1 screenshots", err)

    def test_mid_relay_backend_measurement_needs_no_screenshots(self):
        rev = self.accept(self.ws.designer())
        data = self.ws.verifier(rev, failing=["checks-clean"], screenshots=[])
        code, _, err = self.ws.handoff(data)
        self.assertEqual(0, code, err)

    def test_gate_marked_screenshots_needs_them_whenever_reported(self):
        root = Path(tempfile.mkdtemp(prefix="relay-"))
        self.addCleanup(lambda: shutil.rmtree(root, ignore_errors=True))
        (root / "src").mkdir()
        (root / "src/a.css").write_text("a\n")
        mission = json.loads((SKILL_DIR / "missions/option-b.json").read_text())
        mission["gates"][0]["screenshots"] = True  # lifted-brown-rows is visual
        spec = root / "mission.json"
        spec.write_text(json.dumps(mission))
        code, _, err = run("init", "-w", str(root), "--preset", str(spec), "--designer-owns", "src/*",
                           "--verifier-owns", "verify/*", "--no-exclude", "--viewport", "390x844")
        self.assertEqual(0, code, err)
        inbox = root / ".orchestration/option-b/inbox"
        d = inbox / "1.json"
        d.write_text(json.dumps({"from": "designer", "to": "verifier", "changed_files": ["src/a.css"], "artifacts": ["src/a.css"],
                                 "commands": [{"cmd": "true", "exit": 0}], "gates": {},
                                 "next_action": "Measure lifted-brown-rows on live Census", "expected_artifact": "verify/r.md"}))
        code, out, err = run("handoff", "-w", str(root), "-i", str(d))
        self.assertEqual(0, code, err)
        rev = re.search(r"revision (\S+)", out).group(1)
        (root / "verify").mkdir()
        (root / "verify/r.md").write_text("r\n")
        gates = {g["id"]: "untested" for g in mission["gates"] if g["owner"] == "verifier"}
        gates["lifted-brown-rows"] = "fail"
        v = inbox / "2.json"
        v.write_text(json.dumps({"from": "verifier", "to": "designer", "revision": rev, "artifacts": ["verify/r.md"],
                                 "commands": [{"cmd": "true", "exit": 1}], "screenshots": [], "gates": gates,
                                 "next_action": "Raise the card contrast on the lifted surface", "expected_artifact": "src/a.css"}))
        code, _, err = run("handoff", "-w", str(root), "-i", str(v))
        self.assertEqual(2, code)
        self.assertIn("gate lifted-brown-rows measured", err)
        self.assertIn("1 viewports, 0 screenshots", err)

    def test_drift_during_measurement_is_rejected(self):
        rev = self.accept(self.ws.designer())
        self.ws.write("src/census.css", "body { background: #000 }  /* designer kept typing */\n")
        code, _, err = self.ws.handoff(self.ws.verifier(rev))
        self.assertEqual(2, code)
        self.assertIn("drifted during measurement", err)

    def test_undeclared_owned_file_is_part_of_the_revision(self):
        """The blind spot from the crowsnest-pc relay: prepared code in an owned path the designer never declared."""
        rev = self.accept(self.ws.designer())
        self.ws.write("src/census.js", "export const rows = 'prepared but undeclared';\n")
        code, _, err = self.ws.handoff(self.ws.verifier(rev))
        self.assertEqual(2, code)
        self.assertIn("drifted during measurement", err)
        (self.ws.root / "src/census.js").write_text("export const rows = 'brown';\n")
        self.ws.write("src/__pycache__/x.cpython-312.pyc", "bytecode")  # build products never move the revision
        code, _, err = self.ws.handoff(self.ws.verifier(rev))
        self.assertEqual(0, code, err)

    def test_legacy_mission_keeps_the_declared_files_manifest(self):
        mission_path = self.ws.root / ".orchestration/option-b/mission.json"
        mission = json.loads(mission_path.read_text())
        del mission["manifest_scope"]
        mission_path.write_text(json.dumps(mission))
        rev = self.accept(self.ws.designer())
        self.ws.write("src/census.js", "export const rows = 'invisible to a legacy manifest';\n")
        code, _, err = self.ws.handoff(self.ws.verifier(rev))
        self.assertEqual(0, code, err)

    def test_repeated_evidence_is_a_stall(self):
        rev = self.accept(self.ws.designer())
        self.accept(self.ws.verifier(rev, failing=["checks-clean"]))
        code, _, err = self.ws.handoff(self.ws.verifier(rev, failing=["checks-clean"]))
        self.assertEqual(2, code)
        self.assertIn("stall", err)

    def test_recycled_artifact_is_rejected(self):
        rev = self.accept(self.ws.designer())
        first = self.ws.verifier(rev, failing=["checks-clean"])
        self.accept(first)
        self.ws.write("src/census.css", "body { background: #222 }\n")
        rev2 = self.accept(self.ws.designer(artifacts=["src/census.css"], changed_files=["src/census.css"]))
        second = self.ws.verifier(rev2, failing=["checks-clean"], artifacts=first["artifacts"], screenshots=first["screenshots"], changed_files=first["changed_files"])
        code, _, err = self.ws.handoff(second)
        self.assertEqual(2, code)
        self.assertIn("no new artifact", err)

    def test_unchanged_implementation_is_rejected(self):
        self.accept(self.ws.designer())
        data = self.ws.designer()
        data["changed_files"] = ["src/census.css"]
        data["artifacts"] = ["src/census.css"]
        (self.ws.root / "src/notes-1.md").unlink()  # the helper's fresh artifact would be a real owned change
        self.ws.write("src/census.css", "body { background: #000000 }\n")  # revert to the content hashed in cycle 1
        code, _, err = self.ws.handoff(data)
        self.assertEqual(2, code)
        self.assertIn("no implementation change", err)

    def test_two_strikes_require_a_new_hypothesis(self):
        rev1 = self.accept(self.ws.designer())
        self.accept(self.ws.verifier(rev1, failing=["legible-at-viewports"]))
        rev2 = self.accept(self.ws.designer())
        self.assertNotEqual(rev1, rev2)
        self.accept(self.ws.verifier(rev2, failing=["legible-at-viewports"]))
        code, out, _ = self.ws.relay("status")
        self.assertIn("strikes: legible-at-viewports x2", out)
        code, out, _ = self.ws.relay("packet")
        self.assertIn("STRIKE NOTICE", out)
        self.assertIn(rev1, out)
        self.assertIn(rev2, out)
        code, _, err = self.ws.handoff(self.ws.designer())
        self.assertEqual(2, code)
        self.assertIn("name the cause", err)
        cause = "The amber text sits on the lifted surface which lowered contrast below 4.5"
        rev3 = self.accept(self.ws.designer(cause=cause))
        self.accept(self.ws.verifier(rev3, failing=["legible-at-viewports"]))
        code, _, err = self.ws.handoff(self.ws.designer(cause=cause))
        self.assertEqual(2, code)
        self.assertIn("different implementation hypothesis", err)

    def test_mission_change_and_blockers_reach_the_packet(self):
        self.accept(self.ws.designer())
        code, _, _ = self.ws.relay("event", "--kind", "mission-change", "--text", "Keep the header bar unchanged; lift only the body.")
        self.assertEqual(0, code)
        code, _, _ = self.ws.relay("event", "--kind", "blocker", "--text", "Live Census is down for maintenance")
        self.assertEqual(0, code)
        code, out, _ = self.ws.relay("packet")
        self.assertIn("Newest user instruction", out)
        self.assertIn("Keep the header bar unchanged", out)
        self.assertIn("Open external blockers: Live Census is down", out)
        # an unblock that names no open blocker is refused, not silently recorded
        code, _, err = self.ws.relay("event", "--kind", "unblock", "--text", "Census is back")
        self.assertEqual(1, code)
        self.assertIn("no open blocker has that exact text", err)
        self.assertIn("  - Live Census is down for maintenance", err)
        code, out, _ = self.ws.relay("status")
        self.assertIn("blockers:", out)
        code, _, _ = self.ws.relay("event", "--kind", "unblock", "--text", "Live Census is down for maintenance")
        self.assertEqual(0, code)
        code, out, _ = self.ws.relay("status")
        self.assertNotIn("blockers:", out)

    def test_fenced_json_reply_is_accepted(self):
        data = self.ws.designer()
        self.ws.counter += 1
        rel = f".orchestration/option-b/inbox/{self.ws.counter}-reply.md"
        self.ws.write(rel, "Done. Here is my handoff:\n```json\n" + json.dumps(data) + "\n```\n")
        code, out, err = self.ws.relay("handoff", "-i", str(self.ws.root / rel))
        self.assertEqual(0, code, err)


class DeliveryTests(unittest.TestCase):
    def setUp(self):
        self.ws = Workspace()
        self.addCleanup(self.ws.cleanup)

    def accept(self, data: dict) -> str:
        code, out, err = self.ws.handoff(data)
        self.assertEqual(0, code, err)
        return re.search(r"revision (\S+)", out).group(1)

    def test_delivery_requires_verifier_pass_and_orchestrator_inspection(self):
        rev = self.accept(self.ws.designer())
        code, out, _ = self.ws.relay("deliver")
        self.assertEqual(2, code)
        self.assertIn("no verifier measurement", out)
        self.accept(self.ws.verifier(rev))
        code, out, _ = self.ws.relay("deliver")
        self.assertEqual(2, code)
        self.assertIn("no orchestrator inspection", out)
        bad = self.ws.payload("inspect", {"revision": rev, "gates": {"inspection": "pass"}, "artifacts": [], "commands": []})
        code, _, err = self.ws.relay("inspect", "-i", bad)
        self.assertEqual(2, code)
        self.assertIn("decisive output", err)
        shot = next(iter((self.ws.root / "verify").glob("shot-*")))
        good = self.ws.payload("inspect", {
            "revision": rev, "gates": {"inspection": "pass"},
            "artifacts": [str(shot.relative_to(self.ws.root))],
            "commands": [{"cmd": "./verify/run.sh", "exit": 0, "output": "ok"}],
        })
        code, out, err = self.ws.relay("inspect", "-i", good)
        self.assertEqual(0, code, err)
        code, out, _ = self.ws.relay("deliver")
        self.assertEqual(0, code, out)
        self.assertIn(f"DELIVERED: revision {rev}", out)
        self.assertIn("src/census.css", out)
        self.assertIn("./verify/run.sh", out)
        self.assertIn("Gates: all pass", out)
        md = (self.ws.root / ".orchestration/option-b/relay.md").read_text()
        self.assertIn("## inspection", md)
        self.assertIn("cycle: 2", md)

    def test_blocked_release_may_leave_the_blocked_gate_untested(self):
        rev = self.accept(self.ws.designer())
        gates = {g: "pass" for g in [
            "lifted-brown-rows", "live-real-data", "interactions-intact",
            "legible-at-viewports", "checks-clean", "repeatable-command",
        ]}
        gates["live-real-data"] = "untested"
        code, _, err = self.ws.handoff(self.ws.verifier(rev, gates=gates))
        self.assertEqual(2, code)
        self.assertIn("no open blocker", err)
        self.ws.relay("event", "--kind", "blocker", "--text", "No live data access")
        code, _, err = self.ws.handoff(self.ws.verifier(rev, gates=gates))
        self.assertEqual(0, code, err)
        code, out, _ = self.ws.relay("deliver")
        self.assertEqual(3, code, out)
        self.assertIn("BLOCKED", out)
        self.assertIn("measurement gate live-real-data: untested", out)
        self.assertIn("No live data access", out)

    def test_blocker_marks_delivery_blocked(self):
        rev = self.accept(self.ws.designer())
        self.ws.relay("event", "--kind", "blocker", "--text", "No live data access")
        code, out, _ = self.ws.relay("deliver")
        self.assertEqual(3, code)
        self.assertIn("BLOCKED", out)
        self.assertIn("No live data access", out)

    def test_inspection_rejects_stale_revision(self):
        rev = self.accept(self.ws.designer())
        self.accept(self.ws.verifier(rev))
        shot = next(iter((self.ws.root / "verify").glob("shot-*")))
        stale = self.ws.payload("inspect", {
            "revision": "manifest:000000000000", "gates": {"inspection": "pass"},
            "artifacts": [str(shot.relative_to(self.ws.root))],
            "commands": [{"cmd": "./verify/run.sh", "exit": 0}],
        })
        code, _, err = self.ws.relay("inspect", "-i", stale)
        self.assertEqual(2, code)
        self.assertIn("must target the current revision", err)


class GitRevisionTests(unittest.TestCase):
    def test_committed_revision_uses_the_commit(self):
        ws = Workspace(git_repo=True)
        self.addCleanup(ws.cleanup)
        data = ws.designer()  # writes the increment into the tree
        subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", "add", "-A"], cwd=ws.root, check=True)
        subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "lift"], cwd=ws.root, check=True)
        sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ws.root, capture_output=True, text=True, check=True).stdout.strip()
        code, out, err = ws.handoff(data)
        self.assertEqual(0, code, err)
        self.assertIn(f"revision git:{sha[:12]}", out)
        ws.write("src/census.css", "body { background: #444 }\n")
        code, out, _ = ws.relay("revision")
        self.assertTrue(out.startswith("manifest:"), out)


class SkillContractTests(unittest.TestCase):
    REQUIRED_SECTIONS = (
        "## Invocation",
        "## Roles",
        "## Startup",
        "## Ownership",
        "## Ledger",
        "## Relay protocol",
        "## Completion gates",
        "## Failure control",
        "## Progress reports",
        "## Final delivery",
        "## Missions",
    )
    REQUIRED_DIRECTIVES = (
        "Produce artifacts and evidence instead of status messages.",
        "Do not create a rival implementation.",
        "Do not restart completed work.",
        "Do not add a collaborator without user approval.",
        "Do not replace a collaborator without user approval.",
        "Do not request information that you can discover locally.",
        "Write only the relay ledger yourself.",
        "Require a new artifact for every handoff.",
        "One handoff has one recipient and one next action.",
        "Every cycle must change the implementation, evidence, or gate status.",
        "Repeated evidence without new information is a stall.",
        "After two failures of one gate, require a different implementation hypothesis.",
        "When a collaborator stalls, inspect its last valid handoff.",
        "Do not allow simultaneous writes to shared files.",
        "When the user changes the mission, apply the newest instruction immediately.",
        "Do not invent extra cosmetic gates.",
        "Do not claim message delivery without a collaborator response.",
        "Do not estimate completion time.",
        "Run the verification command yourself.",
        "Inspect the final screenshots yourself.",
        "Do not declare completion while any gate fails.",
        "Name every remaining external blocker.",
    )

    @classmethod
    def setUpClass(cls):
        cls.text = SKILL_MD.read_text(encoding="utf-8")

    def test_sections_and_directives_present_exactly_once(self):
        missing = [s for s in self.REQUIRED_SECTIONS if s not in self.text]
        self.assertEqual([], missing)
        counts = {d: self.text.count(d) for d in self.REQUIRED_DIRECTIVES}
        self.assertEqual({}, {d: c for d, c in counts.items() if c != 1})

    def test_prose_sentences_stay_short(self):
        body = re.sub(r"^---.*?---", "", self.text, count=1, flags=re.DOTALL)
        body = re.sub(r"```.*?```", "", body, flags=re.DOTALL)
        lines = []
        for line in body.splitlines():
            if line.startswith("#") or line.startswith("|"):
                continue
            lines.append(re.sub(r"^\s*(?:[-*]|\d+\.)\s+", "", line))
        long = []
        for sentence in re.split(r"(?<=[.!?])\s+", "\n".join(lines)):
            sentence = sentence.strip()
            if not sentence or "`" in sentence:
                continue
            count = len(re.findall(r"\b[\w’'-]+\b", sentence))
            if count > 20:
                long.append((count, sentence))
        self.assertEqual([], long)

    def test_frontmatter_names_the_skill(self):
        self.assertTrue(self.text.startswith("---\nname: relay\n"))
        self.assertIn("description:", self.text.split("---")[1])


class GlobAndExcludeTests(unittest.TestCase):
    def test_star_stays_inside_one_directory(self):
        self.assertTrue(relay.matches("verify/run.log", ["verify/*.log"]))
        self.assertFalse(relay.matches("verify/shots/m/run.log", ["verify/*.log"]))
        self.assertTrue(relay.matches("verify/shots/m/run.log", ["verify/**"]))
        self.assertTrue(relay.matches("x.py", ["**/*.py"]))
        self.assertTrue(relay.matches("a/b/x.py", ["**/*.py"]))
        self.assertTrue(relay.matches("homeDesign/crowsnest/crow", ["homeDesign/crowsnest/crow"]))
        self.assertFalse(relay.matches("homeDesign/crowsnest/tests/shots/m/test_daemon.log", ["homeDesign/crowsnest/*.log"]))

    def test_verifier_log_under_shots_is_not_excluded(self):
        root = Path(tempfile.mkdtemp(prefix="relay-"))
        self.addCleanup(lambda: shutil.rmtree(root, ignore_errors=True))
        (root / "src").mkdir()
        (root / "src/a.css").write_text("a\n")
        code, _, err = run("init", "-w", str(root), "--preset", "option-b", "--designer-owns", "src/**",
                           "--verifier-owns", "verify/**", "--exclude", "verify/*.log", "--viewport", "390x844")
        self.assertEqual(0, code, err)
        inbox = root / ".orchestration/option-b/inbox"
        d = inbox / "1.json"
        d.write_text(json.dumps({"from": "designer", "to": "verifier", "changed_files": ["src/a.css"], "artifacts": ["src/a.css"],
                                 "commands": [{"cmd": "true", "exit": 0}], "gates": {},
                                 "next_action": "Measure every gate on live Census", "expected_artifact": "verify/report.md"}))
        code, out, err = run("handoff", "-w", str(root), "-i", str(d))
        self.assertEqual(0, code, err)
        rev = re.search(r"revision (\S+)", out).group(1)
        (root / "verify/shots/m").mkdir(parents=True)
        (root / "verify/shots/m/run.log").write_text("log\n")
        (root / "verify/report.md").write_text("r\n")
        gates = {g: "fail" if g == "checks-clean" else "pass" for g in [
            "lifted-brown-rows", "live-real-data", "interactions-intact", "legible-at-viewports", "checks-clean", "repeatable-command"]}
        base = {"from": "verifier", "to": "designer", "revision": rev, "artifacts": ["verify/report.md"],
                "commands": [{"cmd": "true", "exit": 1}], "screenshots": [], "gates": gates,
                "cause": "checks-clean: the lint rule fires on src/a.css",
                "next_action": "Fix the lint error in src/a.css", "expected_artifact": "src/a.css"}
        v = inbox / "2.json"
        v.write_text(json.dumps({**base, "changed_files": ["verify/shots/m/run.log", "verify/report.md"]}))
        code, _, err = run("handoff", "-w", str(root), "-i", str(v), "--dry-run")
        self.assertEqual(0, code, err)
        (root / "verify/run.log").write_text("log\n")
        v.write_text(json.dumps({**base, "changed_files": ["verify/run.log", "verify/report.md"]}))
        code, _, err = run("handoff", "-w", str(root), "-i", str(v), "--dry-run")
        self.assertEqual(2, code)
        self.assertIn("excluded from the relay: verify/run.log", err)

    def test_unexclude_removes_a_glob(self):
        ws = Workspace()
        self.addCleanup(ws.cleanup)
        code, _, err = ws.relay("own", "--exclude", "a/**", "b/**")
        self.assertEqual(0, code, err)
        code, _, err = ws.relay("own", "--unexclude", "a/**")
        self.assertEqual(0, code, err)
        mission = json.loads((ws.root / ".orchestration/option-b/mission.json").read_text())
        self.assertEqual(["b/**", "legacy/option-b2/*"], mission["exclude"])
        code, _, err = ws.relay("own", "--unexclude", "zzz/**")
        self.assertEqual(1, code)
        self.assertIn("not excluded: zzz/**", err)


class LateMeasurementTests(unittest.TestCase):
    """A verifier throw against a superseded revision is bound to that revision and recorded, never dropped."""

    def setUp(self):
        self.ws = Workspace()
        self.addCleanup(self.ws.cleanup)

    def accept(self, data: dict) -> str:
        code, out, err = self.ws.handoff(data)
        self.assertEqual(0, code, err)
        return re.search(r"revision (\S+)", out).group(1)

    def test_stale_measurement_is_recorded_not_dropped(self):
        rev1 = self.accept(self.ws.designer())
        rev2 = self.accept(self.ws.designer())  # the designer kept building; rev1 is superseded
        self.assertNotEqual(rev1, rev2)
        code, out, err = self.ws.handoff(self.ws.verifier(rev1, failing=["checks-clean"]))
        self.assertEqual(0, code, err)
        self.assertIn(f"RECORDED: measurement of superseded revision {rev1} (assigned now {rev2}); baton unchanged: verifier", out)
        entries = [json.loads(l) for l in (self.ws.root / ".orchestration/option-b/relay.jsonl").read_text().splitlines()]
        self.assertEqual("measurement", entries[-1]["kind"])
        self.assertEqual(rev2, entries[-1]["superseded_by"])
        code, out, _ = self.ws.relay("status")
        self.assertIn("baton: verifier", out)
        self.assertIn(f"revision: {rev2}", out)
        self.assertIn("checks-clean             untested", out)  # a measurement moves no gate
        self.assertIn(f"late measurements: {rev1}", out)
        code, out, _ = self.ws.relay("packet", "--to", "designer")
        self.assertIn(f"Measurement of superseded revision {rev1}", out)
        self.assertIn("Raise the card contrast", out)
        md = (self.ws.root / ".orchestration/option-b/relay.md").read_text()
        self.assertIn(f"## measurement 2: verifier -> designer (superseded by {rev2})", md)

    def test_stale_measurement_moves_no_gate_but_counts_toward_strikes(self):
        rev1 = self.accept(self.ws.designer())
        rev2 = self.accept(self.ws.designer())
        self.accept(self.ws.verifier(rev1, failing=["checks-clean"]))
        self.accept(self.ws.verifier(rev2, failing=["checks-clean"]))
        code, out, _ = self.ws.relay("status")
        self.assertIn("strikes: checks-clean x2", out)
        code, out, _ = self.ws.relay("packet")
        self.assertIn("STRIKE NOTICE", out)
        self.assertIn(rev1, out)
        self.assertIn(rev2, out)

    def test_repeated_stale_measurement_is_a_stall(self):
        rev1 = self.accept(self.ws.designer())
        self.accept(self.ws.designer())
        self.accept(self.ws.verifier(rev1, failing=["checks-clean"]))
        code, _, err = self.ws.handoff(self.ws.verifier(rev1, failing=["checks-clean"]))
        self.assertEqual(2, code)
        self.assertIn("stall", err)

    def test_unknown_revision_is_still_rejected(self):
        self.accept(self.ws.designer())
        code, _, err = self.ws.handoff(self.ws.verifier("manifest:000000000000"))
        self.assertEqual(2, code)
        self.assertIn("must be the assigned revision", err)


class DiscoveryTests(unittest.TestCase):
    """A requirement no gate states, thrown with a fired instrument under the sender's own files, promotable to a gate."""

    LINT = {"cmd": "npm run lint", "exit": 0, "output": "clean"}

    def setUp(self):
        self.ws = Workspace()
        self.addCleanup(self.ws.cleanup)

    def accept(self, data: dict) -> str:
        code, out, err = self.ws.handoff(data)
        self.assertEqual(0, code, err)
        return re.search(r"revision (\S+)", out).group(1)

    def discovery(self, path: str = "src/no_test_leak.sh", cmd: str = "sh src/no_test_leak.sh") -> dict:
        self.ws.write(path, "exit 1\n")
        return {"id": "no-test-leak", "requirement": "Running the project test suite pushes nothing onto the live stage",
                "instrument": {"cmd": cmd, "exit": 1, "output": "leaked 4 panels"}, "artifact": path}

    def fired(self, cmd: str = "sh src/no_test_leak.sh", exit: int = 1) -> dict:
        return {"cmd": cmd, "exit": exit, "output": "leaked 4 panels"}

    def test_discovery_needs_fired_instrument_under_own_files(self):
        d = self.discovery()
        code, _, err = self.ws.handoff(self.ws.designer(discoveries=[d]))
        self.assertEqual(2, code)
        self.assertIn("an instrument you have not fired is a wish", err)
        scratch = self.ws.write("scratch/no_test_leak.sh", "exit 1\n")
        code, _, err = self.ws.handoff(self.ws.designer(discoveries=[{**d, "artifact": scratch}], commands=[self.LINT, self.fired()]))
        self.assertEqual(2, code)
        self.assertIn("not a scratchpad; the other role has to fire it", err)
        code, _, err = self.ws.handoff(self.ws.designer(discoveries=[{**d, "requirement": "too short"}], commands=[self.LINT, self.fired()]))
        self.assertEqual(2, code)
        self.assertIn("needs a requirement sentence", err)
        self.accept(self.ws.designer(discoveries=[d], commands=[self.LINT, self.fired()]))
        entry = json.loads((self.ws.root / ".orchestration/option-b/relay.jsonl").read_text().splitlines()[-1])
        self.assertEqual("no-test-leak", entry["discoveries"][0]["id"])
        self.assertIn("src/no_test_leak.sh", [a["path"] for a in entry["artifacts"]])
        code, out, _ = self.ws.relay("packet")
        self.assertIn("Discoveries thrown to you", out)
        self.assertIn("instrument: `sh src/no_test_leak.sh` exited 1 for the designer; artifact src/no_test_leak.sh", out)
        code, out, _ = self.ws.relay("status")
        self.assertIn("no-test-leak             pending   by designer cycle 1  not yet fired by the other role", out)

    def test_recipient_run_is_recorded_and_promote_moves_the_moon(self):
        rev = self.accept(self.ws.designer(discoveries=[self.discovery()], commands=[self.LINT, self.fired()]))
        v = self.ws.verifier(rev, failing=["checks-clean"])
        v["commands"].append({"cmd": "cd . && sh src/no_test_leak.sh", "exit": 1, "output": "leaked"})
        self.accept(v)
        code, out, _ = self.ws.relay("status")
        self.assertIn("verifier exit 1", out)
        code, out, err = self.ws.relay("gate", "--promote", "no-test-leak")
        self.assertEqual(0, code, err)
        self.assertIn("PROMOTED: gate no-test-leak added (verifier)", out)
        mission = json.loads((self.ws.root / ".orchestration/option-b/mission.json").read_text())
        gate = next(g for g in mission["gates"] if g["id"] == "no-test-leak")
        self.assertEqual("sh src/no_test_leak.sh", gate["instrument"])
        self.assertEqual({"cycle": 1, "by": "designer"}, gate["origin"])
        code, _, err = self.ws.relay("gate", "--promote", "no-test-leak")
        self.assertEqual(1, code)
        self.assertIn("no pending discovery", err)
        rev2 = self.accept(self.ws.designer())
        code, out, _ = self.ws.relay("packet")
        self.assertIn("no-test-leak: Running the project test suite pushes nothing onto the live stage  [instrument: `sh src/no_test_leak.sh`]", out)
        v = self.ws.verifier(rev2)
        code, _, err = self.ws.handoff(v)
        self.assertEqual(2, code)
        self.assertIn("missing: no-test-leak", err)
        v["gates"]["no-test-leak"] = "pass"
        code, _, err = self.ws.handoff(v)
        self.assertEqual(2, code)
        self.assertIn("gate no-test-leak has instrument `sh src/no_test_leak.sh`; fire it to report the gate", err)
        v["commands"].append(self.fired(exit=0))
        self.accept(v)

    def test_sharpening_attaches_instrument_to_existing_gate(self):
        d = {**self.discovery(path="src/budget_dom.sh", cmd="sh src/budget_dom.sh"), "id": "budget-dom-ratio", "gate": "legible-at-viewports",
             "requirement": "Legibility is measured as stage block top over innerHeight at or above 0.60"}
        self.accept(self.ws.designer(discoveries=[d], commands=[self.LINT, self.fired("sh src/budget_dom.sh")]))
        code, out, err = self.ws.relay("gate", "--promote", "budget-dom-ratio")
        self.assertEqual(0, code, err)
        self.assertIn("gate legible-at-viewports now has instrument `sh src/budget_dom.sh`", out)
        mission = json.loads((self.ws.root / ".orchestration/option-b/mission.json").read_text())
        self.assertEqual("sh src/budget_dom.sh", next(g for g in mission["gates"] if g["id"] == "legible-at-viewports")["instrument"])
        self.assertNotIn("budget-dom-ratio", [g["id"] for g in mission["gates"]])

    def test_deliver_blocks_on_pending_discovery_and_reject_clears_it(self):
        rev = self.accept(self.ws.designer(discoveries=[self.discovery()], commands=[self.LINT, self.fired()]))
        self.accept(self.ws.verifier(rev))
        shot = next(iter((self.ws.root / "verify").glob("shot-*")))
        good = self.ws.payload("inspect", {"revision": rev, "gates": {"inspection": "pass"},
                                           "artifacts": [str(shot.relative_to(self.ws.root))],
                                           "commands": [{"cmd": "./verify/run.sh", "exit": 0, "output": "ok"}]})
        code, _, err = self.ws.relay("inspect", "-i", good)
        self.assertEqual(0, code, err)
        code, out, _ = self.ws.relay("deliver")
        self.assertEqual(2, code, out)
        self.assertIn("undecided discovery no-test-leak (by designer, cycle 1)", out)
        code, _, err = self.ws.relay("gate", "--reject", "no-test-leak")
        self.assertEqual(1, code)
        self.assertIn("--text", err)
        code, out, _ = self.ws.relay("gate", "--reject", "no-test-leak", "--text", "already covered by checks-clean")
        self.assertEqual(0, code)
        code, out, _ = self.ws.relay("deliver")
        self.assertEqual(0, code, out)
        code, out, _ = self.ws.relay("status")
        self.assertIn("no-test-leak             rejected", out)

    def test_reporting_a_gate_requires_its_instrument(self):
        code, _, err = self.ws.handoff(self.ws.designer(gates={"checks-clean": "pass"}))
        self.assertEqual(2, code)
        self.assertIn("gate checks-clean has instrument `./verify/run.sh`; fire it to report the gate", err)
        code, _, err = self.ws.handoff(self.ws.designer(gates={"checks-clean": "pass"}, commands=[{"cmd": "./verify/run.sh", "exit": 1, "output": "fail"}]))
        self.assertEqual(2, code)
        self.assertIn("gate checks-clean is claimed pass but its instrument exited 1", err)
        rev = self.accept(self.ws.designer(gates={"checks-clean": "pass"}, commands=[{"cmd": "./verify/run.sh", "exit": 0, "output": "ok"}]))
        code, _, err = self.ws.handoff(self.ws.verifier(rev, failing=["checks-clean"], commands=[{"cmd": "pytest -q", "exit": 1, "output": "x"}]))
        self.assertEqual(2, code)
        self.assertIn("fire it to report the gate", err)
        code, _, err = self.ws.handoff(self.ws.verifier(rev, commands=[{"cmd": "./verify/run.sh", "exit": 1, "output": "x"}]))
        self.assertEqual(2, code)
        self.assertIn("release recommendation requires `./verify/run.sh` at exit 0 (got 1)", err)


class CauseChainTests(unittest.TestCase):
    """A failing measurement throws a located theory; the next designer handoff catches it."""

    def setUp(self):
        self.ws = Workspace()
        self.addCleanup(self.ws.cleanup)

    def accept(self, data: dict) -> str:
        code, out, err = self.ws.handoff(data)
        self.assertEqual(0, code, err)
        return re.search(r"revision (\S+)", out).group(1)

    def test_failing_measurement_needs_a_located_cause(self):
        rev = self.accept(self.ws.designer())
        for cause, fragment in [
            ("", "a failing measurement names its cause"),
            ("the contrast is too low on the lifted surface", "name the failing gate"),
            ("checks-clean: contrast is too low somewhere on the page", "designer-owned file"),
        ]:
            code, _, err = self.ws.handoff(self.ws.verifier(rev, failing=["checks-clean"], cause=cause))
            self.assertEqual(2, code, cause)
            self.assertIn(fragment, err)
        self.accept(self.ws.verifier(rev, failing=["checks-clean"], cause="checks-clean: amber text in src/census.css fails the 4.5 contrast rule"))

    def test_designer_answers_the_cause(self):
        rev = self.accept(self.ws.designer())
        self.accept(self.ws.verifier(rev, failing=["checks-clean"], cause="checks-clean: the lint rule fires on src/census.css line 1"))
        code, out, _ = self.ws.relay("packet")
        self.assertIn("Verifier's cause (cycle 2, throw): checks-clean: the lint rule fires on src/census.css line 1", out)
        code, _, err = self.ws.handoff(self.ws.designer(cause_verdict=""))
        self.assertEqual(2, code)
        self.assertIn("the verifier's cause from cycle 2 awaits a verdict", err)
        code, _, err = self.ws.handoff(self.ws.designer(cause_verdict="refuted"))
        self.assertEqual(2, code)
        self.assertIn("a refuted cause needs a replacement hypothesis", err)
        self.accept(self.ws.designer(cause_verdict="refuted", cause="checks-clean: the lint rule lives in src/census.js, not the css"))
        code, out, _ = self.ws.relay("packet")
        self.assertIn("Designer's verdict on your cycle-2 cause: refuted — checks-clean: the lint rule lives in src/census.js", out)

    def test_verbatim_repeat_cause_on_second_failure_is_rejected(self):
        cause = "checks-clean: the lint rule fires on src/census.css line 1"
        rev1 = self.accept(self.ws.designer())
        self.accept(self.ws.verifier(rev1, failing=["checks-clean"], cause=cause))
        rev2 = self.accept(self.ws.designer())
        code, _, err = self.ws.handoff(self.ws.verifier(rev2, failing=["checks-clean"], cause=cause))
        self.assertEqual(2, code)
        self.assertIn("cause repeats cycle 2's hypothesis", err)
        self.accept(self.ws.verifier(rev2, failing=["checks-clean"], cause="checks-clean: the lint config in src/census.js disables the rule"))
        code, out, _ = self.ws.relay("packet")
        self.assertIn("Hypothesis chain for checks-clean:", out)
        self.assertIn("  - cycle 2 verifier: checks-clean: the lint rule fires on src/census.css line 1", out)
        self.assertIn("  - cycle 3 designer: confirmed", out)
        self.assertIn("  - cycle 4 verifier: checks-clean: the lint config", out)


class FileTests(unittest.TestCase):
    """The verification process files its own result; the verifier is only needed for judgment the harness lacks."""

    def setUp(self):
        self.ws = Workspace()
        self.addCleanup(self.ws.cleanup)
        self.rev = self.accept(self.ws.designer())

    def accept(self, data: dict) -> str:
        code, out, err = self.ws.handoff(data)
        self.assertEqual(0, code, err)
        return re.search(r"revision (\S+)", out).group(1)

    def results(self, passed: bool, skipped: list[str] | None = None) -> str:
        shots = [self.ws.write(f"verify/out/shot-{i}.png", f"png {i} {passed}") for i in range(2)]
        gates = []
        for gid in ["lifted-brown-rows", "live-real-data", "interactions-intact", "legible-at-viewports", "checks-clean"]:
            gates.append({"gate": gid, "passed": passed, "skipped": gid in (skipped or []),
                          "evidence": shots if gid == "legible-at-viewports" else [self.ws.write(f"verify/out/{gid}.json", f'{{"ok": {str(passed).lower()}}}')]})
        return self.ws.write("verify/out/results.json", json.dumps({"revision": self.rev, "gates": gates}))

    def test_full_pass_files_straight_to_final(self):
        path = self.results(True)
        code, out, err = self.ws.relay("file", "--results", path, "--exit", "0", "--output", "all gates ok")
        self.assertEqual(0, code, err)
        self.assertIn("ACCEPTED: cycle 2 verifier -> final", out)
        self.assertIn("Next: `relay inspect`", out)
        entry = json.loads((self.ws.root / ".orchestration/option-b/relay.jsonl").read_text().splitlines()[-1])
        self.assertEqual("pass", entry["gates"]["repeatable-command"])  # the harness exit answers it
        self.assertEqual(2, len(entry["screenshots"]))
        self.assertIn("verify/out/results.json", [a["path"] for a in entry["artifacts"]])
        self.assertEqual("./verify/run.sh", entry["commands"][0]["cmd"])
        code, out, _ = self.ws.relay("status")
        self.assertIn("baton: final", out)

    def test_failure_is_filed_and_waits_for_the_verifier_judgment(self):
        path = self.results(False)
        code, out, err = self.ws.relay("file", "--results", path, "--exit", "1")
        self.assertEqual(2, code)
        self.assertIn("FILED, NOT ACCEPTED", err)
        self.assertIn("a failing measurement names its cause", err)
        last = json.loads((self.ws.root / ".orchestration/option-b/relay.jsonl").read_text().splitlines()[-1])
        self.assertEqual(("handoff", "designer"), (last["kind"], last["from"]))  # nothing written on rejection
        inbox = self.ws.root / ".orchestration/option-b/inbox/2-verifier.json"
        self.assertTrue(inbox.is_file())
        payload = json.loads(inbox.read_text())
        self.assertEqual("designer", payload["to"])
        self.assertIn("Fix the gates the harness reports as failing", payload["next_action"])
        payload["cause"] = "checks-clean: the amber text in src/census.css fails contrast"
        inbox.write_text(json.dumps(payload))
        code, out, err = self.ws.relay("handoff", "-i", str(inbox))
        self.assertEqual(0, code, err)

    def test_exec_runs_the_command_and_files_its_exit(self):
        self.ws.write("verify/run.sh", "#!/bin/sh\necho measured\nexit 0\n")
        (self.ws.root / "verify/run.sh").chmod(0o755)
        path = self.results(True)
        code, out, err = self.ws.relay("file", "--results", path, "--exec")
        self.assertEqual(0, code, err)
        entry = json.loads((self.ws.root / ".orchestration/option-b/relay.jsonl").read_text().splitlines()[-1])
        self.assertEqual(0, entry["commands"][0]["exit"])
        self.assertIn("measured", entry["commands"][0]["output"])

    def test_placeholder_instrument_is_recognised_when_fired_expanded(self):
        # The live Dictum mission: verify_command carries {rev}/{manifest}; the fired command is the expanded form.
        mission_path = self.ws.root / ".orchestration/option-b/mission.json"
        mission = json.loads(mission_path.read_text())
        mission["verify_command"] = "./verify/run.sh --rev {rev} --manifest {manifest} --out verify/out/{rev}"
        mission_path.write_text(json.dumps(mission))
        rev_dash = self.rev.replace(":", "-")
        expanded = (f"./verify/run.sh --rev {rev_dash} --manifest {self.ws.root.resolve()}/.orchestration/option-b/manifests/{rev_dash}.json "
                    f"--out verify/out/{rev_dash}")
        path = self.results(True)
        code, out, err = self.ws.relay("file", "--results", path, "--exit", "0")
        self.assertEqual(0, code, err)
        self.assertIn("ACCEPTED: cycle 2 verifier -> final", out)
        entry = json.loads((self.ws.root / ".orchestration/option-b/relay.jsonl").read_text().splitlines()[-1])
        self.assertEqual(expanded, entry["commands"][0]["cmd"])
        # a command with braces that are not placeholders is compared as written
        mission["verify_command"] = "sh -c 'echo ${REV}'"
        mission_path.write_text(json.dumps(mission))
        code, _, err = self.ws.handoff(self.ws.designer(gates={"checks-clean": "pass"}, commands=[{"cmd": "sh -c 'echo ${REV}'", "exit": 0, "output": "ok"}]))
        self.assertEqual(0, code, err)

    def test_late_results_file_as_a_measurement(self):
        path = self.results(True)
        self.accept(self.ws.designer())  # the designer moved on; the harness result is for the earlier revision
        code, out, err = self.ws.relay("file", "--results", path, "--exit", "0")
        self.assertEqual(0, code, err)
        self.assertIn(f"RECORDED: measurement of superseded revision {self.rev}", out)


class SelfCheckBoundTests(unittest.TestCase):
    """A self-check that already passed, naming only directories nothing changed in, is wasted and rejected."""

    def test_repeated_suite_on_untouched_directory_is_rejected(self):
        root = Path(tempfile.mkdtemp(prefix="relay-"))
        self.addCleanup(lambda: shutil.rmtree(root, ignore_errors=True))
        (root / "pc").mkdir()
        (root / "hd").mkdir()
        (root / "pc/x.py").write_text("x = 1\n")
        (root / "hd/y.html").write_text("<y>\n")
        code, _, err = run("init", "-w", str(root), "--preset", "option-b", "--designer-owns", "pc/**", "hd/**",
                           "--verifier-owns", "verify/**", "--no-exclude", "--viewport", "390x844", "--verify-command", "./verify/run.sh")
        self.assertEqual(0, code, err)
        suite = {"cmd": f"cd {root}/pc && .venv/bin/python -m pytest -q tests", "exit": 0, "output": "1020 passed"}
        inbox = root / ".orchestration/option-b/inbox"

        def designer(n: int, changed: list[str], commands: list[dict]) -> tuple[int, str, str]:
            f = inbox / f"{n}.json"
            f.write_text(json.dumps({"from": "designer", "to": "verifier", "changed_files": changed, "artifacts": changed,
                                     "commands": commands, "gates": {}, "cause_verdict": "confirmed",
                                     "next_action": "Measure every gate on the live page", "expected_artifact": "verify/report.md"}))
            return run("handoff", "-w", str(root), "-i", str(f))

        code, _, err = designer(1, ["pc/x.py"], [suite])
        self.assertEqual(0, code, err)
        (root / "hd/y.html").write_text("<y2>\n")
        code, _, err = designer(2, ["hd/y.html"], [suite])
        self.assertEqual(2, code)
        self.assertIn("already passed at cycle 1 and nothing under pc changed since", err)
        code, _, err = designer(3, ["hd/y.html"], [{"cmd": "node --check hd/y.html", "exit": 0, "output": "ok"}])
        self.assertEqual(0, code, err)
        (root / "pc/x.py").write_text("x = 2\n")
        (root / "hd/y.html").write_text("<y3>\n")
        code, _, err = designer(4, ["pc/x.py", "hd/y.html"], [suite])
        self.assertEqual(0, code, err)


class FiledResultPacketTests(unittest.TestCase):
    def test_verifier_packet_points_at_the_filed_result(self):
        ws = Workspace()
        self.addCleanup(ws.cleanup)
        code, out, err = ws.handoff(ws.designer())
        self.assertEqual(0, code, err)
        rev = re.search(r"revision (\S+)", out).group(1)
        shots = [ws.write(f"verify/out/s{i}.png", f"png{i}") for i in range(2)]
        gates = [{"gate": g, "passed": g != "checks-clean", "evidence": shots if g == "legible-at-viewports" else []}
                 for g in ["lifted-brown-rows", "live-real-data", "interactions-intact", "legible-at-viewports", "checks-clean"]]
        results = ws.write("verify/out/results.json", json.dumps({"revision": rev, "gates": gates}))
        code, _, err = ws.relay("file", "--results", results, "--exit", "1")
        self.assertEqual(2, code)
        code, out, _ = ws.relay("packet", "--to", "verifier")
        self.assertIn("A harness result is already filed at", out)
        self.assertIn("a failing measurement names its cause", out)
        self.assertIn("Do not rerun the harness unless its evidence is stale.", out)

    def test_exec_substitutes_the_assigned_revision(self):
        ws = Workspace()
        self.addCleanup(ws.cleanup)
        code, out, err = ws.handoff(ws.designer())
        self.assertEqual(0, code, err)
        rev = re.search(r"revision (\S+)", out).group(1)
        ws.write("verify/run.sh", "#!/bin/sh\nmkdir -p verify/out/$1 && printf '{\"gates\": {}}' > verify/out/$1/results.json && echo rev=$RELAY_REVISION\n")
        (ws.root / "verify/run.sh").chmod(0o755)
        code, out, err = ws.relay("file", "--exec", "--command", "./verify/run.sh {rev}", "--results", "verify/out/{rev}/results.json")
        self.assertEqual(2, code, err)  # every gate untested: filed, waits for judgment
        filed = json.loads((ws.root / ".orchestration/option-b/inbox/2-verifier.json").read_text())
        self.assertEqual(f"./verify/run.sh {rev.replace(':', '-')}", filed["commands"][0]["cmd"])
        self.assertIn(f"rev={rev}", filed["commands"][0]["output"])


if __name__ == "__main__":
    unittest.main()
