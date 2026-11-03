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
        self.assertEqual({"src/census.css", manifest["files"][1]["path"]}, {f["path"] for f in manifest["files"]})
        code, out, _ = self.ws.relay("status")
        self.assertIn("baton: verifier", out)
        self.assertIn(f"revision: {rev}", out)
        code, out, _ = self.ws.relay("packet")
        self.assertIn("to: verifier", out)
        self.assertIn(f"Measure revision {rev} exactly", out)
        self.assertIn("390x844", out)
        self.assertIn("Leave the orchestrator's inspection gate untested", out)
        self.accept(self.ws.verifier(rev, failing=["legible-at-viewports"]))
        code, out, _ = self.ws.relay("packet")
        self.assertIn("to: designer", out)
        self.assertIn("Open gate: legible-at-viewports", out)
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

    def test_verifier_needs_a_screenshot_per_viewport(self):
        rev = self.accept(self.ws.designer())
        data = self.ws.verifier(rev)
        data["screenshots"] = data["screenshots"][:1]
        code, _, err = self.ws.handoff(data)
        self.assertEqual(2, code)
        self.assertIn("2 viewports, 1 screenshots", err)

    def test_drift_during_measurement_is_rejected(self):
        rev = self.accept(self.ws.designer())
        self.ws.write("src/census.css", "body { background: #000 }  /* designer kept typing */\n")
        code, _, err = self.ws.handoff(self.ws.verifier(rev))
        self.assertEqual(2, code)
        self.assertIn("drifted during measurement", err)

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
        self.ws.write("src/census.css", "body { background: #000001 }\n")  # revert to the hashed content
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
        self.ws.relay("event", "--kind", "unblock", "--text", "Live Census is down for maintenance")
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
        ws.write("src/census.css", "body { background: #333 }\n")
        note = ws.write("src/notes.md", "increment\n")
        subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", "add", "-A"], cwd=ws.root, check=True)
        subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "lift"], cwd=ws.root, check=True)
        sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ws.root, capture_output=True, text=True, check=True).stdout.strip()
        code, out, err = ws.handoff(ws.designer(changed_files=["src/census.css", note], artifacts=[note]))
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


if __name__ == "__main__":
    unittest.main()
