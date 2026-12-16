#!/usr/bin/env python3
"""Read recent user text on demand from one host-provided transcript. Never write a copy."""

import argparse
from collections import deque
import json
from pathlib import Path


def recent_user_text(path, session):
    host, _, identifier = session.partition(":")
    if host not in ("codex", "claude") or not identifier or not path.is_file() or path.is_symlink():
        raise ValueError("expected a local transcript and its exact codex:ID or claude:ID")
    recent = deque(maxlen=3)
    identified = False
    with path.open("rb") as stream:
        for line in stream:
            try:
                item = json.loads(line)
            except ValueError:
                if not line.endswith(b"\n"):
                    break  # A final write may be in progress.
                raise ValueError("unrecognized transcript data") from None
            if host == "codex":
                message = item.get("payload")
                if item.get("type") == "session_meta":
                    if message.get("id") != identifier:
                        raise ValueError("Codex session ID mismatch")
                    identified = True
                if not identified or item.get("type") != "response_item" or message.get("role") != "user":
                    continue
                blocks = message.get("content", [])
                texts = [b["text"] for b in blocks if b.get("type") == "input_text"]
                injected = ("# AGENTS.md instructions", "<environment_context>", "<subagent_notification>",
                            "<turn_aborted>", "<permissions instructions>", "<collaboration_mode>")
                texts = [t for t in texts if not t.lstrip().startswith(injected)]
            else:
                if item.get("sessionId") != identifier or item.get("type") != "user":
                    continue
                if item.get("isMeta") or item.get("isCompactSummary"):
                    continue
                content = item["message"]["content"]
                texts = [content] if isinstance(content, str) else [b["text"] for b in content if b.get("type") == "text"]
                if any(t.startswith(("<local-command-", "<command-name>", "<command-message>")) for t in texts):
                    continue
            text = "\n".join(texts).strip()
            if text:
                recent.append({"time": item.get("timestamp"), "user": text[:2000], "truncated": len(text) > 2000})
    if not recent:
        raise ValueError("no recognized user messages for that session")
    return list(recent)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--session-id", required=True)
    parser.add_argument("transcript", type=Path)
    args = parser.parse_args()
    try:
        history = recent_user_text(args.transcript, args.session_id)
    except (OSError, ValueError, AttributeError, KeyError, TypeError) as exc:
        parser.exit(2, f"User history unavailable: {exc}\n")
    print(json.dumps({"recent_user_history": history}, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
