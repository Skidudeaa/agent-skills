#!/usr/bin/env python3
"""Read-only search of Antigravity CLI (agy) conversations for feature anchors.

Usage: python3 search-agy-sessions.py ANCHOR [ANCHOR ...] [--limit N] [--context N] [--conversation ID]
Prints conversation id, step index, (title, workspaces, last modified, parent) and a
printable window around the first case-insensitive hit per step. Step payloads are
protobuf blobs, so the window is raw text with binary runs collapsed to spaces.
Root: $AGY_HOME or ~/.gemini/antigravity-cli (inside the snap, ~ is the snap's HOME).
"""
import argparse
import glob
import os
import re
import sqlite3
import sys


def ro(path: str) -> sqlite3.Connection:
    return sqlite3.connect(f"file:{path}?mode=ro", uri=True)


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Read-only search of Antigravity CLI (agy) sessions.")
    parser.add_argument("anchors", nargs="+", help="Case-insensitive text anchors to match")
    parser.add_argument("--limit", type=int, default=50, help="Max matching steps to print (0 = unlimited, default 50)")
    parser.add_argument("--context", type=int, default=200, help="Bytes of surrounding window before/after hit (default 200)")
    parser.add_argument("--conversation", help="Restrict search to a single conversation ID prefix")
    return parser.parse_args(argv)


def main(argv: list[str]) -> None:
    args = parse_args(argv)
    anchors = [a.lower().encode() for a in args.anchors]
    root = os.environ.get("AGY_HOME") or os.path.expanduser("~/.gemini/antigravity-cli")
    summaries = f"{root}/conversation_summaries.db"
    if not os.path.exists(summaries):
        sys.exit(f"no Antigravity data at {root}; set AGY_HOME")
    meta = {r[0]: r[1:] for r in ro(summaries).execute(
        "select conversation_id, title, workspace_uris, last_modified_time,"
        " parent_conversation_id from conversation_summaries")}
    hits = 0
    for db in sorted(glob.glob(f"{root}/conversations/*.db")):
        cid = os.path.basename(db)[:-3]
        if args.conversation and not cid.startswith(args.conversation):
            continue
        for idx, payload in ro(db).execute("select idx, step_payload from steps order by idx"):
            low = (payload or b"").lower()
            for a in anchors:
                i = low.find(a)
                if i >= 0:
                    window = re.sub(rb"[^\x20-\x7e]+", b" ", payload[max(0, i - args.context):i + args.context + 100])
                    print(cid, idx, meta.get(cid, ("?",)), "\n   ", window.decode(), "\n")
                    hits += 1
                    if args.limit > 0 and hits >= args.limit:
                        print(f"... capped at {args.limit} hits; pass --limit 0 for all", file=sys.stderr)
                        return
                    break


if __name__ == "__main__":
    main(sys.argv[1:])
