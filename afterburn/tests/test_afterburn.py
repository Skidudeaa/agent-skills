from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "afterburn.py"


def run(*args: str, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, str(SCRIPT), *args], cwd=cwd, capture_output=True, text=True)


class Repo:
    def __init__(self, root: Path) -> None:
        self.root = root
        root.mkdir()
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.email", "t@example.com")
        self.git("config", "user.name", "T")

    def git(self, *args: str) -> str:
        return subprocess.run(["git", "-C", str(self.root), *args], check=True, capture_output=True, text=True).stdout

    def write(self, rel: str, body: str) -> None:
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(textwrap.dedent(body))

    def commit(self, msg: str) -> str:
        self.git("add", "-A")
        self.git("commit", "-q", "-m", msg)
        return self.git("rev-parse", "HEAD").strip()


def rec(kind: str, content: object, ts: str = "2020-01-01T00:00:00Z", side: bool = False) -> str:
    return json.dumps({"type": kind, "timestamp": ts, "isSidechain": side, "message": {"content": content}})


class Base(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self) -> None:
        self.tmp.cleanup()


class BriefTests(Base):
    def transcript(self, lines: list[str]) -> Path:
        p = self.dir / "t.jsonl"
        p.write_text("\n".join(lines) + "\n")
        return p

    def test_evidence_extraction(self) -> None:
        repo = Repo(self.dir / "repo")
        repo.write("calc.py", "def total_cost(x):\n    return x\n")
        repo.write("use.py", "from calc import total_cost\nprint(total_cost(1))\n")
        repo.commit("init")
        repo.write("calc.py", "def total_cost(x):\n    return x * 2\n")
        repo.write("foreign.txt", "not mine\n")
        calc = str(repo.root / "calc.py")
        t = self.transcript([
            rec("user", "fix total_cost", ts="2999-01-01T00:00:00Z"),
            rec("assistant", [{"type": "tool_use", "id": "a", "name": "Bash", "input": {"command": "python3 -m pytest -q"}}]),
            rec("user", [{"type": "tool_result", "tool_use_id": "a", "content": "1 passed"}]),
            rec("assistant", [{"type": "tool_use", "id": "b", "name": "Edit", "input": {"file_path": calc}}]),
            rec("user", [{"type": "tool_result", "tool_use_id": "b", "content": "ok"}]),
            rec("assistant", [{"type": "tool_use", "id": "c", "name": "Bash", "input": {"command": "ls nope"}}]),
            rec("user", [{"type": "tool_result", "tool_use_id": "c", "is_error": True, "content": "Exit code 1\nNo such file"}]),
            rec("assistant", [{"type": "tool_use", "id": "d", "name": "Bash", "input": {"command": "ls nope"}}]),
            rec("user", [{"type": "tool_result", "tool_use_id": "d", "is_error": True, "content": "Exit code 1"}]),
            rec("assistant", [{"type": "text", "text": "Fixed it. All tests pass. I left src/ledger.py:40 alone since it is fine."}]),
            rec("assistant", [{"type": "text", "text": "SIDECHAIN prose"}], side=True),
            rec("user", "/afterburn"),
        ])
        out = run("brief", "--json", "--transcript", str(t), "--repo", str(repo.root), "--base", "HEAD")
        self.assertEqual(out.returncode, 0, out.stderr)
        d = json.loads(out.stdout)
        self.assertIn("All tests pass.", d["done_claim_docket"])
        self.assertTrue(all("SIDECHAIN" not in x for x in d["done_claim_docket"]))
        self.assertEqual(len(d["tool_errors"]), 2)
        self.assertEqual(d["repeated_commands"][0]["count"], 2)
        self.assertEqual(d["edits_after_last_test"], [calc])
        self.assertIn("src/ledger.py:40", d["cited_never_opened"])
        self.assertEqual(d["foreign_dirty"], ["foreign.txt"])
        self.assertIn("total_cost", d["callers_outside_change_set"])
        self.assertTrue(any(h.startswith("use.py:") for h in d["callers_outside_change_set"]["total_cost"]))

    def test_neighbours_are_untouched_defs_beside_each_hunk(self) -> None:
        repo = Repo(self.dir / "repo")
        body = 'def alpha():\n    return 1\n\n\ndef build_items(n):\n    """Top-n by score."""\n    return n\n\n\ndef gamma():\n    return 3\n'
        repo.write("mod.py", body)
        repo.write("tests/test_mod.py", "def test_a():\n    pass\n\n\ndef test_b():\n    pass\n")
        repo.commit("init")
        t = self.transcript([rec("user", "go")])

        def nb() -> list[str]:
            out = run("brief", "--json", "--transcript", str(t), "--repo", str(repo.root), "--base", "HEAD")
            self.assertEqual(out.returncode, 0, out.stderr)
            return json.loads(out.stdout)["neighbours"]

        # New function inserted directly above build_items: the untouched function below it is listed.
        repo.write("mod.py", body.replace("def build_items", "def mix(xs):\n    return {}\n\n\ndef build_items"))
        repo.write("tests/test_mod.py", "def test_a():\n    pass\n\n\ndef test_b():\n    assert 1\n")
        got = nb()
        self.assertIn('mod.py:9  def build_items(n): — """Top-n by score."""', got)
        self.assertTrue(any(g.startswith("mod.py:1  def alpha") for g in got))
        self.assertFalse(any("mix" in g or "tests/" in g for g in got), got)
        # Body edit inside build_items: its siblings are listed, the edited function is not.
        repo.write("mod.py", body.replace("return n", "return n + 1"))
        got = nb()
        self.assertEqual([g.split("  ")[0] for g in got], ["mod.py:1", "mod.py:10"])
        # Two edited functions are never listed as each other's neighbours.
        repo.write("mod.py", body.replace("return n", "return n + 1").replace("return 1", "return 2"))
        self.assertEqual([g.split("  ")[0] for g in nb()], ["mod.py:10"])

    def test_piped_test_failure_and_denial(self) -> None:
        t = self.transcript([
            rec("user", "go"),
            rec("assistant", [{"type": "tool_use", "id": "a", "name": "Bash", "input": {"command": "python3 -m unittest -v 2>&1 | tail"}}]),
            rec("user", [{"type": "tool_result", "tool_use_id": "a", "content": "Ran 9 tests\n\nFAILED (failures=6)"}]),
            rec("assistant", [{"type": "tool_use", "id": "b", "name": "Bash", "input": {"command": "pytest -q"}}]),
            rec("user", [{"type": "tool_result", "tool_use_id": "b", "is_error": True, "content": "Permission to use Bash has been denied."}]),
            rec("assistant", [{"type": "tool_use", "id": "c", "name": "Bash", "input": {"command": "pytest -q"}}]),
            rec("user", [{"type": "tool_result", "tool_use_id": "c", "content": "9 passed in 0.1s"}]),
        ])
        d = json.loads(run("brief", "--json", "--transcript", str(t), "--repo", str(self.dir)).stdout)
        self.assertEqual([r["outcome"].split(" ")[0] for r in d["test_runs"]], ["FAILED", "DENIED", "passed"])

    def test_in_flight_test_does_not_hide_earlier_edits(self) -> None:
        # The edit came after the last finished test; a test started in brief's own call must not mask it.
        t = self.transcript([
            rec("user", "go"),
            rec("assistant", [{"type": "tool_use", "id": "a", "name": "Bash", "input": {"command": "pytest -q"}}]),
            rec("user", [{"type": "tool_result", "tool_use_id": "a", "content": "9 passed"}]),
            rec("assistant", [{"type": "tool_use", "id": "b", "name": "Edit", "input": {"file_path": "/x/calc.py"}}]),
            rec("user", [{"type": "tool_result", "tool_use_id": "b", "content": "ok"}]),
            rec("assistant", [{"type": "tool_use", "id": "c", "name": "Bash",
                               "input": {"command": "pytest -q && python3 afterburn.py brief"}}]),
        ])
        d = json.loads(run("brief", "--json", "--transcript", str(t), "--repo", str(self.dir)).stdout)
        self.assertEqual(d["edits_after_last_test"], ["/x/calc.py"])
        self.assertEqual(d["test_runs"][-1]["outcome"], "IN-FLIGHT")

    def test_in_flight_only_test_counts_as_no_test(self) -> None:
        # `pytest ...; afterburn.py brief` in one Bash call: the test has no result yet and verifies nothing.
        t = self.transcript([
            rec("user", "go"),
            rec("assistant", [{"type": "tool_use", "id": "a", "name": "Edit", "input": {"file_path": "/x/calc.py"}}]),
            rec("user", [{"type": "tool_result", "tool_use_id": "a", "content": "ok"}]),
            rec("assistant", [{"type": "tool_use", "id": "b", "name": "Bash",
                               "input": {"command": "pytest -q; python3 afterburn.py brief"}}]),
        ])
        d = json.loads(run("brief", "--json", "--transcript", str(t), "--repo", str(self.dir)).stdout)
        self.assertEqual(d["edits_after_last_test"], ["/x/calc.py"])
        self.assertTrue(d["no_test_ran"])
        self.assertTrue(d["test_runs"][0]["outcome"].startswith("IN-FLIGHT"))

    def test_shell_write_detection(self) -> None:
        sys.path.insert(0, str(SCRIPT.parent))
        from afterburn import is_shell_write
        writes = ["rm -f x", "cd a && cp x y", "sudo mv a b", "sed -i 's/a/b/' f", "sed -E -i s/a/b/ f",
                  "echo hi > out.txt", "echo hi > \"out file.txt\"", "cat a >> log", "ls | tee out",
                  "find . -name '*.pyc' -exec rm {} +", "git ls-files | xargs rm",
                  "git -C r status; git commit -m x", "x=$(cp a b)", "PATH=/v/bin:$PATH git commit -F m",
                  "python3 - <<'EOF'\np='a.py'; s=open(p).read()\nopen(p, 'w').write(s)\nEOF",
                  "python3 - <<'PY'\nfrom pathlib import Path\nPath('a').write_text('x')\nPY",
                  "git rm -q old.py", "for f in a b; do cp $f /d; done", "cat > $TMPDIR/msg.txt <<'EOF'\nx\nEOF",
                  "python3 -c \"open('a', 'w').write('x')\"", "node -e 'require(\"fs\").writeFileSync(\"a\", \"\")'"]
        reads = ["grep -n rm script.sh", "git log --oneline | grep cp", "rg 'mv|cp' src", "ls 2>&1 | head",
                 "pytest -q > /dev/null", "cat README.md", "git diff --stat", "echo $TMPDIR",
                 "grep -E 'a; rm b' f", "echo \"x > y\"",
                 "python3 - <<'EOF'\nprint(open('a.py').read())\nEOF", "sqlite3 db \"select 1 where n > 0\""]
        self.assertEqual([w for w in writes if not is_shell_write(w)], [])
        self.assertEqual([r for r in reads if is_shell_write(r)], [])

    def test_docket_strips_bold_markers(self) -> None:
        t = self.transcript([
            rec("user", "go"),
            rec("assistant", [{"type": "text", "text": "**Safe revert check.** It is verified. **Tests pass**."}]),
            rec("user", "/afterburn"),
        ])
        d = json.loads(run("brief", "--json", "--transcript", str(t), "--repo", str(self.dir)).stdout)
        self.assertEqual(d["done_claim_docket"], ["It is verified.", "Tests pass."])

    def test_skill_anchor_uses_same_turn_prose(self) -> None:
        t = self.transcript([
            rec("user", "do the thing"),
            rec("assistant", [{"type": "text", "text": "Earlier turn: deployed everything."}]),
            rec("user", "now finish"),
            rec("assistant", [{"type": "text", "text": "Done. The migration is verified."}]),
            rec("assistant", [{"type": "tool_use", "id": "s", "name": "Skill", "input": {"skill": "afterburn"}}]),
        ])
        d = json.loads(run("brief", "--json", "--transcript", str(t), "--repo", str(self.dir)).stdout)
        self.assertEqual(d["done_claim_docket"], ["Done.", "The migration is verified."])

    def test_default_transcript_is_the_session_running_brief(self) -> None:
        # Two sessions share a cwd; the newer one is busy elsewhere. Newest-mtime picked it.
        home, work = self.dir / "home", self.dir / "work"
        work.mkdir()
        proj = home / ".claude" / "projects" / re.sub(r"[^A-Za-z0-9]", "-", str(work.resolve()))
        proj.mkdir(parents=True)

        def session(name: str, cmd: str, mtime: int) -> Path:
            p = proj / name
            p.write_text("\n".join([
                rec("user", f"prompt in {name}"),
                rec("assistant", [{"type": "tool_use", "id": "x", "name": "Bash", "input": {"command": cmd}}]),
            ]) + "\n")
            os.utime(p, (mtime, mtime))
            return p

        mine = session("mine.jsonl", 'AB="python3 x/afterburn.py"; $AB brief --json', 1000)
        session("other.jsonl", "pytest -q", 2000)
        env = {**os.environ, "HOME": str(home)}
        out = subprocess.run([sys.executable, str(SCRIPT), "brief", "--json", "--repo", str(work)],
                             capture_output=True, text=True, env=env)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(json.loads(out.stdout)["transcript"], str(mine))
        self.assertNotIn("warning", out.stderr)

        mine.write_text(rec("user", "no brief call here") + "\n")
        os.utime(mine, (1000, 1000))
        out = subprocess.run([sys.executable, str(SCRIPT), "brief", "--json", "--repo", str(work)],
                             capture_output=True, text=True, env=env, timeout=30)
        self.assertTrue(json.loads(out.stdout)["transcript"].endswith("other.jsonl"))
        self.assertIn("warning: no transcript", out.stderr)

    def test_default_transcript_found_from_launch_dir_ancestor(self) -> None:
        # Launched in `work`, brief run against `work/repo`: the project dir is keyed by `work`.
        home, work = self.dir / "home", self.dir / "work"
        (work / "repo").mkdir(parents=True)
        proj = home / ".claude" / "projects" / re.sub(r"[^A-Za-z0-9]", "-", str(work.resolve()))
        proj.mkdir(parents=True)
        mine = proj / "s.jsonl"
        mine.write_text(rec("assistant", [{"type": "tool_use", "id": "x", "name": "Bash",
                                           "input": {"command": "python3 afterburn.py brief"}}]) + "\n")
        os.utime(mine, (1000, 1000))  # old, so only the ancestor search can find it

        def brief_transcript(repo: Path) -> str:
            out = subprocess.run([sys.executable, str(SCRIPT), "brief", "--json", "--repo", str(repo)],
                                 capture_output=True, text=True, env={**os.environ, "HOME": str(home)}, timeout=30)
            self.assertEqual(out.returncode, 0, out.stderr)
            return json.loads(out.stdout)["transcript"]

        self.assertEqual(brief_transcript(work / "repo"), str(mine))
        # Launched in an unrelated dir: only the recent-write scan can find it.
        elsewhere = self.dir / "elsewhere"
        elsewhere.mkdir()
        moved = home / ".claude" / "projects" / "-unrelated" / "s.jsonl"
        moved.parent.mkdir()
        mine.rename(moved)
        os.utime(moved)
        self.assertEqual(brief_transcript(elsewhere), str(moved))


