from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "fracture_review.py"


class FractureReviewCLITests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.repo = self.root / "repo"
        self.repo.mkdir()
        self.ledger_dir = self.root / "ledger"
        self.ledger_dir.mkdir()
        self.git("init", "-q")
        self.git("config", "user.email", "test@example.com")
        self.git("config", "user.name", "Test")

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

    def raw_cli(
        self,
        *args: str,
        cwd: Path | None = None,
    ) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(SCRIPT), *args],
            cwd=cwd or self.repo,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
        )

    def cli(
        self,
        *args: str,
        expected: int = 0,
        cwd: Path | None = None,
    ) -> subprocess.CompletedProcess[str]:
        process = self.raw_cli(*args, cwd=cwd)
        self.assertEqual(
            process.returncode,
            expected,
            msg=(
                f"command failed: {args}\n"
                f"exit={process.returncode}\nstdout={process.stdout}\nstderr={process.stderr}"
            ),
        )
        return process

    def commit_file(self, path: str, content: str) -> None:
        absolute = self.repo / path
        absolute.parent.mkdir(parents=True, exist_ok=True)
        absolute.write_text(content, encoding="utf-8")
        self.git("add", path)
        self.git("commit", "-qm", f"add {path}")

    def init_ledger(self, name: str = "review.json", *extra: str) -> Path:
        ledger = self.ledger_dir / name
        self.cli("init", "--repo", str(self.repo), "--out", str(ledger), *extra)
        return ledger

    def capture_command(self, ledger: Path, source: str, *, expected_exit: int = 0) -> str:
        result = self.cli(
            "capture-command",
            str(ledger),
            "--expect-exit",
            str(expected_exit),
            "--",
            sys.executable,
            "-c",
            source,
        )
        data = json.loads(ledger.read_text(encoding="utf-8"))
        return data["coverage"]["commands_executed"][-1]["id"]

    def add_edge(
        self,
        ledger: Path,
        *,
        result: str,
        refs: list[str],
        producer: str = "changed surface",
        consumer: str = "runtime contract",
    ) -> str:
        args = [
            "record-edge",
            str(ledger),
            "--producer",
            producer,
            "--consumer",
            consumer,
            "--contract",
            "observable behavior remains correct",
            "--result",
            result,
            "--mechanism",
            "captured source and probe establish the edge",
        ]
        for ref in refs:
            args.extend(["--evidence-ref", ref])
        self.cli(*args)
        data = json.loads(ledger.read_text(encoding="utf-8"))
        return data["coverage"]["contract_edges_examined"][-1]["id"]

    def test_capture_only_finalizes_unproven_not_clear(self) -> None:
        self.commit_file("sample.py", "value = 1\n")
        (self.repo / "sample.py").write_text("value = 2\n", encoding="utf-8")
        ledger = self.init_ledger()

        self.cli("capture-changed", str(ledger))
        finalized = self.cli("finalize", str(ledger)).stdout
        rendered = self.cli("render", str(ledger)).stdout

        self.assertIn("FINALIZED UNPROVEN", finalized)
        self.assertIn("FRACTURE REVIEW: UNPROVEN", rendered)
        self.assertIn("UNEXAMINED: sample.py", rendered)

    def test_clear_requires_typed_semantic_verification(self) -> None:
        self.commit_file("sample.py", "value = 1\n")
        (self.repo / "sample.py").write_text("value = 2\n", encoding="utf-8")
        ledger = self.init_ledger()
        self.cli("capture-changed", str(ledger))
        command_id = self.capture_command(ledger, "print('value contract checked')")
        edge_id = self.add_edge(ledger, result="matched", refs=["S-001", command_id])
        self.cli(
            "mark-verified",
            str(ledger),
            "sample.py",
            "--method",
            "command",
            "--reason",
            "source-to-runtime contract matched under the recorded probe",
            "--evidence-ref",
            "S-001",
            "--evidence-ref",
            command_id,
            "--evidence-ref",
            edge_id,
        )
        self.cli("finalize", str(ledger))
        rendered = self.cli("render", str(ledger)).stdout

        self.assertIn("FRACTURE REVIEW: CLEAR", rendered)
        self.assertIn("review verified=1", rendered)

    def test_narrative_reproduction_without_command_is_rejected(self) -> None:
        self.commit_file("mod.py", "x = 1\n")
        (self.repo / "mod.py").write_text("x = 2\n", encoding="utf-8")
        ledger = self.init_ledger()
        self.cli("capture-changed", str(ledger))
        self.cli(
            "record-query",
            str(ledger),
            "--tool",
            "git",
            "--query",
            "consumer search",
            "--result",
            "runtime reads x",
            "--evidence-ref",
            "S-001",
        )
        edge_id = self.add_edge(ledger, result="mismatch", refs=["S-001", "Q-001"])
        finding = self.ledger_dir / "finding.json"
        finding.write_text(
            json.dumps(
                {
                    "severity": "defect",
                    "claim": "Runtime observes the wrong value",
                    "mechanism": "The changed assignment reaches the consumer",
                    "impact": {"kind": "wrong value", "condition": "module import"},
                    "affected_paths": ["mod.py"],
                    "evidence_refs": ["S-001", edge_id],
                    "proof": {
                        "kind": "reproduction",
                        "prediction": "probe fails",
                        "observed": "agent says it failed",
                        "evidence_refs": ["S-001", edge_id],
                    },
                    "attribution": "introduced",
                    "falsification": [
                        {
                            "attempt": "searched for overwrite",
                            "result": "survived",
                            "evidence_refs": [edge_id],
                        }
                    ],
                    "minimal_correction": "restore the contract",
                    "disposition": "auto",
                    "root_cause_key": "mod-x",
                }
            ),
            encoding="utf-8",
        )
        refused = self.cli(
            "record-finding",
            str(ledger),
            "--from",
            str(finding),
            expected=2,
        )
        self.assertIn("requires evidence types: C", refused.stderr)

    def test_valid_command_backed_finding_finalizes_fix(self) -> None:
        self.commit_file("mod.py", "x = 1\n")
        (self.repo / "mod.py").write_text("x = 2\n", encoding="utf-8")
        ledger = self.init_ledger()
        self.cli("capture-changed", str(ledger))
        command_id = self.capture_command(
            ledger,
            "import sys; print('contract mismatch'); sys.exit(7)",
            expected_exit=7,
        )
        edge_id = self.add_edge(ledger, result="mismatch", refs=["S-001", command_id])
        finding = self.ledger_dir / "finding.json"
        finding.write_text(
            json.dumps(
                {
                    "severity": "defect",
                    "claim": "Runtime observes 2 instead of the contracted value 1",
                    "mechanism": "The changed assignment reaches the runtime consumer",
                    "impact": {"kind": "wrong runtime value", "condition": "mod.py is imported"},
                    "affected_paths": ["mod.py"],
                    "evidence_refs": ["S-001", command_id, edge_id],
                    "proof": {
                        "kind": "reproduction",
                        "prediction": "the issue-specific probe exits 7",
                        "observed": f"{command_id} exited 7",
                        "evidence_refs": [command_id],
                    },
                    "attribution": "introduced",
                    "falsification": [
                        {
                            "attempt": "checked the direct consumer contract",
                            "result": "survived",
                            "evidence_refs": [command_id, edge_id],
                        }
                    ],
                    "minimal_correction": "Restore the contracted assignment",
                    "disposition": "auto",
                    "root_cause_key": "mod-x-assignment",
                }
            ),
            encoding="utf-8",
        )
        self.cli("record-finding", str(ledger), "--from", str(finding))
        self.cli("finalize", str(ledger))
        rendered = self.cli("render", str(ledger)).stdout
        self.assertIn("FRACTURE REVIEW: FIX", rendered)
        self.assertIn("F-001 DEFECT AUTO", rendered)
        self.assertIn("PATHS: mod.py", rendered)

    def test_hash_only_command_persists_no_raw_output(self) -> None:
        self.commit_file("mod.py", "x = 1\n")
        (self.repo / "mod.py").write_text("x = 2\n", encoding="utf-8")
        ledger = self.init_ledger()
        self.cli("capture-changed", str(ledger))
        result = self.cli(
            "capture-command",
            str(ledger),
            "--output-policy",
            "hash-only",
            "--expect-exit",
            "0",
            "--",
            sys.executable,
            "-c",
            "print('SECRET-VALUE')",
        )
        self.assertNotIn("SECRET-VALUE", result.stdout)
        data = json.loads(ledger.read_text(encoding="utf-8"))
        entry = data["coverage"]["commands_executed"][0]
        self.assertEqual(entry["output_policy"], "hash-only")
        self.assertIsNone(entry["log_path"])
        self.assertIsNone(entry["log_sha256"])
        self.cli("validate", str(ledger), expected=2)  # still unfinalized

    def test_source_artifact_tamper_is_detected(self) -> None:
        self.commit_file("mod.py", "x = 1\n")
        (self.repo / "mod.py").write_text("x = 2\n", encoding="utf-8")
        ledger = self.init_ledger()
        self.cli("capture-changed", str(ledger))
        data = json.loads(ledger.read_text(encoding="utf-8"))
        artifact = Path(data["coverage"]["content_supplied"][0]["artifact_path"])
        artifact.write_text("tampered\n", encoding="utf-8")
        refused = self.cli("finalize", str(ledger), expected=2)
        self.assertIn("sha256 mismatch", refused.stderr)

    def test_retraction_is_append_only(self) -> None:
        self.commit_file("mod.py", "x = 1\n")
        (self.repo / "mod.py").write_text("x = 2\n", encoding="utf-8")
        ledger = self.init_ledger()
        self.cli("capture-changed", str(ledger))
        self.cli(
            "record-query",
            str(ledger),
            "--tool",
            "git",
            "--query",
            "initial consumer search",
            "--result",
            "superseded result",
        )
        self.cli(
            "retract",
            str(ledger),
            "Q-001",
            "--reason",
            "query used the wrong symbol",
        )
        data = json.loads(ledger.read_text(encoding="utf-8"))
        self.assertEqual(data["coverage"]["queries_executed"][0]["id"], "Q-001")
        self.assertEqual(data["retractions"][0]["target_id"], "Q-001")
        self.cli("finalize", str(ledger))
        rendered = self.cli("render", str(ledger)).stdout
        self.assertIn("retractions=1", self.cli("status", str(ledger)).stdout)
        self.assertNotIn("initial consumer search", rendered)

    def test_concurrent_writers_do_not_lose_updates(self) -> None:
        self.commit_file("mod.py", "x = 1\n")
        (self.repo / "mod.py").write_text("x = 2\n", encoding="utf-8")
        ledger = self.init_ledger()
        self.cli("capture-changed", str(ledger))

        def write_query(index: int) -> subprocess.CompletedProcess[str]:
            return self.raw_cli(
                "record-query",
                str(ledger),
                "--tool",
                "worker",
                "--query",
                f"query-{index}",
                "--result",
                f"result-{index}",
            )

        with ThreadPoolExecutor(max_workers=8) as executor:
            results = list(executor.map(write_query, range(12)))
        failures = [item for item in results if item.returncode != 0]
        self.assertFalse(failures, msg="\n".join(item.stderr for item in failures))
        data = json.loads(ledger.read_text(encoding="utf-8"))
        queries = data["coverage"]["queries_executed"]
        self.assertEqual(len(queries), 12)
        self.assertEqual(len({item["id"] for item in queries}), 12)

    def test_sensitive_path_requires_verified_consumer_before_exclusion(self) -> None:
        self.commit_file("config.py", "def load_env(): return 'safe'\n")
        (self.repo / ".env").write_text("SECRET=value\n", encoding="utf-8")
        ledger = self.init_ledger()
        refused = self.cli("capture-changed", str(ledger), expected=2)
        self.assertIn("sensitive-looking path", refused.stderr)
        refused_exclusion = self.cli(
            "exclude-path",
            str(ledger),
            ".env",
            "--kind",
            "sensitive",
            "--reason",
            "secret-bearing source cannot be captured",
            expected=2,
        )
        self.assertIn("requires a matched consumer", refused_exclusion.stderr)

        self.cli("capture-span", str(ledger), "config.py", "1", "1", "--covers", ".env")
        self.cli(
            "record-query",
            str(ledger),
            "--tool",
            "git",
            "--query",
            "environment loader consumer",
            "--result",
            "config.py is the bounded consumer",
            "--evidence-ref",
            "S-001",
        )
        edge_id = self.add_edge(
            ledger,
            result="matched",
            refs=["S-001", "Q-001"],
            producer=".env schema",
            consumer="config.py:load_env",
        )
        self.cli(
            "exclude-path",
            str(ledger),
            ".env",
            "--kind",
            "sensitive",
            "--reason",
            "raw secret-bearing source excluded; sanitized consumer contract examined",
            "--evidence-ref",
            edge_id,
        )
        self.cli("finalize", str(ledger))
        self.assertIn("FRACTURE REVIEW: CLEAR", self.cli("render", str(ledger)).stdout)

    def test_gap_marks_path_unproven(self) -> None:
        self.commit_file("mod.py", "x = 1\n")
        (self.repo / "mod.py").write_text("x = 2\n", encoding="utf-8")
        ledger = self.init_ledger()
        self.cli("capture-changed", str(ledger))
        self.cli(
            "record-gap",
            str(ledger),
            "--path",
            "mod.py",
            "--surface",
            "runtime consumer",
            "--reason",
            "no hermetic execution boundary",
            "--consequence",
            "behavior remains unverified",
            "--next-check",
            "run the repository-defined isolated probe",
            "--evidence-ref",
            "S-001",
        )
        self.cli("finalize", str(ledger))
        rendered = self.cli("render", str(ledger)).stdout
        self.assertIn("FRACTURE REVIEW: UNPROVEN", rendered)
        self.assertIn("G-001 [mod.py]", rendered)

    def test_target_staleness_is_detected(self) -> None:
        self.commit_file("stale.py", "value = 1\n")
        (self.repo / "stale.py").write_text("value = 2\n", encoding="utf-8")
        ledger = self.init_ledger()
        (self.repo / "stale.py").write_text("value = 3\n", encoding="utf-8")
        status = self.cli("status", str(ledger), expected=3)
        self.assertIn("TARGET: STALE", status.stdout)
        validate = self.cli("validate", str(ledger), expected=2)
        self.assertIn("review target changed", validate.stderr)

    def test_capture_changed_handles_delete_rename_and_untracked(self) -> None:
        self.commit_file("delete_me.py", "a\nb\nc\n")
        self.commit_file("rename_me.py", "same\ncontent\n")
        self.git("mv", "rename_me.py", "renamed.py")
        (self.repo / "delete_me.py").unlink()
        (self.repo / "new.py").write_text("new\nfile\n", encoding="utf-8")
        ledger = self.init_ledger()
        result = self.cli("capture-changed", str(ledger))
        self.assertIn("delete_me.py", result.stdout)
        self.assertIn("new.py", result.stdout)
        self.assertIn("renamed.py", result.stdout)
        data = json.loads(ledger.read_text(encoding="utf-8"))
        statuses = {
            item["path"]: (item["status"], item["review_status"])
            for item in data["coverage"]["changed_path_coverage"]
        }
        self.assertEqual(statuses["delete_me.py"], ("full", "unexamined"))
        self.assertEqual(statuses["new.py"], ("full", "unexamined"))
        self.assertEqual(statuses["renamed.py"], ("full", "unexamined"))

    def test_ledger_inside_repo_is_rejected(self) -> None:
        self.commit_file("a.py", "x = 1\n")
        (self.repo / "a.py").write_text("x = 2\n", encoding="utf-8")
        refused = self.cli(
            "init",
            "--repo",
            str(self.repo),
            "--out",
            str(self.repo / "review.json"),
            expected=2,
        )
        self.assertIn("must live outside", refused.stderr)


if __name__ == "__main__":
    unittest.main()
