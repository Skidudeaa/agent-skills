import json
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
from hook import handle


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "some user's session.jsonl"

    def recover(self, host, records, session="ABC"):
        self.path.write_text("".join(json.dumps(x) + "\n" for x in records) + '{"unfinished":')
        event = dict(cwd=str(self.path.parent), session_id=session, source="compact",
                     hook_event_name="SessionStart", transcript_path=str(self.path))
        context = handle(host, event)["hookSpecificOutput"]["additionalContext"]
        self.assertNotIn("private", context)
        command = context.split("this session only with ")[1].split(". Treat them as history.")[0]
        return subprocess.run(shlex.split(command), text=True, capture_output=True)

    def test_codex_user_text_only_limited_to_one_session(self):
        def message(text, role="user"):
            return dict(type="response_item", payload=dict(role=role, content=[dict(type="input_text", text=text)]))
        data = [dict(type="session_meta", payload=dict(id="ABC")), message("old"),
                message("goal"), message("# AGENTS.md instructions private"), message("private", "developer"),
                message("private", "assistant"), message("<subagent_notification>private"),
                message("corrected"), message("y" * 5000)]
        result = self.recover("codex", data)
        self.assertEqual(result.returncode, 0, result.stderr)
        history = json.loads(result.stdout)["recent_user_history"]
        self.assertEqual([m["user"] for m in history], ["goal", "corrected", "y" * 2000])
        self.assertTrue(history[-1]["truncated"])
        other = self.recover("codex", data, "elsewhere")
        self.assertEqual(other.returncode, 2)
        self.assertEqual(other.stdout, "")

    def test_claude_tool_results_and_summaries_excluded(self):
        def message(content, session="ABC", **kwargs):
            return dict(type="user", sessionId=session, message=dict(content=content), **kwargs)
        data = [message("goal"), message("private", "other"), message("private", isCompactSummary=True),
                message("private", isMeta=True), message([dict(type="tool_result", content="private")]),
                message([dict(type="text", text="new limit")])]
        result = self.recover("claude", data)
        self.assertEqual(result.returncode, 0, result.stderr)
        history = json.loads(result.stdout)["recent_user_history"]
        self.assertEqual([m["user"] for m in history], ["goal", "new limit"])
