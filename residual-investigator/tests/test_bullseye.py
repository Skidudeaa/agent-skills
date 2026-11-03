from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "bullseye.py"


def run(command: list[str], *, cwd: Path, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        command,
        cwd=cwd,
        env=env,
        text=True,
        capture_output=True,
        check=False,
    )


def git(repo: Path, *args: str, env: dict[str, str] | None = None) -> None:
    completed = run(["git", *args], cwd=repo, env=env)
    if completed.returncode != 0:
        raise AssertionError(f"git {' '.join(args)} failed:\n{completed.stdout}\n{completed.stderr}")


def commit(repo: Path, message: str, date: str) -> None:
    env = os.environ.copy()
    env["GIT_AUTHOR_DATE"] = date
    env["GIT_COMMITTER_DATE"] = date
    git(repo, "add", ".", env=env)
    git(repo, "commit", "-m", message, env=env)


def coverage_region(
    *,
    executed: list[int],
    missing: list[int],
    executed_branches: list[list[int]] | None = None,
    missing_branches: list[list[int]] | None = None,
) -> dict[str, object]:
    executed_branches = executed_branches or []
    missing_branches = missing_branches or []
    return {
        "executed_lines": executed,
        "missing_lines": missing,
        "excluded_lines": [],
        "executed_branches": executed_branches,
        "missing_branches": missing_branches,
        "summary": {
            "covered_lines": len(executed),
            "num_statements": len(executed) + len(missing),
            "missing_lines": len(missing),
            "excluded_lines": 0,
            "num_branches": len(executed_branches) + len(missing_branches),
            "covered_branches": len(executed_branches),
            "missing_branches": len(missing_branches),
        },
    }