class RevertCheckTests(Base):
    def make(self, covered: bool) -> Repo:
        repo = Repo(self.dir / "repo")
        repo.write("m.py", "def f():\n    return 1\n")
        assertion = "assert f() == 2" if covered else "assert callable(f)"
        repo.write("test_m.py", f"from m import f\ndef test_f():\n    {assertion}\n")
        repo.commit("init")
        repo.write("m.py", "def f():\n    return 2\n")  # same size as base: exercises stale-.pyc guard
        return repo

    def check(self, repo: Repo) -> subprocess.CompletedProcess[str]:
        return run("revert-check", "--repo", str(repo.root), "--base", "HEAD", "--test",
                   f"{sys.executable} -c 'import test_m; test_m.test_f()'")

    def test_covers(self) -> None:
        repo = self.make(covered=True)
        out = self.check(repo)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertIn("VERDICT: COVERS", out.stdout)
        self.assertEqual(len(repo.git("worktree", "list").splitlines()), 1)
        self.assertEqual((repo.root / "m.py").read_text(), "def f():\n    return 2\n")

    def test_does_not_cover(self) -> None:
        repo = self.make(covered=False)
        out = self.check(repo)
        self.assertEqual(out.returncode, 3, out.stdout + out.stderr)
        self.assertIn("DOES_NOT_COVER", out.stdout)
        self.assertEqual(len(repo.git("worktree", "list").splitlines()), 1)

    def test_keep_holds_a_new_test_in_both_arms(self) -> None:
        # A test written in the session is untracked. Reverted with everything else, it vanishes from
        # arm B and the old tests pass alone: a false DOES_NOT_COVER. --keep holds it in both arms.
        repo = self.make(covered=False)
        repo.write("test_new.py", "from m import f\ndef test_f():\n    assert f() == 2\n")
        cmd = (f"{sys.executable} -c \"import glob, importlib; "
               "[importlib.import_module(n[:-3]).test_f() for n in sorted(glob.glob('test_*.py'))]\"")
        blind = run("revert-check", "--repo", str(repo.root), "--base", "HEAD", "--test", cmd)
        self.assertEqual(blind.returncode, 3, blind.stdout + blind.stderr)
        self.assertIn("look like tests (test_new.py)", blind.stdout)
        kept = run("revert-check", "--repo", str(repo.root), "--base", "HEAD", "--test", cmd, "--keep", "test_new.py")
        self.assertEqual(kept.returncode, 0, kept.stdout + kept.stderr)
        self.assertIn("kept in both arms 1: test_new.py", kept.stdout)
        self.assertIn("VERDICT: COVERS", kept.stdout)
        self.assertEqual(len(repo.git("worktree", "list").splitlines()), 1)
        self.assertTrue((repo.root / "test_new.py").is_file())

    def test_keep_matches_any_spelling_of_the_path_and_refuses_a_miss(self) -> None:
        # git prints `test_new.py`. `./test_new.py`, an absolute path and a positional `./m.py` must
        # mean the same file, or the kept test is silently reverted and the verdict flips.
        repo = self.make(covered=False)
        repo.write("test_new.py", "from m import f\ndef test_f():\n    assert f() == 2\n")
        cmd = (f"{sys.executable} -c \"import glob, importlib; "
               "[importlib.import_module(n[:-3]).test_f() for n in sorted(glob.glob('test_*.py'))]\"")
        for spelling in ("./test_new.py", str(repo.root / "test_new.py")):
            out = run("revert-check", "--repo", str(repo.root), "--base", "HEAD", "--test", cmd, "--keep", spelling, "./m.py")
            self.assertEqual(out.returncode, 0, spelling + "\n" + out.stdout + out.stderr)
            self.assertIn("kept in both arms 1: test_new.py", out.stdout)
            self.assertIn("paths 1: m.py", out.stdout)
        miss = run("revert-check", "--repo", str(repo.root), "--base", "HEAD", "--test", cmd, "--keep", "test_nwe.py")
        self.assertEqual(miss.returncode, 2, miss.stdout + miss.stderr)
        self.assertIn("--keep test_nwe.py matches no changed path", miss.stderr)
        miss = run("revert-check", "--repo", str(repo.root), "--base", "HEAD", "--test", cmd, "test_m.py")
        self.assertEqual(miss.returncode, 2, miss.stdout + miss.stderr)
        self.assertIn("path test_m.py matches no changed path", miss.stderr)
        self.assertEqual(len(repo.git("worktree", "list").splitlines()), 1)

    def test_positional_directory_does_not_overwrite_a_kept_test(self) -> None:
        # Source and test both edited and committed since base. `--keep pkg/test_m.py pkg` used to
        # revert the directory whole, restoring the kept test to base: a false DOES_NOT_COVER.
        repo = Repo(self.dir / "repo")
        repo.write("pkg/m.py", "def f():\n    return 1\n")
        repo.write("pkg/test_m.py", "from m import f\ndef test_f():\n    assert callable(f)\n")
        base = repo.commit("init")
        repo.write("pkg/m.py", "def f():\n    return 2\n")
        repo.write("pkg/test_m.py", "from m import f\ndef test_f():\n    assert f() == 2\n")
        repo.commit("change and its test")
        cmd = f"cd pkg && {sys.executable} -c 'import test_m; test_m.test_f()'"
        out = run("revert-check", "--repo", str(repo.root), "--base", base, "--test", cmd, "--keep", "pkg/test_m.py", "pkg")
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertIn("paths 1: pkg/m.py", out.stdout)
        self.assertIn("kept in both arms 1: pkg/test_m.py", out.stdout)

    def test_reverted_test_file_is_flagged_on_covers_too(self) -> None:
        # The new test does not exercise the change, but the command names its file: arm B fails on
        # the missing file and reads COVERS. The note says so; --keep gives the true verdict.
        repo = self.make(covered=False)
        repo.write("test_new.py", "from m import f\ndef test_f():\n    assert callable(f)\n")
        cmd = f"{sys.executable} -c 'import test_new; test_new.test_f()'"
        blind = run("revert-check", "--repo", str(repo.root), "--base", "HEAD", "--test", cmd)
        self.assertEqual(blind.returncode, 0, blind.stdout + blind.stderr)
        self.assertIn("look like tests (test_new.py)", blind.stdout)
        kept = run("revert-check", "--repo", str(repo.root), "--base", "HEAD", "--test", cmd, "--keep", "test_new.py")
        self.assertEqual(kept.returncode, 3, kept.stdout + kept.stderr)
        self.assertNotIn("look like tests", kept.stdout)

    def test_link_guard(self) -> None:
        repo = self.make(covered=True)
        out = run("revert-check", "--repo", str(repo.root), "--base", "HEAD", "--test", "true", "--link", "m.py")
        self.assertEqual(out.returncode, 2)
        self.assertIn("linked dir", out.stderr)


