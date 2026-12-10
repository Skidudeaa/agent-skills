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
        return self.fire(event, host, tool_name="Bash", tool_input={"command": command}, **data)

    def context(self, response, event):
        self.assertEqual(set(response), {"hookSpecificOutput"})
        output = response["hookSpecificOutput"]
        self.assertEqual(output["hookEventName"], event)
        return output["additionalContext"]

    def test_peer_edits_and_worker_commands_do_not_trigger_the_waiting_agent(self):
        self.fire("UserPromptSubmit", prompt="Wait for the reviewer.")
        (self.root / "peer-edit").write_text("changed")
        self.bash("worker command", agent_id="worker")
        self.assertEqual(self.fire("PostToolUse", agent_id="worker", tool_name="apply_patch"), {})
        self.assertEqual(self.fire("Stop"), {})

    def test_shell_only_turn_gets_one_check_without_replaying_the_command(self):
        for host in ("codex", "claude"):
            self.fire("UserPromptSubmit", host)
            output = self.bash("python3 - <<'PY'\nlarge script body\nPY", host,
                               tool_response={"stdout": "private output"})
            note = self.context(output, "PostToolUse")
            self.assertIn("keep routine tool status out of it", note)
            self.assertNotIn("python3", note)
            self.assertNotIn("private output", note)
            self.assertEqual(self.bash("another command", host), {})
            self.assertEqual(self.fire("Stop", host), {})

    def test_oled_status_reply_ends_without_a_second_answer(self):
        command = "date; ps -o pid,etime -p $(pgrep -f azoth_live.py | head -1) 2>&1; ls -la ~/Library/Logs/azoth-live"
        log = "23:25:31 change pending; uploading at the next pause in typing"
        reply = (
            "No — the opposite. There is nothing for you to type; the reel upload is waiting for you to stop.\n\n"
            f"The agent logged {log}, which means it has a fresh reel ready and is holding it until "
            "the keyboard and mouse have been untouched for 3 minutes (IDLE_S = 180). "
            "Every keypress or mouse move resets that clock.\n\n"
            "So to get the OLED refreshed: hands off the keyboard and mouse for about 3 minutes. "
            "The screen then goes dark for about 2.5 minutes while it uploads, and the log gets a "
            "keyboard refreshed: reel line when it is done.\n\n"
            "In the meantime, the thing I still need from you is the look and feel: are the keys lit now, "
            "and does typing on profile 1 feel right?"
        )
        for host in ("codex", "claude"):
            with self.subTest(host=host):
                self.assertEqual(self.fire("UserPromptSubmit", host, prompt="Do I need to type anything?"), {})
                self.context(self.bash(command, host, tool_response={"stdout": log}), "PostToolUse")
                self.assertEqual(self.fire("Stop", host, last_assistant_message=reply), {})
                self.assertEqual(list((self.root / "cache" / "trust-but-verify").iterdir()), [])

    def test_edit_or_plan_gets_one_check_without_interrupting_work(self):
        for host, plan in (("codex", "update_plan"), ("claude", "ExitPlanMode")):
            for tool in ("Write", plan):
                with self.subTest(host=host, tool=tool):
                    self.fire("UserPromptSubmit", host, prompt="How should this work?")
                    event = "PostToolUse"
                    check = self.context(self.fire(event, host, tool_name=tool), event)
                    self.assertIn("change the outcome or the user's next action", check)
                    self.assertIn("If the answer still holds, leave it alone", check)
                    self.assertEqual(self.fire("PreToolUse", host, tool_name="Bash"), {})
                    self.assertEqual(self.fire(event, host, tool_name=tool), {})
                    self.assertEqual(self.fire("Stop", host, last_assistant_message="<proposed_plan>"), {})

    def test_audit_gets_coverage_check_before_any_answer_or_tool_use(self):
        for host in ("codex", "claude"):
            event = "UserPromptSubmit"
            check = self.context(self.fire(event, host, prompt="Review all 24 pages"), event)
            self.assertIn("unsupported claim about cause, intent, or completion", check)
            self.assertEqual(self.bash("head -n 6 pages.txt", host), {})
            self.assertEqual(self.fire("PostToolUse", host, tool_name="Write"), {})
            self.assertEqual(self.fire("Stop", host, last_assistant_message="Reviewed six of 24 pages."), {})

    def test_plan_request_and_explicit_invocation_get_a_check(self):
        for prompt in ("Can you draft an implementation plan?", "$trust-but-verify", "/trust-but-verify"):
            self.context(self.fire("UserPromptSubmit", prompt=prompt), "UserPromptSubmit")
            self.assertEqual(self.fire("Stop", last_assistant_message="## Plan"), {})

    def test_incidental_failure_and_skill_mention_do_not_request_a_second_answer(self):
        for host in ("codex", "claude"):
            self.assertEqual(self.fire("UserPromptSubmit", host, prompt="My trust but verify hook is noisy."), {})
            note = self.context(self.bash("rg complete activity.log", host, event="PostToolUseFailure",
                                          error="Exit code 1"), "PostToolUseFailure")
            self.assertIn("If the answer still holds, leave it alone", note)
            self.assertNotIn("Exit code 1", note)
            self.assertEqual(self.fire("Stop", host, last_assistant_message="The log has no completion entry."), {})

    def test_registration_migrates_legacy_paths_and_drops_dead_pretooluse(self):
        path = self.root / "settings.json"
        other = {"type": "command", "command": "existing"}
        stale_claude = {"type": "command", "command": "python3 /old/agent-skills/trust-but-verify/scripts/hook.py claude", "timeout": 10}
        stale_codex = {"type": "command", "command": "python3 /old/agent-skills/trust-but-verify/scripts/hook.py codex", "timeout": 10}
        path.write_text(json.dumps({
            "keep": 42,
            "hooks": {
                "PreToolUse": [
                    {"matcher": "^ExitPlanMode$", "hooks": [other, stale_claude]},
                    {"hooks": [stale_claude]},
                    {"hooks": [stale_codex]},
                ],
                "Stop": [{"hooks": [stale_claude]}, {"hooks": [stale_codex]}],
            },
        }))
        for host in ("codex", "claude"):
            install(host, path)
            once = path.read_bytes()
            install(host, path)
            self.assertEqual(once, path.read_bytes())
        settings = json.loads(once)
        self.assertEqual(settings["keep"], 42)
        self.assertEqual(settings["hooks"]["PreToolUse"], [{"matcher": "^ExitPlanMode$", "hooks": [other]}])
        self.assertEqual(settings["hooks"]["Stop"], [registration(h)["Stop"] for h in ("codex", "claude")])
        for host in ("codex", "claude"):
            cmd = registration(host)["Stop"]["hooks"][0]["command"]
            self.assertIn("$HOME/.agents/skills/trust-but-verify/scripts/hook.py", cmd)
            self.assertNotIn("PreToolUse", registration(host))


if __name__ == "__main__":
    unittest.main()