class BullseyeTests(unittest.TestCase):
    def make_repo(self) -> tuple[tempfile.TemporaryDirectory[str], Path]:
        temporary = tempfile.TemporaryDirectory()
        repo = Path(temporary.name) / "repo"
        repo.mkdir()
        git(repo, "init", "-q")
        git(repo, "config", "user.email", "test@example.com")
        git(repo, "config", "user.name", "Test User")
        return temporary, repo

    def test_ranks_measured_error_surface_and_separates_unmeasured(self) -> None:
        temporary, repo = self.make_repo()
        self.addCleanup(temporary.cleanup)

        (repo / "service.py").write_text(
            """import httpx\n\ndef fetch(client, url):\n    try:\n        response = client.get(url)\n        if response.status_code >= 500:\n            return None\n        return response.json()\n    except httpx.TimeoutException:\n        return None\n\nasync def persist(session, item):\n    await session.execute(item)\n    await session.commit()\n""",
            encoding="utf-8",
        )
        (repo / "clean.py").write_text(
            """def add(left, right):\n    return left + right\n""",
            encoding="utf-8",
        )
        (repo / "unmeasured.py").write_text(
            """import subprocess\n\ndef run_command(command):\n    return subprocess.run(command, check=True)\n""",
            encoding="utf-8",
        )
        commit(repo, "initial", "2020-01-01T00:00:00+0000")

        with (repo / "service.py").open("a", encoding="utf-8") as handle:
            handle.write("\n")
        commit(repo, "touch service one", "2021-01-01T00:00:00+0000")
        with (repo / "service.py").open("a", encoding="utf-8") as handle:
            handle.write("# churn\n")
        commit(repo, "touch service two", "2022-01-01T00:00:00+0000")

        coverage_path = Path(temporary.name) / "coverage.json"
        payload = {
            "meta": {"format": 3, "version": "7.13.3", "branch_coverage": True},
            "files": {
                "service.py": {
                    **coverage_region(
                        executed=[1, 3, 4, 5, 6, 8, 12],
                        missing=[7, 9, 10, 13, 14],
                        executed_branches=[[6, 8]],
                        missing_branches=[[6, 7]],
                    ),
                    "functions": {
                        "fetch": coverage_region(
                            executed=[4, 5, 6, 8],
                            missing=[7, 9, 10],
                            executed_branches=[[6, 8]],
                            missing_branches=[[6, 7]],
                        ),
                        "persist": coverage_region(executed=[], missing=[13, 14]),
                        "": coverage_region(executed=[1, 3, 12], missing=[]),
                    },
                },
                "clean.py": {
                    **coverage_region(executed=[1, 2], missing=[]),
                    "functions": {
                        "add": coverage_region(executed=[2], missing=[]),
                        "": coverage_region(executed=[1], missing=[]),
                    },
                },
            },
        }
        coverage_path.write_text(json.dumps(payload), encoding="utf-8")

        completed = run(
            [
                sys.executable,
                str(SCRIPT),
                "--repo",
                str(repo),
                "--coverage",
                str(coverage_path),
                "--format",
                "json",
            ],
            cwd=repo,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        report = json.loads(completed.stdout)
        self.assertEqual(report["targets"][0]["path"], "service.py")
        self.assertEqual(report["targets"][0]["qualname"], "persist")
        self.assertEqual(report["targets"][0]["boundary_categories"], {"database": 2})
        self.assertEqual(report["targets"][0]["uncovered_awaits"], 2)
        unmeasured = {(item["path"], item["qualname"]) for item in report["unmeasured_targets"]}
        self.assertIn(("unmeasured.py", "run_command"), unmeasured)
        self.assertFalse(any(item["path"] == "clean.py" for item in report["targets"]))

    def test_rejects_line_only_coverage_by_default(self) -> None:
        temporary, repo = self.make_repo()
        self.addCleanup(temporary.cleanup)
        (repo / "app.py").write_text("def f(x):\n    return x\n", encoding="utf-8")
        commit(repo, "initial", "2023-01-01T00:00:00+0000")
        coverage_path = Path(temporary.name) / "coverage.json"
        coverage_path.write_text(
            json.dumps(
                {
                    "meta": {"format": 3, "version": "7.13.3", "branch_coverage": False},
                    "files": {"app.py": coverage_region(executed=[1], missing=[2])},
                }
            ),
            encoding="utf-8",
        )

        completed = run(
            [sys.executable, str(SCRIPT), "--repo", str(repo), "--coverage", str(coverage_path)],
            cwd=repo,
        )
        self.assertEqual(completed.returncode, 2)
        self.assertIn("does not contain branch coverage", completed.stderr)

    def test_rejects_dirty_tracked_target(self) -> None:
        temporary, repo = self.make_repo()
        self.addCleanup(temporary.cleanup)
        (repo / "app.py").write_text("def f():\n    return 1\n", encoding="utf-8")
        commit(repo, "initial", "2023-01-01T00:00:00+0000")
        (repo / "app.py").write_text("def f():\n    return 2\n", encoding="utf-8")

        completed = run(
            [sys.executable, str(SCRIPT), "--repo", str(repo), "--allow-missing-coverage"],
            cwd=repo,
        )
        self.assertEqual(completed.returncode, 2)
        self.assertIn("tracked files are dirty", completed.stderr)

    def test_resolves_import_alias_and_old_coverage_schema(self) -> None:
        temporary, repo = self.make_repo()
        self.addCleanup(temporary.cleanup)
        (repo / "api.py").write_text(
            """import requests as rq\n\ndef call_api(url):\n    return rq.get(url)\n""",
            encoding="utf-8",
        )
        commit(repo, "initial", "2021-01-01T00:00:00+0000")
        coverage_path = Path(temporary.name) / "coverage.json"
        coverage_path.write_text(
            json.dumps(
                {
                    "meta": {"format": 2, "version": "6.5.0", "branch_coverage": True},
                    "files": {
                        "api.py": coverage_region(executed=[1, 3], missing=[4]),
                    },
                }
            ),
            encoding="utf-8",
        )

        completed = run(
            [
                sys.executable,
                str(SCRIPT),
                "--repo",
                str(repo),
                "--coverage",
                str(coverage_path),
                "--format",
                "json",
            ],
            cwd=repo,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        report = json.loads(completed.stdout)
        self.assertEqual(len(report["targets"]), 1)
        self.assertEqual(report["targets"][0]["qualname"], "call_api")
        self.assertEqual(report["targets"][0]["boundary_categories"], {"network": 1})

    def test_missing_coverage_emits_unmeasured_without_fake_score(self) -> None:
        temporary, repo = self.make_repo()
        self.addCleanup(temporary.cleanup)
        (repo / "worker.py").write_text(
            """import subprocess\n\ndef launch(command):\n    return subprocess.run(command, check=True)\n""",
            encoding="utf-8",
        )
        commit(repo, "initial", "2022-01-01T00:00:00+0000")

        completed = run(
            [
                sys.executable,
                str(SCRIPT),
                "--repo",
                str(repo),
                "--allow-missing-coverage",
                "--format",
                "json",
            ],
            cwd=repo,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        report = json.loads(completed.stdout)
        self.assertEqual(report["targets"], [])
        self.assertTrue(report["unmeasured_targets"])
        self.assertIn("history_surface_hint", report["unmeasured_targets"][0])
        self.assertNotIn("score", report["unmeasured_targets"][0])

    def test_prose_comment_starting_with_type_colon_parses(self) -> None:
        temporary, repo = self.make_repo()
        self.addCleanup(temporary.cleanup)
        (repo / "stream.py").write_text(
            "def done(payload, drifted):\n"
            "    if drifted:\n"
            "        # type: an event type the client does not know is silently dead\n"
            "        payload['drift'] = True\n"
            "    return payload\n",
            encoding="utf-8",
        )
        commit(repo, "initial", "2022-01-01T00:00:00+0000")
        completed = run(
            [sys.executable, str(SCRIPT), "--repo", str(repo), "--allow-missing-coverage", "--format", "json"],
            cwd=repo,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)


if __name__ == "__main__":
    unittest.main()