GOOD = """\
# notes

### AFTERBURN 2026-11-03 — fix totals
**Scope:** abc..def | warm
**Task:** stop totals doubling when an order is retried
**Interpretations:**
- A: dedupe the retry inside calc — assumes calc owns retries [BUILT]
- B: make the queue idempotent — assumes retries originate upstream
- C: only correct historical totals — assumes the bug is already fixed live
**Done-claim audit:**
- "tests pass" → WEAKENED (suite never imports calc.py; revert check DOES_NOT_COVER)
- fixed rounding → HELD (revert-check COVERS, run twice; counter-case: both runs used one fixture — fixture spans negative and zero totals)
**Fixed now:** {sha}
- calc.py:1 — guard zero
**Open — HIGH premium:**
- [HIGH] calc.py:2 — doubles twice on retry — transcript seq 40 — move doubling into caller — retry path took 30 min to find
**Open — LOW premium:**
- calc.py:1 — stale docstring — rewrite
**Dumped context:**
- ledger rounding was a dead end: banker's rounding is upstream
**Searched:** calc.py, use.py, git grep total_cost, test suite
**Next most likely failure:** retry storm doubles totals when the queue replays
**Swing:** none — three unrelated one-offs, no class
- rejected: make the queue idempotent — one instance, tracked by the HIGH item
"""

