#!/usr/bin/env python3
"""Prompt for one evidence check before the assistant replies."""

import fcntl
import hashlib
import json
import os
import re
import stat
import sys
from pathlib import Path


REQUEST = re.compile(
    r"^[ \t]*(?:(?:please|can you|could you|would you) )?"
    r"(?:audit\b|plan\b|(?:review|check|inspect|critique) (?:all|each|every)\b|"
    r"(?:make|write|draft|propose|outline) (?:a |an |the )?(?:\w+ )?plan\b|"
    r"[$/]trust-but-verify\b|(?:do a )?bs check\b)",
    re.I | re.M,
)
CHECK_TOOLS = {"Bash", "apply_patch", "Edit", "MultiEdit", "Write", "NotebookEdit", "ExitPlanMode", "update_plan"}
CHECK = (
    "Continue the task normally. Before answering, silently challenge the one assumption that could change "
    "the outcome or the user's next action. Use only what you already observed to narrow any unsupported "
    "claim about cause, intent, or completion. If the answer still holds, leave it alone. "
    "Give one answer to the user's question and keep routine tool status out of it."
)


def dispatch(host, event):
    name = event["hook_event_name"]
    if name not in ("UserPromptSubmit", "PostToolUse", "PostToolUseFailure", "Stop") or not event.get("session_id"):
        return {}
    if name in ("PostToolUse", "PostToolUseFailure") and event.get("tool_name") not in CHECK_TOOLS:
        return {}
    turn = event.get("turn_id") if host == "codex" else event.get("prompt_id")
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
        if name == "Stop":
            path.unlink(missing_ok=True)
            return {}

        if name == "UserPromptSubmit":
            advised = bool(event.get("permission_mode") == "plan" or REQUEST.search(event.get("prompt") or ""))
        else:
            state = json.load(handle)
            if state.get("advised") or state.get("checking"):
                return {}
            advised = True
        handle.seek(0)
        json.dump({"advised": advised}, handle)
        handle.truncate()
        if advised:
            return {"hookSpecificOutput": {"hookEventName": name, "additionalContext": CHECK}}
        return {}


if __name__ == "__main__":
    print(json.dumps(dispatch(sys.argv[1], json.load(sys.stdin))))
