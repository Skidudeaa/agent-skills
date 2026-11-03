from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "residual_lab.py"


def run(
    command: list[str],
    *,
    cwd: Path,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        command,
        cwd=cwd,
        env=env,
        text=True,
        capture_output=True,
        check=False,
    )


def git(repo: Path, *args: str) -> None:
    completed = run(["git", *args], cwd=repo)
    if completed.returncode != 0:
        raise AssertionError(f"git {' '.join(args)} failed:\n{completed.stdout}\n{completed.stderr}")


def parse_assignments(output: str) -> dict[str, str]:
    return dict(line.split("=", 1) for line in output.splitlines() if "=" in line)


class ResidualLabTests(unittest.TestCase):
    def make_repo(self) -> tuple[tempfile.TemporaryDirectory[str], Path]:
        temporary = tempfile.TemporaryDirectory()
        repo = Path(temporary.name) / "repo"
        repo.mkdir()
        git(repo, "init", "-q")
        git(repo, "config", "user.email", "test@example.com")
        git(repo, "config", "user.name", "Test User")
        (repo / "app.py").write_text(
            "import requests\n\ndef fetch(url):\n    return requests.get(url)\n",
            encoding="utf-8",
        )
        (repo / "consumer.py").write_text(
            "from app import fetch\n\ndef call(url):\n    return fetch(url)\n",
            encoding="utf-8",
        )
        git(repo, "add", "app.py", "consumer.py")
        git(repo, "commit", "-m", "initial")
        return temporary, repo

    def prepare(
        self,
        repo: Path,
        state_root: Path,
        *extra: str,
    ) -> tuple[Path, subprocess.CompletedProcess[str]]:
        completed = run(
            [
                sys.executable,
                str(SCRIPT),
                "prepare",
                "--repo",
                str(repo),
                "--state-root",
                str(state_root),
                "--scope",
                "app.fetch error boundary",
                "--data-classification",
                "PRIVATE_CODE_NO_PHI",
                *extra,
            ],
            cwd=repo,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        values = parse_assignments(completed.stdout)
        self.assertIn("RUN_DIR", values, completed.stdout)
        return Path(values["RUN_DIR"]), completed

    def close(self, repo: Path, run_dir: Path, *extra: str) -> subprocess.CompletedProcess[str]:
        return run(
            [sys.executable, str(SCRIPT), "close", str(run_dir), *extra],
            cwd=repo,
        )

    def test_prepare_freezes_committed_head_and_generates_restricted_static_launcher(self) -> None:
        temporary, repo = self.make_repo()
        self.addCleanup(temporary.cleanup)
        (repo / "scratch.txt").write_text("untracked source data\n", encoding="utf-8")
        (repo / "app.py").write_text(
            "import requests\n\ndef fetch(url):\n    return requests.post(url)\n",
            encoding="utf-8",
        )

        run_dir, completed = self.prepare(repo, Path(temporary.name) / "state")
        manifest = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))
        worktree = Path(manifest["worktree"])

        self.assertEqual(manifest["schema_version"], 2)
        self.assertEqual(manifest["status"], "ready")
        self.assertTrue(manifest["source_dirty_excluded"])
        self.assertEqual(manifest["harness_mode"], "static-readonly-surveillance")
        self.assertFalse(manifest["dynamic_provocation_authorized"])
        self.assertFalse(manifest["model_pinned"])
        self.assertEqual(manifest["data_classification"], "PRIVATE_CODE_NO_PHI")
        self.assertEqual(manifest["scope"], "app.fetch error boundary")
        self.assertIn("MODEL=UNPINNED", completed.stdout)
        self.assertIn("requests.get", (worktree / "app.py").read_text(encoding="utf-8"))
        self.assertNotIn("requests.post", (worktree / "app.py").read_text(encoding="utf-8"))
        self.assertFalse((worktree / "scratch.txt").exists())

        for relative in (
            "artifacts/bullseye.json",
            "artifacts/bullseye.txt",
            "artifacts/archaeology.json",
            "artifacts/archaeology.txt",
            "harness/SKILL.md",
            "harness/program-doctrine.md",
            "harness/casefile.py",
            "harness/residual_lab.py",
            "harness/bullseye.py",
            "harness/environment.json",
            "harness/PROMPT.txt",
            "harness/casefile-agent",
            "case/events.jsonl",
            "case/snapshot.json",
            "case/context.json",
            "claude-settings.json",
            "run-claude-readonly.sh",
        ):
            self.assertTrue((run_dir / relative).exists(), relative)

        launcher_path = run_dir / "run-claude-readonly.sh"
        launcher = launcher_path.read_text(encoding="utf-8")
        self.assertIn("claude --restricted --bare -p", launcher)
        self.assertIn('--tools "Read,Grep,Glob,Edit,Write,Bash"', launcher)
        self.assertIn('--disallowedTools "WebFetch" "WebSearch" "mcp__*" "Agent"', launcher)
        self.assertIn("--permission-mode dontAsk", launcher)
        self.assertIn("--no-session-persistence", launcher)
        self.assertIn("--max-turns 80", launcher)
        self.assertIn("complete-run", launcher)
        self.assertIn("CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1", launcher)
        self.assertNotIn("--dangerously-skip-permissions", launcher)
        syntax = run(["bash", "-n", str(launcher_path)], cwd=repo)
        self.assertEqual(syntax.returncode, 0, syntax.stderr)

        wrapper_path = run_dir / "harness" / "casefile-agent"
        wrapper_syntax = run(["sh", "-n", str(wrapper_path)], cwd=repo)
        self.assertEqual(wrapper_syntax.returncode, 0, wrapper_syntax.stderr)
        refused_probe = run([str(wrapper_path), "run-probe"], cwd=repo)
        self.assertEqual(refused_probe.returncode, 2)
        self.assertIn("not allowed in static lab", refused_probe.stderr)

        settings = json.loads((run_dir / "claude-settings.json").read_text(encoding="utf-8"))
        deny = settings["permissions"]["deny"]
        allow = settings["permissions"]["allow"]
        self.assertNotIn("Bash", deny)
        self.assertIn("WebFetch", deny)
        self.assertIn("WebSearch", deny)
        self.assertIn("mcp__*", deny)
        self.assertIn("Agent", deny)
        # Bash rules are literal command prefixes: '//' (Read/Edit absolute-path syntax) matched nothing
        self.assertFalse(any(rule.startswith("Bash(//") for rule in allow))
        self.assertIn(f"Bash({wrapper_path.resolve().as_posix()} *)", allow)
        self.assertIn("Bash(casefile-agent *)", allow)
        self.assertIn(f"export PATH={wrapper_path.parent}", launcher)
        case_dir = run_dir / "case"
        for shape in ([str(case_dir), "status", "--json"], ["status", str(case_dir), "--json"], ["status", "--json"]):
            tolerated = run([str(wrapper_path), *shape], cwd=repo)
            self.assertEqual(tolerated.returncode, 0, (shape, tolerated.stderr))
            self.assertIn("case_id", tolerated.stdout)
        self.assertTrue(any(rule.startswith("Edit(//") and "scratch" in rule for rule in allow))
        self.assertTrue(any(rule.startswith("Edit(//") and "worktree" in rule for rule in deny))
        self.assertTrue(any(rule.startswith("Edit(//") and "/case/" in rule for rule in deny))
        self.assertFalse(any(rule.startswith("Edit(//") and "artifacts" in rule for rule in allow))

        fake_bin = Path(temporary.name) / "fake-bin"
        fake_bin.mkdir()
        fake_args = Path(temporary.name) / "claude-args.json"
        fake_claude = fake_bin / "claude"
        fake_claude.write_text(
            """#!/usr/bin/env python3
import json
import os
from pathlib import Path
import subprocess
import sys
if sys.argv[1:] == ["--version"]:
    print("2.1.248 (Claude Code)")
    raise SystemExit(0)
Path(os.environ["FAKE_CLAUDE_ARGS"]).write_text(json.dumps(sys.argv[1:]) + "\\n", encoding="utf-8")
agent = os.environ["RESIDUAL_CASEFILE_AGENT"]
def call(*args):
    completed = subprocess.run([agent, *args], text=True, capture_output=True, check=False)
    if completed.returncode != 0:
        sys.stderr.write(completed.stderr)
        raise SystemExit(completed.returncode)
    return completed.stdout.strip()
case_manifest = json.loads((Path(os.environ["RESIDUAL_CASE_DIR"]) / "manifest.json").read_text(encoding="utf-8"))
source_artifact = call("capture-artifact", "--kind", "source", "--from", str(Path(case_manifest["repo_root"]) / "app.py"))
consumer_artifact = call("capture-artifact", "--kind", "source", "--from", str(Path(case_manifest["repo_root"]) / "consumer.py"))
call(
    "record", "--type", "expectation_asserted",
    "--payload-json", json.dumps({"source_kind": "contract", "text": "fetch preserves the declared caller contract", "target": "app.py:fetch"}),
    "--artifact-ref", source_artifact,
)
call(
    "record", "--type", "expectation_checked",
    "--payload-json", json.dumps({"expectation_id": "X-001", "result": "matched", "text": "bounded source and direct consumer agree"}),
    "--artifact-ref", consumer_artifact,
)
call("finalize", "--verdict", "clear-bounded", "--summary", "bounded static scope cleared")
print('{"result":"static audit complete"}')
""",
            encoding="utf-8",
        )
        fake_claude.chmod(0o700)
        environment = os.environ.copy()
        environment["PATH"] = f"{fake_bin}:{environment['PATH']}"
        environment["FAKE_CLAUDE_ARGS"] = str(fake_args)
        launched = run([str(launcher_path)], cwd=repo, env=environment)
        self.assertEqual(launched.returncode, 0, f"stdout={launched.stdout}\nstderr={launched.stderr}")
        invoked_args = json.loads(fake_args.read_text(encoding="utf-8"))
        self.assertEqual(invoked_args[0:3], ["--restricted", "--bare", "-p"])
        self.assertIn("--settings", invoked_args)
        self.assertIn("--no-session-persistence", invoked_args)
        self.assertIn("--output-format", invoked_args)
        self.assertNotIn("--model", invoked_args)
        runtime = json.loads((run_dir / "harness" / "claude-runtime.json").read_text(encoding="utf-8"))
        self.assertEqual(runtime["exit_status"], 0)
        self.assertTrue(runtime["result_sha256"])
        completed_manifest = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(completed_manifest["status"], "completed")
        self.assertEqual(completed_manifest["artifact_status"], "valid")
        self.assertEqual(completed_manifest["investigation_status"], "clear-bounded")
        self.assertTrue((run_dir / "outputs" / "report.txt").is_file())

        status = run([sys.executable, str(SCRIPT), "status", str(run_dir)], cwd=repo)
        self.assertEqual(status.returncode, 0, status.stderr)
        status_payload = json.loads(status.stdout)
        self.assertTrue(status_payload["target_head_matches"])
        self.assertEqual(status_payload["worktree_status_current"], [])
        self.assertEqual(status_payload["casefile_status"]["finalization"]["verdict"], "clear-bounded")

        closed = self.close(repo, run_dir)
        self.assertEqual(closed.returncode, 0, closed.stderr)
        self.assertFalse(worktree.exists())

    def test_imported_coverage_is_snapshotted_and_labeled_caller_asserted(self) -> None:
        temporary, repo = self.make_repo()
        self.addCleanup(temporary.cleanup)
        coverage = {
            "meta": {"format": 3, "version": "7.13.3", "branch_coverage": True},
            "files": {
                "app.py": {
                    "executed_lines": [1, 3],
                    "missing_lines": [4],
                    "excluded_lines": [],
                    "executed_branches": [],
                    "missing_branches": [],
                    "summary": {
                        "covered_lines": 2,
                        "num_statements": 3,
                        "missing_lines": 1,
                        "excluded_lines": 0,
                        "num_branches": 0,
                        "covered_branches": 0,
                        "missing_branches": 0,
                    },
                    "functions": {
                        "fetch": {
                            "executed_lines": [],
                            "missing_lines": [4],
                            "excluded_lines": [],
                            "executed_branches": [],
                            "missing_branches": [],
                            "summary": {
                                "covered_lines": 0,
                                "num_statements": 1,
                                "missing_lines": 1,
                                "excluded_lines": 0,
                                "num_branches": 0,
                                "covered_branches": 0,
                                "missing_branches": 0,
                            },
                        },
                        "": {
                            "executed_lines": [1, 3],
                            "missing_lines": [],
                            "excluded_lines": [],
                            "executed_branches": [],
                            "missing_branches": [],
                            "summary": {
                                "covered_lines": 2,
                                "num_statements": 2,
                                "missing_lines": 0,
                                "excluded_lines": 0,
                                "num_branches": 0,
                                "covered_branches": 0,
                                "missing_branches": 0,
                            },
                        },
                    },
                }
            },
        }
        coverage_path = repo / "coverage.json"
        coverage_path.write_text(json.dumps(coverage), encoding="utf-8")

        run_dir, _ = self.prepare(
            repo,
            Path(temporary.name) / "state",
            "--import-coverage",
            "coverage.json",
        )
        manifest = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["coverage_mode"], "imported")
        self.assertIn("caller-asserted", manifest["coverage_target_correlation"])
        snapshot = Path(manifest["coverage_snapshot"])
        self.assertTrue(snapshot.is_file())
        self.assertEqual(snapshot.read_bytes(), coverage_path.read_bytes())
        report = json.loads((run_dir / "artifacts" / "bullseye.json").read_text(encoding="utf-8"))
        self.assertEqual(report["coverage"]["meta"]["branch_coverage"], True)
        self.assertEqual(report["coverage"]["mapped_files"], 1)
        self.assertTrue(any(item["qualname"] == "fetch" for item in report["targets"]))
        closed = self.close(repo, run_dir)
        self.assertEqual(closed.returncode, 0, closed.stderr)

    def test_model_value_is_recorded_and_forwarded_to_launcher(self) -> None:
        temporary, repo = self.make_repo()
        self.addCleanup(temporary.cleanup)
        model = "claude-opus-4-1-20250805"
        run_dir, completed = self.prepare(
            repo,
            Path(temporary.name) / "state",
            "--model",
            model,
            "--max-turns",
            "17",
        )
        manifest = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))
        self.assertTrue(manifest["model_pinned"])
        self.assertEqual(manifest["claude_model_requested"], model)
        self.assertEqual(manifest["max_turns"], 17)
        self.assertIn(f"MODEL={model}", completed.stdout)
        launcher_path = run_dir / "run-claude-readonly.sh"
        launcher = launcher_path.read_text(encoding="utf-8")
        self.assertIn(f"--model {model}", launcher)
        self.assertIn("--max-turns 17", launcher)
        syntax = run(["bash", "-n", str(launcher_path)], cwd=repo)
        self.assertEqual(syntax.returncode, 0, syntax.stderr)
        closed = self.close(repo, run_dir)
        self.assertEqual(closed.returncode, 0, closed.stderr)

    def test_close_refuses_dirty_lab_then_archives_tracked_and_untracked_changes(self) -> None:
        temporary, repo = self.make_repo()
        self.addCleanup(temporary.cleanup)
        run_dir, _ = self.prepare(repo, Path(temporary.name) / "state")
        manifest = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))
        worktree = Path(manifest["worktree"])
        (worktree / "app.py").write_text("def changed():\n    return True\n", encoding="utf-8")
        (worktree / "probe.txt").write_text("probe result\n", encoding="utf-8")

        refused = self.close(repo, run_dir)
        self.assertEqual(refused.returncode, 2)
        self.assertIn("lab worktree has changes", refused.stderr)
        self.assertTrue(worktree.exists())

        discarded = self.close(repo, run_dir, "--discard-lab-changes")
        self.assertEqual(discarded.returncode, 0, discarded.stderr)
        artifacts = run_dir / "artifacts"
        self.assertIn("changed", (artifacts / "discarded-tracked.patch").read_text(encoding="utf-8"))
        archive_path = artifacts / "discarded-untracked.tar.gz"
        self.assertTrue(archive_path.exists())
        with tarfile.open(archive_path, "r:gz") as archive:
            self.assertIn("probe.txt", archive.getnames())
            member = archive.extractfile("probe.txt")
            self.assertIsNotNone(member)
            assert member is not None
            self.assertEqual(member.read().decode("utf-8"), "probe result\n")
        self.assertFalse(worktree.exists())

    def test_rejects_state_root_inside_repository(self) -> None:
        temporary, repo = self.make_repo()
        self.addCleanup(temporary.cleanup)
        completed = run(
            [
                sys.executable,
                str(SCRIPT),
                "prepare",
                "--repo",
                str(repo),
                "--state-root",
                str(repo / ".state"),
                "--scope",
                "app.fetch error boundary",
                "--data-classification",
                "PRIVATE_CODE_NO_PHI",
            ],
            cwd=repo,
        )
        self.assertEqual(completed.returncode, 2)
        self.assertIn("state root must be outside", completed.stderr)

    def test_rejects_absolute_coverage_path(self) -> None:
        temporary, repo = self.make_repo()
        self.addCleanup(temporary.cleanup)
        completed = run(
            [
                sys.executable,
                str(SCRIPT),
                "prepare",
                "--repo",
                str(repo),
                "--state-root",
                str(Path(temporary.name) / "state"),
                "--scope",
                "app.fetch error boundary",
                "--data-classification",
                "PRIVATE_CODE_NO_PHI",
                "--coverage",
                str(Path(temporary.name) / "coverage.json"),
            ],
            cwd=repo,
        )
        self.assertEqual(completed.returncode, 2)
        self.assertIn("--coverage must be a path relative", completed.stderr)

    def test_prepare_failure_persists_failed_manifest_and_removes_worktree(self) -> None:
        temporary, repo = self.make_repo()
        self.addCleanup(temporary.cleanup)
        coverage = {
            "meta": {"format": 3, "version": "7.13.3", "branch_coverage": False},
            "files": {
                "app.py": {
                    "executed_lines": [1, 3],
                    "missing_lines": [4],
                    "excluded_lines": [],
                    "summary": {
                        "covered_lines": 2,
                        "num_statements": 3,
                        "missing_lines": 1,
                        "excluded_lines": 0,
                        "num_branches": 0,
                        "covered_branches": 0,
                        "missing_branches": 0,
                    },
                }
            },
        }
        (repo / "coverage.json").write_text(json.dumps(coverage), encoding="utf-8")
        git(repo, "add", "coverage.json")
        git(repo, "commit", "-m", "add line-only coverage")
        state_root = Path(temporary.name) / "state"

        completed = run(
            [
                sys.executable,
                str(SCRIPT),
                "prepare",
                "--repo",
                str(repo),
                "--state-root",
                str(state_root),
                "--scope",
                "app.fetch error boundary",
                "--data-classification",
                "PRIVATE_CODE_NO_PHI",
            ],
            cwd=repo,
        )
        self.assertEqual(completed.returncode, 2)
        self.assertIn("does not contain branch coverage", completed.stderr)
        manifests = [path for path in state_root.rglob("manifest.json") if path.parent.name != "case"]
        self.assertEqual(len(manifests), 1)
        manifest = json.loads(manifests[0].read_text(encoding="utf-8"))
        self.assertEqual(manifest["status"], "failed")
        self.assertIn("branch coverage", manifest["failure"])
        self.assertFalse(Path(manifest["worktree"]).exists())

    def test_launcher_marks_process_success_without_finalization_incomplete(self) -> None:
        temporary, repo = self.make_repo()
        self.addCleanup(temporary.cleanup)
        run_dir, _ = self.prepare(repo, Path(temporary.name) / "state")
        launcher = run_dir / "run-claude-readonly.sh"
        fake_bin = Path(temporary.name) / "fake-bin"
        fake_bin.mkdir()
        fake_claude = fake_bin / "claude"
        fake_claude.write_text(
            """#!/bin/sh
if [ "${1:-}" = "--version" ]; then
  printf '%s\n' '2.1.248 (Claude Code)'
  exit 0
fi
printf '%s\n' '{"result":"process succeeded but case was not finalized"}'
""",
            encoding="utf-8",
        )
        fake_claude.chmod(0o700)
        environment = os.environ.copy()
        environment["PATH"] = f"{fake_bin}:{environment['PATH']}"
        launched = run([str(launcher)], cwd=repo, env=environment)
        self.assertEqual(launched.returncode, 6, f"stdout={launched.stdout}\nstderr={launched.stderr}")
        self.assertIn("RUN_STATUS=INCOMPLETE", launched.stdout)
        manifest = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["status"], "incomplete")
        self.assertEqual(manifest["artifact_status"], "valid")
        self.assertEqual(manifest["investigation_status"], "not-finalized")
        self.assertFalse((run_dir / "outputs" / "report.txt").exists())
        closed = self.close(repo, run_dir)
        self.assertEqual(closed.returncode, 0, closed.stderr)

    def test_prepare_refuses_phi_present(self) -> None:
        temporary, repo = self.make_repo()
        self.addCleanup(temporary.cleanup)
        completed = run(
            [
                sys.executable,
                str(SCRIPT),
                "prepare",
                "--repo",
                str(repo),
                "--state-root",
                str(Path(temporary.name) / "state"),
                "--scope",
                "app.fetch error boundary",
                "--data-classification",
                "PHI_PRESENT_PROHIBITED",
            ],
            cwd=repo,
        )
        self.assertEqual(completed.returncode, 2)
        self.assertIn("refusing PHI_PRESENT_PROHIBITED", completed.stderr)

    def test_tampered_manifest_path_is_rejected(self) -> None:
        temporary, repo = self.make_repo()
        self.addCleanup(temporary.cleanup)
        run_dir, _ = self.prepare(repo, Path(temporary.name) / "state")
        manifest_path = run_dir / "manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        original_worktree = manifest["worktree"]
        manifest["worktree"] = str(Path(temporary.name) / "escape")
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

        status = run([sys.executable, str(SCRIPT), "status", str(run_dir)], cwd=repo)
        self.assertEqual(status.returncode, 2)
        self.assertIn("manifest worktree escapes run directory", status.stderr)

        manifest["worktree"] = original_worktree
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        closed = self.close(repo, run_dir)
        self.assertEqual(closed.returncode, 0, closed.stderr)


if __name__ == "__main__":
    unittest.main()