SWING_NONE = """\
**Swing:** none — three unrelated one-offs, no class
- rejected: make the queue idempotent — one instance, tracked by the HIGH item
"""

SWING_LANDED = """\
**Swing:** LANDED — the queue owns idempotency and calc stops deduping
- class: retry handling split across two layers — the HIGH item and the LOW item
- number: retried orders that double, `python3 probe.py` — base 4 of 9 → swing 0 of 9
- branch: afterburn/swing-queue @ {tip} — 2 files changed, 40 insertions(+), 61 deletions(-) — suite green, revert-check COVERS on queue.py
- reviewer: replay after a crash mid-write — failed, the idempotency key is written first
- merge: `git merge --no-ff afterburn/swing-queue`
"""


class LintTests(Base):
    def setUp(self) -> None:
        super().setUp()
        self.repo = Repo(self.dir / "repo")
        self.repo.write("calc.py", "a\nb\n")
        self.sha = self.repo.commit("init")

    def lint(self, body: str, *flags: str) -> subprocess.CompletedProcess[str]:
        p = self.repo.root / "AFTERBURN.md"
        p.write_text(body)
        return run("lint", str(p), *flags)

    def test_good_record_scoreboard(self) -> None:
        out = self.lint(GOOD.format(sha=self.sha[:10]))
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(out.stdout.splitlines(), [
            "claims: 2 audited / 1 weakened / 0 false",
            "findings: 3 | fixed: 1 | open-high: 1 | open-low: 1",
            "swing: none — three unrelated one-offs, no class",
        ])
        self.assertIn("< 12 floor", out.stderr)

    def test_only_last_entry_is_linted(self) -> None:
        out = self.lint("### AFTERBURN old\n**Scope:** x\n\n" + GOOD.format(sha=self.sha))
        self.assertEqual(out.returncode, 0, out.stderr)

    def assertViolation(self, body: str, needle: str) -> None:
        out = self.lint(body)
        self.assertEqual(out.returncode, 1, out.stdout)
        self.assertIn(needle, out.stderr)

    def test_violations(self) -> None:
        good = GOOD.format(sha=self.sha)
        self.assertViolation(good.replace("rewrite", "consider rewriting"), "banned phrase 'consider'")
        self.assertViolation(good.replace("move doubling", "probably move doubling"), "hedge 'probably'")
        self.assertViolation(good.replace("calc.py:2", "calc.py:99"), "beyond EOF")
        self.assertViolation(good.replace("- calc.py:1 — stale", "- ghost.py:1 — stale"), "does not exist")
        self.assertViolation(good.replace("- calc.py:1 — stale docstring", "- stale docstring"), "without file:line")
        self.assertViolation(good.replace("**Searched:** calc.py, use.py, git grep total_cost, test suite", "**Searched:**"), "Searched:** is empty")
        self.assertViolation(good.replace(self.sha, "deadbeef"), "not a commit")
        self.assertViolation(good.replace(" (revert-check COVERS, run twice; counter-case: both runs used one fixture — fixture spans negative and zero totals)", ""), "without parenthesised")
        self.assertViolation(good.replace("; counter-case: both runs used one fixture — fixture spans negative and zero totals", ""), "HELD without")
        self.assertViolation(good.replace("**Task:** stop totals doubling when an order is retried", "**Task:**"), "Task:** is empty")
        self.assertViolation(good.replace("- C: only correct historical totals — assumes the bug is already fixed live\n", ""), "has 2 reading(s)")
        self.assertViolation(good.replace(" [BUILT]", ""), "exactly one interpretation")
        self.assertViolation(good.replace("— assumes retries originate upstream", "is plausible too"), "lacks '— assumes")
        self.assertViolation(good.replace("**Interpretations:**\n", ""), "missing section **Interpretations:**")

    def test_gap_requires_high_interpretation_item(self) -> None:
        good = GOOD.format(sha=self.sha)
        gap = good.replace("originate upstream", "originate upstream [GAP]")
        self.assertViolation(gap, "[GAP] interpretation has no HIGH item")
        fixed = gap.replace("doubles twice on retry", "interpretation B unbuilt: doubles twice on retry")
        self.assertEqual(self.lint(fixed).returncode, 0, self.lint(fixed).stderr)
        self.assertViolation(good.replace("**Dumped context:**\n", ""), "missing section **Dumped context:**")

    def test_swing_is_required_at_close_and_pending_before_it(self) -> None:
        good = GOOD.format(sha=self.sha)
        bare = good.replace(SWING_NONE, "")
        self.assertViolation(bare, "**Swing:** is missing or PENDING")
        self.assertViolation(bare + "**Swing:** PENDING — queue idempotency\n", "**Swing:** is missing or PENDING")
        pre = self.lint(bare, "--pre-swing")
        self.assertEqual(pre.returncode, 0, pre.stderr)
        self.assertEqual(pre.stdout.splitlines()[-1], "swing: PENDING — pre-swing lint, not a closing scoreboard")
        self.assertViolation(good.replace("**Swing:** none —", "**Swing:** maybe later —"), "needs 'LANDED|DEAD|BLOCKED|none")
        self.assertViolation(good.replace("- rejected: make the queue idempotent — one instance, tracked by the HIGH item\n", ""),
                             "needs '- rejected:")

    def test_swing_verdict_is_checked_against_git(self) -> None:
        self.repo.git("branch", "afterburn/swing-queue")
        tip = self.sha[:10]
        landed = GOOD.format(sha=self.sha).replace(SWING_NONE, SWING_LANDED.format(tip=tip))
        out = self.lint(landed)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(out.stdout.splitlines()[-1],
                         f"swing: LANDED afterburn/swing-queue @ {tip} — the queue owns idempotency and calc stops deduping")
        self.assertViolation(landed.replace(f"@ {tip}", "@ deadbeef00"), "tip is")
        self.assertViolation(landed.replace("swing-queue @", "swing-ghost @"), "does not exist")
        self.assertViolation(landed.replace("swing 0 of 9", "swing 4 of 9"), "did not move")
        self.assertViolation(landed.replace("swing 0 of 9", "swing 4 of 9 after the rewrite"), "did not move")
        self.assertViolation(landed.replace("base 4 of 9 → swing 0 of 9", "base red → swing green"), "measured value in each arm")
        self.assertViolation(landed.replace("`python3 probe.py` — base 4 of 9 → swing 0 of 9", "it got better"), "both arms")
        self.assertViolation(landed.replace("- reviewer: replay after a crash mid-write — failed, the idempotency key is written first\n", ""),
                             "lacks '- reviewer")
        dead = landed.replace("**Swing:** LANDED", "**Swing:** DEAD").replace("swing 0 of 9", "swing 4 of 9")
        self.assertViolation(dead, "lacks '- cause of death")
        dead = dead.replace("- merge: `git merge --no-ff afterburn/swing-queue`", "- cause of death: the doubling is upstream of the queue; rules out any fix below it")
        self.assertEqual(self.lint(dead).returncode, 0, self.lint(dead).stderr)
        blocked = GOOD.format(sha=self.sha).replace(SWING_NONE, "**Swing:** BLOCKED — the queue owns idempotency\n- class: retry handling split across two layers\n")
        self.assertViolation(blocked, "lacks '- blocked by")
        self.assertEqual(self.lint(blocked + "- blocked by: the number needs the live order table — next step: export 9 retried orders to a fixture\n").returncode, 0)

    def test_quoted_claims_and_unverified_are_exempt(self) -> None:
        good = GOOD.format(sha=self.sha).replace(
            "- calc.py:1 — guard zero", "- calc.py:1 — guard zero; `should` stays quoted; UNVERIFIED: likely hits prod")
        self.assertEqual(self.lint(good).returncode, 0)


if __name__ == "__main__":
    unittest.main()
