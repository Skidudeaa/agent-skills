from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "casefile.py"


class CasefileTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.repo = self.root / "repo"
        self.repo.mkdir()
        self.git("init", "-q")
        self.git("config", "user.email", "test@example.com")
        self.git("config", "user.name", "Test")
        (self.repo / "app.py").write_text("VALUE = 1\n", encoding="utf-8")
        (self.repo / "consumer.py").write_text("from app import VALUE\n", encoding="utf-8")
        self.git("add", ".")
        self.git("commit", "-qm", "initial")
        self.run_dir = self.root / "run"
        self.case_dir = self.run_dir / "case"

    def tearDown(self) -> None:
        self.temp.cleanup()

    def git(self, *args: str) -> subprocess.CompletedProcess[str]:
        process = subprocess.run(
            ["git", "-C", str(self.repo), *args],
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
        )
        if process.returncode != 0:
            self.fail(f"git {' '.join(args)} failed: {process.stderr}")
        return process

    def raw_cli(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(SCRIPT), *args],
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
        )

    def cli(self, *args: str, expected: int = 0) -> subprocess.CompletedProcess[str]:
        process = self.raw_cli(*args)
        self.assertEqual(
            process.returncode,
            expected,
            msg=(
                f"command failed: {args}\n"
                f"exit={process.returncode}\nstdout={process.stdout}\nstderr={process.stderr}"
            ),
        )
        return process

    def init_case(self, *, mode: str = "incident") -> None:
        self.cli(
            "init",
            str(self.case_dir),
            "--repo",
            str(self.repo),
            "--mode",
            mode,
            "--scope",
            "app.py runtime contract",
            "--data-classification",
            "PRIVATE_CODE_NO_PHI",
            "--actor",
            "tester",
            "--session",
            "s1",
            "--harness",
            "unit",
        )

    def capture_text(self, text: str = "query evidence", *, kind: str = "query") -> str:
        return self.cli(
            "capture-artifact",
            str(self.case_dir),
            "--kind",
            kind,
            "--text",
            text,
            "--source",
            "unit-test",
        ).stdout.strip()

    def capture_source(self, path: str = "app.py") -> str:
        return self.cli(
            "capture-artifact",
            str(self.case_dir),
            "--kind",
            "source",
            "--from",
            str(self.repo / path),
        ).stdout.strip()

    def record(self, event_type: str, payload: dict[str, object], *artifacts: str) -> str:
        args = [
            "record",
            str(self.case_dir),
            "--type",
            event_type,
            "--payload-json",
            json.dumps(payload),
        ]
        for artifact in artifacts:
            args.extend(["--artifact-ref", artifact])
        return self.cli(*args).stdout.strip()

    def seed_clear_contract(self) -> tuple[str, str]:
        source_artifact = self.capture_source()
        check_artifact = self.capture_source("consumer.py")
        self.record(
            "expectation_asserted",
            {"source_kind": "contract", "text": "VALUE remains 1", "target": "app.py"},
            source_artifact,
        )
        self.record(
            "expectation_checked",
            {
                "expectation_id": "X-001",
                "result": "matched",
                "text": "source and direct consumer preserve VALUE=1",
            },
            check_artifact,
        )
        return source_artifact, check_artifact

    def seed_hypothesis(self) -> str:
        artifact = self.capture_source()
        self.record(
            "expectation_asserted",
            {
                "source_kind": "contract",
                "text": "VALUE remains 1",
                "target": "app.py",
            },
            artifact,
        )
        self.record(
            "hypothesis_opened",
            {
                "text": "the assignment changes the runtime value",
                "mechanism": "VALUE is assigned 2 before import",
            },
        )
        self.record(
            "probe_planned",
            {
                "question": "does the assignment control the failure?",
                "predictions": {"H-001": "baseline fails; correction passes; restoration fails"},
                "single_hypothesis_reason": "the paired counterfactual is uniquely discriminating",
            },
        )
        self.record(
            "observation_recorded",
            {
                "kind": "contradiction",
                "text": "the observed value violates the contract",
                "hypothesis_ids": ["H-001"],
                "expectation_id": "X-001",
            },
            artifact,
        )
        self.record(
            "observation_recorded",
            {
                "kind": "reachability",
                "text": "the runtime imports app.VALUE directly",
                "hypothesis_ids": ["H-001"],
            },
            artifact,
        )
        return artifact

    def run_probe(
        self,
        *,
        phase: str,
        state: str,
        exit_code: int,
        group: str = "cf-1",
        repetition: str = "repro-1",
        actor: str | None = None,
        session: str | None = None,
    ) -> None:
        args = [
            "run-probe",
            str(self.case_dir),
            "--probe-id",
            "P-001",
            "--hypothesis-id",
            "H-001",
            "--phase",
            phase,
            "--counterfactual-group",
            group,
            "--repetition-key",
            repetition,
            "--observed-state",
            state,
            "--oracle",
            f"process exits {exit_code}",
            "--expect-exit",
            str(exit_code),
            "--output-policy",
            "hash-only",
        ]
        if actor:
            args.extend(["--actor", actor])
        if session:
            args.extend(["--session", session])
        args.extend(["--", sys.executable, "-c", f"raise SystemExit({exit_code})"])
        self.cli(*args)

    def reach_w4(self) -> None:
        self.seed_hypothesis()
        self.run_probe(phase="baseline", state="failure", exit_code=1)
        self.run_probe(phase="baseline", state="failure", exit_code=1)
        self.run_probe(phase="intervention", state="success", exit_code=0)
        self.run_probe(phase="restoration", state="failure", exit_code=1)

    def events(self) -> list[dict[str, object]]:
        return [json.loads(line) for line in (self.case_dir / "events.jsonl").read_text(encoding="utf-8").splitlines()]

    def test_valid_w4_case_finalizes_confirmed(self) -> None:
        self.init_case()
        self.reach_w4()
        status = json.loads(self.cli("status", str(self.case_dir), "--json").stdout)
        self.assertEqual(status["derived_warrants"]["H-001"], "W4")
        self.cli(
            "finalize",
            str(self.case_dir),
            "--verdict",
            "confirmed",
            "--summary",
            "the assignment is causal",
            "--hypothesis-id",
            "H-001",
        )
        self.cli("validate", str(self.case_dir))
        report = (self.run_dir / "outputs" / "report.txt").read_text(encoding="utf-8")
        self.assertIn("RESIDUAL INVESTIGATION: CONFIRMED", report)
        self.assertIn("WARRANT: W4", report)

    def test_source_artifact_cannot_be_authored_inline(self) -> None:
        self.init_case()
        refused = self.cli(
            "capture-artifact",
            str(self.case_dir),
            "--kind",
            "source",
            "--text",
            "invented source evidence",
            expected=2,
        )
        self.assertIn("source artifacts require --from", refused.stderr)

    def test_command_receipt_cannot_be_manually_authored(self) -> None:
        self.init_case()
        refused = self.cli(
            "capture-artifact",
            str(self.case_dir),
            "--kind",
            "command-receipt",
            "--text",
            "invented command receipt",
            expected=2,
        )
        self.assertIn("can only be created by run-probe", refused.stderr)

    def test_clear_bounded_requires_checked_expectation(self) -> None:
        self.init_case(mode="audit")
        before = len(self.events())
        refused = self.cli(
            "finalize",
            str(self.case_dir),
            "--verdict",
            "clear-bounded",
            "--summary",
            "nothing found",
            expected=2,
        )
        self.assertIn("requires at least one evidence-backed expectation", refused.stderr)
        self.assertEqual(len(self.events()), before)

    def test_clear_bounded_rejects_reused_expectation_artifact_as_check(self) -> None:
        self.init_case(mode="audit")
        source_artifact = self.capture_source()
        self.record(
            "expectation_asserted",
            {"source_kind": "contract", "text": "VALUE remains 1", "target": "app.py"},
            source_artifact,
        )
        self.record(
            "expectation_checked",
            {"expectation_id": "X-001", "result": "matched", "text": "claimed matched"},
            source_artifact,
        )
        refused = self.cli(
            "finalize", str(self.case_dir),
            "--verdict", "clear-bounded",
            "--summary", "claimed clear",
            expected=2,
        )
        self.assertIn("independent check artifact", refused.stderr)

    def test_checked_expectation_allows_clear_bounded(self) -> None:
        self.init_case(mode="audit")
        self.seed_clear_contract()
        self.cli(
            "finalize",
            str(self.case_dir),
            "--verdict",
            "clear-bounded",
            "--summary",
            "bounded contract matched",
        )
        status = json.loads(self.cli("status", str(self.case_dir), "--json").stdout)
        self.assertEqual(status["finalization"]["verdict"], "clear-bounded")
        context = json.loads((self.case_dir / "context.json").read_text(encoding="utf-8"))
        self.assertEqual(context["expectation_checks"][0]["result"], "matched")

    def test_self_declared_second_replay_does_not_promote_w5(self) -> None:
        self.init_case()
        self.reach_w4()
        self.run_probe(
            phase="baseline", state="failure", exit_code=1,
            group="cf-2", repetition="repro-2", actor="other", session="s2",
        )
        self.run_probe(
            phase="intervention", state="success", exit_code=0,
            group="cf-2", repetition="repro-2", actor="other", session="s2",
        )
        self.run_probe(
            phase="restoration", state="failure", exit_code=1,
            group="cf-2", repetition="repro-2", actor="other", session="s2",
        )
        status = json.loads(self.cli("status", str(self.case_dir), "--json").stdout)
        self.assertEqual(status["derived_warrants"]["H-001"], "W4")

    def test_confirmed_below_w4_is_rejected_without_appending(self) -> None:
        self.init_case()
        self.seed_hypothesis()
        before = len(self.events())
        refused = self.cli(
            "finalize",
            str(self.case_dir),
            "--verdict",
            "confirmed",
            "--summary",
            "unsupported conclusion",
            "--hypothesis-id",
            "H-001",
            expected=2,
        )
        self.assertIn("requires compiler-derived W4", refused.stderr)
        self.assertEqual(len(self.events()), before)

    def test_target_sha_change_is_detected(self) -> None:
        self.init_case()
        (self.repo / "app.py").write_text("VALUE = 2\n", encoding="utf-8")
        self.git("add", ".")
        self.git("commit", "-qm", "new head")
        refused = self.cli("validate", str(self.case_dir), expected=2)
        self.assertIn("target SHA changed", refused.stderr)

    def test_artifact_tamper_is_detected(self) -> None:
        self.init_case()
        artifact_id = self.capture_text("immutable evidence")
        event = next(item for item in self.events() if item["event_type"] == "artifact_captured")
        storage = Path(event["payload"]["storage_path"])
        storage.write_text("tampered", encoding="utf-8")
        refused = self.cli("validate", str(self.case_dir), expected=2)
        self.assertIn("artifact digest mismatch", refused.stderr)
        self.assertTrue(artifact_id.startswith("A-"))

    def test_event_chain_tamper_is_detected(self) -> None:
        self.init_case()
        events = self.events()
        events[1]["payload"]["scope"] = "tampered"
        (self.case_dir / "events.jsonl").write_text(
            "\n".join(json.dumps(item, sort_keys=True, separators=(",", ":")) for item in events) + "\n",
            encoding="utf-8",
        )
        refused = self.cli("validate", str(self.case_dir), expected=2)
        self.assertIn("event_sha256 does not match", refused.stderr)

    def test_retraction_preserves_history_and_removes_active_hypothesis(self) -> None:
        self.init_case()
        self.seed_clear_contract()
        self.record(
            "hypothesis_opened",
            {"text": "temporary hypothesis", "mechanism": "temporary mechanism"},
        )
        self.cli(
            "retract",
            str(self.case_dir),
            "H-001",
            "--reason",
            "falsified by later evidence",
        )
        self.cli(
            "finalize",
            str(self.case_dir),
            "--verdict",
            "clear-bounded",
            "--summary",
            "bounded scope cleared after retraction",
        )
        snapshot = json.loads((self.case_dir / "snapshot.json").read_text(encoding="utf-8"))
        self.assertIn("H-001", snapshot["retracted_ids"])
        self.assertEqual(len([item for item in self.events() if item["event_type"] == "hypothesis_opened"]), 1)

    def test_open_gap_blocks_clear_until_closed(self) -> None:
        self.init_case()
        self.seed_clear_contract()
        artifact = self.capture_text("gap closure evidence")
        self.record(
            "gap_opened",
            {
                "surface": "runtime failure path",
                "reason": "hermetic harness unavailable",
                "consequence": "dynamic behavior unverified",
                "next_probe": "run isolated failure injection",
                "blocking": True,
            },
        )
        refused = self.cli(
            "finalize",
            str(self.case_dir),
            "--verdict",
            "clear-bounded",
            "--summary",
            "not actually clear",
            expected=2,
        )
        self.assertIn("blocking open gaps", refused.stderr)
        self.cli(
            "close-gap",
            str(self.case_dir),
            "G-001",
            "--reason",
            "bounded source contract was mechanically resolved",
            "--artifact-ref",
            artifact,
        )
        self.cli(
            "finalize",
            str(self.case_dir),
            "--verdict",
            "clear-bounded",
            "--summary",
            "bounded scope cleared",
        )

    def test_concurrent_writers_preserve_every_event(self) -> None:
        self.init_case()

        def write_hypothesis(index: int) -> subprocess.CompletedProcess[str]:
            return self.raw_cli(
                "record",
                str(self.case_dir),
                "--type",
                "hypothesis_opened",
                "--payload-json",
                json.dumps({"text": f"hypothesis {index}", "mechanism": f"mechanism {index}"}),
            )

        with ThreadPoolExecutor(max_workers=8) as executor:
            results = list(executor.map(write_hypothesis, range(16)))
        failures = [item for item in results if item.returncode != 0]
        self.assertFalse(failures, msg="\n".join(item.stderr for item in failures))
        events = self.events()
        hypothesis_ids = [
            item["payload"]["hypothesis_id"]
            for item in events
            if item["event_type"] == "hypothesis_opened"
        ]
        self.assertEqual(len(hypothesis_ids), 16)
        self.assertEqual(len(set(hypothesis_ids)), 16)
        self.cli("validate", str(self.case_dir))

    def test_materialization_is_deterministic(self) -> None:
        self.init_case()
        self.record(
            "hypothesis_opened",
            {"text": "stable hypothesis", "mechanism": "stable mechanism"},
        )
        self.cli("materialize", str(self.case_dir))
        first = hashlib.sha256((self.case_dir / "snapshot.json").read_bytes()).hexdigest()
        self.cli("materialize", str(self.case_dir))
        second = hashlib.sha256((self.case_dir / "snapshot.json").read_bytes()).hexdigest()
        self.assertEqual(first, second)

    def test_context_contains_complete_fresh_session_state(self) -> None:
        self.init_case()
        artifact = self.seed_hypothesis()
        self.record(
            "gap_opened",
            {
                "surface": "counterfactual",
                "reason": "intervention not yet run",
                "consequence": "warrant capped below W4",
                "next_probe": "run paired intervention",
                "blocking": True,
            },
            artifact,
        )
        self.cli("materialize", str(self.case_dir))
        context = json.loads((self.case_dir / "context.json").read_text(encoding="utf-8"))
        self.assertEqual(context["hypotheses"][0]["hypothesis_id"], "H-001")
        self.assertEqual(context["expectations"][0]["expectation_id"], "X-001")
        self.assertEqual(context["probes"][0]["probe_id"], "P-001")
        self.assertEqual(context["open_gaps"][0]["gap_id"], "G-001")
        self.assertTrue(context["artifacts"])
        self.assertTrue(context["chain_head"])

    def test_probe_that_mutates_target_is_preserved_and_invalidates_case(self) -> None:
        self.init_case()
        self.seed_hypothesis()
        refused = self.cli(
            "run-probe",
            str(self.case_dir),
            "--probe-id",
            "P-001",
            "--hypothesis-id",
            "H-001",
            "--phase",
            "baseline",
            "--counterfactual-group",
            "cf-dirty",
            "--repetition-key",
            "dirty",
            "--observed-state",
            "success",
            "--oracle",
            "command exits zero",
            "--expect-exit",
            "0",
            "--output-policy",
            "hash-only",
            "--",
            sys.executable,
            "-c",
            "from pathlib import Path; Path('dirty-probe.txt').write_text('x')",
            expected=2,
        )
        self.assertIn("target worktree is dirty", refused.stderr)
        events = self.events()
        self.assertTrue(any(item["event_type"] == "probe_executed" for item in events))
        self.assertTrue(
            any(
                item["event_type"] == "artifact_captured"
                and item["payload"]["kind"] == "command-receipt"
                for item in events
            )
        )
        validation = json.loads((self.case_dir / "validation.json").read_text(encoding="utf-8"))
        self.assertFalse(validation["valid"])

    def test_hash_only_probe_persists_receipt_not_raw_output(self) -> None:
        self.init_case()
        self.seed_hypothesis()
        result = self.cli(
            "run-probe",
            str(self.case_dir),
            "--probe-id",
            "P-001",
            "--hypothesis-id",
            "H-001",
            "--phase",
            "baseline",
            "--counterfactual-group",
            "cf-1",
            "--repetition-key",
            "r1",
            "--observed-state",
            "failure",
            "--oracle",
            "exit 1",
            "--expect-exit",
            "1",
            "--output-policy",
            "hash-only",
            "--",
            sys.executable,
            "-c",
            "print('SENSITIVE-OUTPUT'); raise SystemExit(1)",
        )
        self.assertNotIn("SENSITIVE-OUTPUT", result.stdout)
        artifacts = [item for item in self.events() if item["event_type"] == "artifact_captured"]
        self.assertTrue(any(item["payload"]["kind"] == "command-receipt" for item in artifacts))
        self.assertFalse(any(item["payload"]["kind"] == "command-output" for item in artifacts))

    def test_init_rejects_dirty_or_untracked_worktree(self) -> None:
        (self.repo / "scratch.txt").write_text("untracked\n", encoding="utf-8")
        refused = self.cli(
            "init",
            str(self.case_dir),
            "--repo",
            str(self.repo),
            "--mode",
            "audit",
            "--scope",
            "dirty target",
            "--data-classification",
            "PRIVATE_CODE_NO_PHI",
            expected=2,
        )
        self.assertIn("requires a clean worktree", refused.stderr)

    def test_init_rejects_historical_sha_without_detached_worktree(self) -> None:
        original = self.git("rev-parse", "HEAD").stdout.strip()
        (self.repo / "app.py").write_text("VALUE = 2\n", encoding="utf-8")
        self.git("add", ".")
        self.git("commit", "-qm", "second")
        refused = self.cli(
            "init",
            str(self.case_dir),
            "--repo",
            str(self.repo),
            "--target-sha",
            original,
            "--mode",
            "audit",
            "--scope",
            "historical target",
            "--data-classification",
            "PRIVATE_CODE_NO_PHI",
            expected=2,
        )
        self.assertIn("use residual-lab for a detached historical target", refused.stderr)

    def test_source_artifact_is_bound_to_exact_git_target(self) -> None:
        self.init_case()
        artifact_id = self.capture_source()
        artifact_event = next(
            item for item in self.events()
            if item["event_type"] == "artifact_captured"
            and item["payload"]["artifact_id"] == artifact_id
        )
        metadata = artifact_event["payload"]["metadata"]
        self.assertEqual(metadata["repo_relative"], "app.py")
        self.assertEqual(metadata["target_sha"], self.git("rev-parse", "HEAD").stdout.strip())
        expected = self.git("show", f"{metadata['target_sha']}:app.py").stdout.encode("utf-8")
        stored = Path(artifact_event["payload"]["storage_path"]).read_bytes()
        self.assertEqual(stored, expected)
        self.cli("validate", str(self.case_dir))

    def test_phi_present_classification_is_refused(self) -> None:
        refused = self.cli(
            "init",
            str(self.case_dir),
            "--repo",
            str(self.repo),
            "--mode",
            "audit",
            "--scope",
            "unsafe",
            "--data-classification",
            "PHI_PRESENT_PROHIBITED",
            expected=2,
        )
        self.assertIn("refusing", refused.stderr)


if __name__ == "__main__":
    unittest.main()
