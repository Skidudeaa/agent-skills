import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
from hook import handle
from hook import resume_context
from hook import unbound_context


class HookTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        subprocess.run(["git", "init", "-q", "-b", "main", str(self.root)], check=True)
        self.subdir = self.root / "src"
        self.subdir.mkdir()

    def save(self, name, session, second, workspace=None):
        directory = self.root / ".compact-session" / name
        directory.mkdir(parents=True)
        meta = {
            "workspace": str(workspace or self.root), "session_id": session,
            "captured_at": f"2026-01-01T00:00:{second:02d}+00:00", "watch": [],
        }
        (directory / "meta.json").write_text(json.dumps(meta))
        state = directory / "state.md"
        state.write_text("Original record")
        return state

    def call(self, host, session, event, **details):
        args = {"cwd": str(self.subdir), **details}
        if host == "antigravity":
            args.update(conversationId=session, hookEventName=event)
        else:
            args.update(session_id=session, hook_event_name=event)
        return handle(host, args)

    def test_exact_host_session_and_worktree(self):
        self.save("old", "claude:ABC", 1)
        latest = self.save("current", "claude:ABC", 2)
        self.save("other-user", "claude:DEF", 3)
        codex = self.save("other-host", "codex:ABC", 4)
        self.save("copied", "claude:ABC", 5, self.root.parent)
        self.save("manual", None, 6)
        for host, expected in (("claude", latest), ("codex", codex)):
            output = self.call(host, "ABC", "SessionStart", source="compact")
            context = output["hookSpecificOutput"]["additionalContext"]
            self.assertIn(str(expected), context)
            self.assertIn("--check-resume", context)
        self.save("equal-time", "claude:ABC", 2)
        output = self.call("claude", "ABC", "SessionStart", source="resume")
        self.assertNotIn("state.md", output["hookSpecificOutput"]["additionalContext"])

    def test_separate_precompact_observation(self):
        state = self.save("bound", "codex:ABC", 1)
        other = self.save("other", "codex:DEF", 2)
        output = self.call("codex", "ABC", "PreCompact", trigger="auto")
        self.assertIsNone(output)
        facts = json.loads(state.with_name("precompact.json").read_text())
        self.assertEqual((facts["session_id"], facts["branch"]), ("codex:ABC", "main"))
        self.assertEqual(state.read_text(), "Original record")
        self.assertFalse(other.with_name("precompact.json").exists())

    def test_real_capture_drift_and_corruption(self):
        target = self.root / "parser.py"
        target.write_text("def parse():\n    return 1\n")
        subprocess.run(["git", "add", "--", "parser.py"], cwd=self.root, check=True)
        cut = subprocess.run(
            [sys.executable, "-B", SCRIPTS / "save.py", "parser", "--watch", "parser.py",
             "--session-id", "claude:ABC"],
            cwd=self.root, input="## Now\nParser staged.\n## Next\nCheck parse.\n## Finish\nParser tested.\n",
            capture_output=True, text=True, check=True,
        )
        state = Path(cut.stdout.strip())
        original = {name: state.with_name(name).read_bytes()
                    for name in ("state.md", "meta.json", "changes.json")}

        def check(code, outcome):
            result = subprocess.run(
                [sys.executable, "-B", SCRIPTS / "validate_state.py", "--check-resume", state],
                cwd=self.subdir, capture_output=True,
            )
            self.assertEqual(result.returncode, code)
            response = self.call("claude", "ABC", "SessionStart", source="resume")
            message = response["hookSpecificOutput"]["additionalContext"]
            self.assertIn(f"evidence check: {outcome}", message)
            self.assertIn(str(state), message)
            self.assertIn("--check-resume", message)

        check(0, "match")
        target.write_text("def parse():\n    return 2\n")
        check(1, "drift")
        self.call("claude", "ABC", "PreCompact", trigger="manual")
        witness = json.loads(state.with_name("precompact.json").read_text())
        changed = witness["paths"]["parser.py"]["unstaged"]["hunks"]
        self.assertEqual(changed[0]["new_symbols"], ["parse"])
        for name, content in original.items():
            self.assertEqual(state.with_name(name).read_bytes(), content)
        state.write_text("Damaged checkpoint")
        check(2, "error")

    def test_native_summary_guidance_uses_only_claude_stdout(self):
        for host in ("claude", "codex"):
            for trigger in ("manual", "auto"):
                event = dict(cwd=str(self.root), session_id="ABC", hook_event_name="PreCompact", trigger=trigger)
                output = subprocess.check_output([sys.executable, SCRIPTS / "hook.py", host],
                                                 input=json.dumps(event), text=True)
                if host == "claude":
                    self.assertIn("pending operations", output)
                else:
                    self.assertEqual(output, "")
        self.assertFalse((self.root / ".compact-session").exists())

    def test_unbound_staged_and_unstaged_columns_are_distinct(self):
        for name in ("a", "b"):
            (self.root / name).write_text("old")
        subprocess.run(["git", "add", "a", "b"], cwd=self.root, check=True)
        subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                        "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null",
                        "commit", "-qm", "base"], cwd=self.root, check=True)
        for name in ("a", "b"):
            (self.root / name).write_text("new")
        subprocess.run(["git", "add", "a"], cwd=self.root, check=True)
        summary = unbound_context(self.root)
        self.assertIn("M. a", summary)
        self.assertIn(".M b", summary)

    def test_slow_check_leaves_retry_command(self):
        state = self.root / "state.md"
        with patch("hook.subprocess.run", side_effect=subprocess.TimeoutExpired(["validate"], 2)):
            message = resume_context(state, self.root)
        self.assertIn("timed out", message)
        self.assertIn("--check-resume", message)

    def test_antigravity_only_session_start(self):
        output = self.call("antigravity", "ABC", "SessionStart")
        message = output["injectSteps"][0]["systemMessage"]["systemMessage"]
        self.assertIn("--session-id antigravity:ABC", message)
        self.assertNotIn("state.md", message)
        self.assertIsNone(self.call("antigravity", "ABC", "PreInvocation"))
        self.assertIsNone(self.call("antigravity", "ABC", "PreCompact", trigger="auto"))

    def test_uncovered_compaction_reports_working_set_only_after_compact(self):
        (self.subdir / "edited.py").write_text("x = 1\n")
        output = self.call("claude", "NONE", "SessionStart", source="compact")
        message = output["hookSpecificOutput"]["additionalContext"]
        self.assertIn("No compact-session checkpoint covers this compaction", message)
        self.assertIn("main @ (no commit) with 1 changed path(s): ?? src/", message)
        for source in ("startup", "resume"):
            other = self.call("claude", "NONE", "SessionStart", source=source)
            self.assertNotIn("No compact-session", other["hookSpecificOutput"]["additionalContext"])
        cleared = self.call("claude", "NEW", "SessionStart", source="clear")
        self.assertIn("--session-id claude:NEW", cleared["hookSpecificOutput"]["additionalContext"])
        slow = lambda cwd, *args, timeout=1: None if args[0] == "status" else "true"
        with patch("hook.git", side_effect=slow):
            self.assertIn("git status failed or", unbound_context(self.root))
        bound = self.save("bound", "claude:NONE", 1)
        covered = self.call("claude", "NONE", "SessionStart", source="compact")
        context = covered["hookSpecificOutput"]["additionalContext"]
        self.assertIn(str(bound), context)
        self.assertNotIn("No compact-session", context)


if __name__ == "__main__":
    unittest.main()
