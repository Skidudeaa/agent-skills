#!/usr/bin/env python3
"""Compare the current checkout to the checkpoint immediately before continuing."""

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys

from capture_state import capture
from save import anchors, git, read_saved


def compare(path):
    meta, sections = read_saved(path)
    anchors(sections)
    git_root = git("rev-parse", "--show-toplevel")
    root = Path(git_root or Path.cwd())
    changes = []
    if str(root) != meta["workspace"]:
        changes.append(f"workspace moved: {meta['workspace']} -> {root}")
    if bool(git_root) != meta["git"]:
        changes.append("Git checkout availability changed")

    raw = path.with_name("changes.json").read_bytes()
    if hashlib.sha256(raw).hexdigest() != meta["changes_sha256"]:
        raise ValueError("saved changes.json has changed since capture")
    old = json.loads(raw)
    if sorted(old["paths"]) != sorted(meta["watch"]):
        raise ValueError("saved watch list differs from the recorded file evidence")
    now = capture(root, meta["watch"])
    for field in ("branch", "head"):
        if old[field] != now[field]:
            changes.append(f"{field}: {old[field]} -> {now[field]}")
    for name, saved in old["paths"].items():
        current = now["paths"][name]
        layers = sorted(k for k in saved.keys() | current.keys() if saved.get(k) != current.get(k))
        if layers:
            changes.append(f"{name}: {', '.join(layers)} changed")
    scope = "branch, HEAD and " if meta["git"] else ""
    return changes, f"{scope}{len(old['paths'])} watched path(s) match"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check-resume", type=Path, metavar="STATE.MD", required=True)
    args = parser.parse_args()
    try:
        changes, message = compare(args.check_resume)
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
        print(f"Could not validate checkpoint: {exc}", file=sys.stderr)
        return 2
    if changes:
        print("Recheck the affected assumptions before executing Next:")
        print("\n".join(changes))
        return 1
    print(message)
    return 0


if __name__ == "__main__":
    sys.exit(main())
