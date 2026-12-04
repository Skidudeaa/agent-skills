#!/usr/bin/env python3
"""Optional project hook. Input and output use the selected host's JSON protocol."""

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import tempfile

from capture_state import capture


CHECK_TIMEOUT = 2
UNBOUND_PATHS = 20


def git(cwd, *args, timeout=1):
    try:
        result = subprocess.run(
            ["git", "--no-optional-locks", "-C", str(cwd), *args],
            capture_output=True, text=True, timeout=timeout, check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return result.stdout.rstrip("\n") if result.returncode == 0 else None


def find_checkpoint(root, session):
    """Select by capture time within this worktree and session. Ties are ambiguous."""
    store = root / ".compact-session"
    if store.is_symlink() or not store.is_dir():
        return None
    matches = []
    for directory in store.iterdir():
        if directory.is_symlink() or not directory.is_dir():
            continue
        meta = directory / "meta.json"
        state = directory / "state.md"
        if meta.is_symlink() or state.is_symlink() or not state.is_file():
            continue
        try:
            data = json.loads(meta.read_text(encoding="utf-8"))
            if data["session_id"] != session or data["workspace"] != str(root):
                continue
            captured = datetime.fromisoformat(data["captured_at"].replace("Z", "+00:00"))
            if captured.tzinfo is not None:
                matches.append((captured, state))
        except (KeyError, OSError, TypeError, ValueError, AttributeError):
            continue
    matches.sort(reverse=True)
    if not matches or (len(matches) > 1 and matches[0][0] == matches[1][0]):
        return None
    return matches[0][1]


def record_precompact(state, root, session, trigger):
    """Keep the latest pre-compaction observation separate from capture evidence."""
    meta = json.loads(state.with_name("meta.json").read_text(encoding="utf-8"))
    facts = {
        "observed_at": datetime.now(timezone.utc).isoformat(), "trigger": trigger,
        "session_id": session, "workspace": str(root),
        **capture(root, meta["watch"]),
    }
    fd, filename = tempfile.mkstemp(dir=state.parent)
    draft = Path(filename)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(json.dumps(facts, indent=2) + "\n")
        os.replace(draft, state.with_name("precompact.json"))
    finally:
        draft.unlink(missing_ok=True)


def resume_context(state, root):
    validator = Path(__file__).resolve().with_name("validate_state.py")
    command = [sys.executable, "-B", str(validator), "--check-resume", str(state)]
    try:
        result = subprocess.run(command, cwd=root, capture_output=True, text=True,
                                errors="replace", timeout=CHECK_TIMEOUT)
        outcome = {0: "match", 1: "drift"}.get(result.returncode, "error")
        detail = (result.stdout if result.returncode in (0, 1) else result.stderr).strip()
        detail = " ".join(detail.split())[:320]
    except (OSError, subprocess.TimeoutExpired) as error:
        outcome = "error"
        detail = "validation timed out" if isinstance(error, subprocess.TimeoutExpired) else str(error)
    return (
        f"This session saved {json.dumps(str(state))}. Checkpoint evidence check: {outcome} "
        f"({json.dumps(detail)}). Recheck from this worktree with {shlex.join(command)}. "
        "On continuation read the record and reconcile current evidence and instructions before acting."
    )


def unbound_context(root):
    """Working-set facts for a compaction that no checkpoint covers. Empty outside Git.

    Read right after compaction rather than stored at PreCompact: the agent runs nothing in
    between, so this avoids a state file. Other processes can still change the tree meanwhile.
    """
    if git(root, "rev-parse", "--is-inside-work-tree") is None:
        return ""
    # Two 1 s calls precede this inside the 5 s hook budget. A failed or slow status must
    # say so rather than vanish like "not Git".
    status = git(root, "status", "--porcelain=v1", "--untracked-files=normal", timeout=2)
    if status is None:
        return (" No compact-session checkpoint covers this compaction, and git status failed or "
                f"took over 2 s in {root}. Check the summary's claims about files against git before acting.")
    head = git(root, "rev-parse", "--short", "HEAD")
    branch = git(root, "symbolic-ref", "--quiet", "--short", "HEAD") or "(detached)"
    changed = status.splitlines()
    listed = "; ".join(line.strip() for line in changed[:UNBOUND_PATHS])
    if len(changed) > UNBOUND_PATHS:
        listed += f"; +{len(changed) - UNBOUND_PATHS} more"
    tree = f"{len(changed)} changed path(s): {listed}" if changed else "a clean worktree"
    return (
        f" No compact-session checkpoint covers this compaction. Right after it, {root} is on "
        f"{branch} @ {head or '(no commit)'} with {tree}. Check the summary's claims about files, "
        "edits and test results against git status and git diff before acting on them."
    )


def handle(host, event):
    google = host == "antigravity"
    name = event.get("hookEventName" if google else "hook_event_name")
    raw_id = event.get("conversationId" if google else "session_id")
    cwd = event.get("cwd")
    if not isinstance(raw_id, str) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,160}", raw_id):
        return None
    if not isinstance(cwd, str) or not Path(cwd).is_absolute() or not Path(cwd).is_dir():
        return None
    session = f"{host}:{raw_id}"
    source = event.get("source")
    if name == "PreCompact" and not google and event.get("trigger") in ("auto", "manual"):
        root = Path(git(cwd, "rev-parse", "--show-toplevel") or cwd).resolve()
        state = find_checkpoint(root, session)
        if state:
            record_precompact(state, root, session, event["trigger"])
        return None
    # /clear and a forked session start under a new ID, so they need it injected too.
    if name != "SessionStart" or (not google and source not in ("startup", "clear", "fork", "compact", "resume")):
        return None
    message = f"For compact-session captures in this conversation, use --session-id {session}."
    if google or source in ("compact", "resume"):
        root = Path(git(cwd, "rev-parse", "--show-toplevel") or cwd).resolve()
        state = find_checkpoint(root, session)
        if state:
            message += " " + resume_context(state, root)
        elif source == "compact":
            message += unbound_context(root)
    if google:
        return {"injectSteps": [{"systemMessage": {"systemMessage": message}}]}
    return {"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": message}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("host", choices=("claude", "codex", "antigravity"))
    host = parser.parse_args().host
    try:
        event = json.load(sys.stdin)
        if isinstance(event, dict):
            response = handle(host, event)
            if response:
                print(json.dumps(response))
    except (OSError, ValueError, RuntimeError, KeyError, TypeError, subprocess.SubprocessError) as error:
        print(f"compact-session hook skipped: {error}", file=sys.stderr)


if __name__ == "__main__":
    main()
