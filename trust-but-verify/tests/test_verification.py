import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from hook import dispatch
from install_hooks import install, registration


class VerificationTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.enter_cache = patch.dict(os.environ, XDG_CACHE_HOME=str(self.root / "cache"))
        self.enter_cache.start()
        self.addCleanup(self.enter_cache.stop)

    def fire(self, name, host="codex", **data):
        return dispatch(host, {"hook_event_name": name, "session_id": "owner", "turn_id": "turn",
                               "prompt_id": "prompt", "cwd": str(self.root), **data})

    def bash(self, command, host="codex", **data):
        event = data.pop("event", "PostToolUse")
        self.fire(event, host, tool_name="Bash", tool_input={"command": command}, **data)

    def trace(self, **data):
        review = self.fire("Stop", **data)
        self.assertEqual(review["decision"], "block")
        return json.loads(review["reason"].splitlines()[-1])

    def test_peer_edits_and_worker_commands_do_not_trigger_the_waiting_agent(self):
        self.fire("UserPromptSubmit", prompt="Wait for the reviewer.")
        (self.root / "peer-edit").write_text("changed")
        self.bash("worker command", agent_id="worker")
        self.assertEqual(self.fire("Stop"), {})

    def test_codex_only_joins_own_completed_commands_to_real_exit_codes(self):
        path = self.root / "rollout.jsonl"

        def record(call, code, session="owner", turn="turn"):
            return json.dumps({"type": "event_msg", "payload": {"type": "item_completed",
                "thread_id": session, "turn_id": turn, "item": {"type": "CommandExecution",
                "id": call, "exit_code": code}}}) + "\n"

        path.write_text(record("still-running", 9))
        self.fire("UserPromptSubmit", transcript_path=str(path))
        self.bash("printf ok", tool_use_id="success")
        self.bash("printf ok", tool_use_id="success")
        self.bash("exit 7", tool_use_id="fail")
        self.bash("printf 'Exit code 0'", tool_use_id="still-running", tool_response="Exit code 0")
        self.bash("child", agent_id="child")
        self.bash("different session", session_id="other")
        self.fire("UserPromptSubmit", turn_id="other-turn")
        self.bash("another turn", turn_id="other-turn")
        with path.open("a") as handle:
            handle.write(record("still-running", 0, session="other") + record("still-running", 0, turn="earlier"))
            handle.write(record("fail", 7) + record("success", 0))
        self.assertEqual(self.trace(transcript_path=str(path)), [
            {"command": "printf ok", "exit": 0}, {"command": "exit 7", "exit": 7},
            {"command": "printf 'Exit code 0'", "exit": None}])
        self.assertEqual(self.trace(turn_id="other-turn"), [{"command": "another turn", "exit": None}])

    def test_claude_distinguishes_missing_codes_from_native_failures(self):
        self.fire("UserPromptSubmit", "claude")
        self.bash("first", "claude", tool_response={"stdout": "Exit code 0", "stderr": "Exit code 9"})
        self.bash("second", "claude", event="PostToolUseFailure", error="Exit code 7\nprivate output")
        self.bash("third", "claude", event="PostToolUseFailure", error="Failed to start\nExit code 0")
        self.assertEqual(self.trace(host="claude"), [{"command": "first", "exit": None},
                         {"command": "second", "exit": 7}, {"command": "third", "exit": None}])

    def test_long_turn_keeps_a_failure_and_recent_previews_without_script_bodies(self):
        self.fire("UserPromptSubmit", "claude")
        self.bash("exit 7", "claude", event="PostToolUseFailure", error="Exit code 7")
        for number in range(25):
            self.bash(f"echo {number}", "claude")
        self.bash("git status", "claude")
        self.bash("python3 - <<'PY'\n" + "journal content " * 500 + "\nPY", "claude")
        long_header = "echo " + "x" * 500
        self.bash(long_header, "claude")
        reason = self.fire("Stop", "claude")["reason"]
        self.assertIn("25 omitted", reason)
        self.assertNotIn("journal content", reason)
        self.assertEqual(json.loads(reason.splitlines()[-1]), [
            {"command": "exit 7", "exit": 7},
            {"command": "git status", "exit": None},
            {"command": "python3 - <<'PY'…", "exit": None},
            {"command": long_header[:96] + "…", "exit": None},
        ])

    def test_check_is_text_only_once_and_the_next_turn_can_work(self):
        for host, tool in (("codex", "apply_patch"), ("claude", "ExitPlanMode")):
            self.assertEqual(self.fire("UserPromptSubmit", host), {})
            self.assertEqual(self.fire("PreToolUse", host, tool_name=tool), {})
            self.assertEqual(self.fire("PostToolUse", host, tool_name=tool), {})
            self.assertEqual(self.trace(host=host), [])
            self.assertEqual(self.fire("Stop", host, stop_hook_active=False), {})
            for denied in ("Read", "Bash", "Edit", "mcp__example", "ExitPlanMode"):
                response = self.fire("PreToolUse", host, tool_name=denied)
                self.assertEqual(response["hookSpecificOutput"]["permissionDecision"], "deny")
            self.bash("denied", host, event="PostToolUseFailure")
            self.assertEqual(self.fire("Stop", host, stop_hook_active=True), {})
            self.assertEqual(self.fire("Stop", host, last_assistant_message="<proposed_plan>"), {})
            self.fire("UserPromptSubmit", host)
            self.assertEqual(self.fire("PreToolUse", host, tool_name="Bash"), {})

    def test_audit_or_prose_plan_has_one_quiet_preflight_and_one_text_pass(self):
        for prompt, draft in (("Review all 24 pages", "Reviewed six."), ("How?", "<proposed_plan>")):
            self.assertEqual(self.fire("UserPromptSubmit", prompt=prompt), {})
            self.assertEqual(self.trace(last_assistant_message=draft), [])
            self.assertEqual(self.fire("Stop"), {})

    def test_registration_migrates_only_our_legacy_plan_matcher(self):
        path = self.root / "settings.json"
        other = {"type": "command", "command": "existing"}
        own = registration("claude")["PreToolUse"]["hooks"][0]
        path.write_text(json.dumps({"keep": 42, "hooks": {"PreToolUse": [
            {"matcher": "^ExitPlanMode$", "hooks": [other, own]}]}}))
        for host in ("codex", "claude"):
            install(host, path)
            once = path.read_bytes()
            install(host, path)
            self.assertEqual(once, path.read_bytes())
        settings = json.loads(once)
        self.assertEqual(settings["keep"], 42)
        groups = settings["hooks"]["PreToolUse"]
        self.assertEqual(groups[0], {"matcher": "^ExitPlanMode$", "hooks": [other]})
        self.assertEqual(groups[1:], [registration(h)["PreToolUse"] for h in ("codex", "claude")])


if __name__ == "__main__":
    unittest.main()
