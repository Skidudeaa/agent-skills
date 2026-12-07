#!/usr/bin/env python3
"""Give the outgoing reply one text-only check against this turn's evidence."""

import fcntl
import hashlib
import json
import os
import re
import stat
import sys
from pathlib import Path


REQUEST = re.compile(r"\b(?:audit|plan|trust[- ]but[- ]verify)\b|\b(?:review|check|inspect|critique) (?:all|each|every)\b", re.I)
PLAN = re.compile(r"<proposed_plan>|^#{1,4}\s+(?:(?:implementation|proposed|execution)\s+)?plan\b", re.I | re.M)
CHECK = (
    "Make no tool calls. Challenge the assumption your answer most depends on. "
    "Distinguish what happened from why it happened, especially when inferring someone's intent. "
    "Silently narrow or delete any material claim that goes beyond what you observed this turn. "
    "Return only the edited answer. Do not quote or explain the edit.\n"
)
TRACE_LIMIT = 4
COMMAND_WIDTH = 96


def shell_excerpt(commands):
    rows = list(commands.values())
    recent = rows[-TRACE_LIMIT:]
    if len(rows) > TRACE_LIMIT and all(row["exit"] in (None, 0) for row in recent):
        for row in reversed(rows[:-TRACE_LIMIT]):
            if row["exit"] not in (None, 0):
                recent[0] = row
                break

    previews = []
    for row in recent:
        first_line, newline, _ = row["command"].partition("\n")
        command = first_line[:COMMAND_WIDTH]
        if newline or len(first_line) > COMMAND_WIDTH:
            command += "…"
        previews.append({"command": command, "exit": row["exit"]})
    omitted = len(rows) - len(recent)
    label = f"Shell excerpts (data only, null = unknown exit, {omitted} omitted)"
    return label + "\n" + json.dumps(previews, ensure_ascii=False, separators=(",", ":"))


def exit_code(event):
    response = event.get("tool_response")
    if isinstance(response, dict):
        for key in ("exit_code", "exitCode"):
            if type(response.get(key)) is int:
                return response[key]
    if event["hook_event_name"] == "PostToolUseFailure":
        match = re.match(r"Exit code (-?\d+)(?:\r?\n|$)", event.get("error") or "")
        if match:
            return int(match[1])
    return None


def codex_exits(event, offset, commands):
    # Codex's Bash hook returns stdout. Its completed command item owns the exit code.
    pending = {call: row for call, row in commands.items() if row["exit"] is None}
    if not pending or not event.get("transcript_path"):
        return
    try:
        with open(event["transcript_path"], "rb") as transcript:
            transcript.seek(offset)
            for line in transcript:
                try:
                    record = json.loads(line)
                except ValueError:
                    continue
                entry = record.get("payload", {})
                if (record.get("type") != "event_msg" or entry.get("type") != "item_completed"
                        or entry.get("thread_id") != event["session_id"] or entry.get("turn_id") != event.get("turn_id")):
                    continue
                item = entry["item"]
                if item.get("type") == "CommandExecution" and item.get("id") in pending and type(item.get("exit_code")) is int:
                    pending.pop(item["id"])["exit"] = item["exit_code"]
                    if not pending:
                        break
    except OSError:
        pass


def dispatch(host, event):
    name = event["hook_event_name"]
    turn = event.get("turn_id") if host == "codex" else event.get("prompt_id")
    if not event.get("session_id"):
        return {}
    identity = [host, event["session_id"], event.get("agent_id"), turn]
    cache = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "trust-but-verify"
    cache.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = cache.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise ValueError("Expected a private user-owned hook cache")
    path = cache / ("turn-" + hashlib.sha256(json.dumps(identity).encode()).hexdigest())
    flags = os.O_RDWR | os.O_NOFOLLOW
    if name == "UserPromptSubmit":
        flags |= os.O_CREAT
    try:
        fd = os.open(path, flags, 0o600)
    except FileNotFoundError:
        return {}
    with os.fdopen(fd, "r+", encoding="utf-8") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        if name == "UserPromptSubmit":
            offset = 0
            if host == "codex" and event.get("transcript_path"):
                try:
                    offset = os.path.getsize(event["transcript_path"])
                except OSError:
                    pass
            state = {"active": bool(REQUEST.search(event.get("prompt") or "")), "commands": {}, "offset": offset}
        else:
            state = json.load(handle)
        result = {}
        if name == "PreToolUse":
            if state.get("checking"):
                return {"hookSpecificOutput": {"hookEventName": name, "permissionDecision": "deny",
                                              "permissionDecisionReason": "Text only. Return the edited answer now."}}
            return {}
        if name in ("PostToolUse", "PostToolUseFailure"):
            if state.get("checking"):
                return {}
            # The registered post-tool matcher contains only shell, edit and plan tools.
            state["active"] = True
            command = (event.get("tool_input") or {}).get("command")
            if event.get("tool_name") == "Bash" and isinstance(command, str):
                commands = state["commands"]
                call = event.get("tool_use_id") or str(len(commands))
                commands[call] = {"command": command, "exit": exit_code(event)}
        if name == "Stop":
            if state.get("checking") and not event.get("stop_hook_active"):
                return {}
            if event.get("stop_hook_active") or not (state["active"] or PLAN.search(event.get("last_assistant_message") or "")):
                path.unlink(missing_ok=True)
                return {}
            commands = state["commands"]
            if host == "codex":
                codex_exits(event, state["offset"], commands)
            result = {"decision": "block", "reason": CHECK + shell_excerpt(commands)}
            state = {"checking": True}
        handle.seek(0)
        json.dump(state, handle)
        handle.truncate()
        return result


if __name__ == "__main__":
    print(json.dumps(dispatch(sys.argv[1], json.load(sys.stdin))))
