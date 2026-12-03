#!/usr/bin/env python3
"""Publish one complete, local compaction record. Markdown arrives on stdin."""

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

from capture_state import capture


def sections_of(record):
    """Check the envelope. The author checks the evidence and the next move."""
    sections = {}
    current = None
    for line in record.splitlines():
        if line.startswith("## "):
            current = line[3:].strip()
            if current not in {"Now", "Next", "Keep", "Finish"} or current in sections:
                raise ValueError(f"unexpected or duplicate section: {current}")
            sections[current] = []
        elif current:
            sections[current].append(line)
        elif line.strip():
            raise ValueError("start the record with ## Now")
    if list(sections) not in (["Now", "Next", "Finish"], ["Now", "Next", "Keep", "Finish"]):
        raise ValueError("expected ## Now, ## Next, optional ## Keep, then ## Finish")
    for name, lines in sections.items():
        if not any(line.strip() for line in lines):
            raise ValueError(f"empty section: {name}")
    return {name: "\n".join(lines).strip() for name, lines in sections.items()}


def anchors(sections):
    facts = {}
    for line in sections.get("Keep", "").splitlines():
        if not line.strip():
            continue
        match = re.fullmatch(r"- \[([a-z0-9]+(?:-[a-z0-9]+)*)\] (\S.*)", line)
        if not match:
            raise ValueError(f"each Keep fact must be a single line: - [lowercase-hyphenated-key] fact; got {line!r}")
        key, fact = match.groups()
        if key in facts:
            raise ValueError(f"duplicate Keep key: {key}")
        facts[key] = fact
    return facts


def read_saved(path):
    path = Path(path)
    content = path.read_bytes()
    meta = json.loads(path.with_name("meta.json").read_text(encoding="utf-8"))
    if not isinstance(meta, dict) or meta.get("format") != 1:
        raise ValueError("unrecognized checkpoint metadata; inspect the Markdown directly")
    if not isinstance(meta.get("watch"), list) or not all(isinstance(p, str) for p in meta["watch"]):
        raise ValueError("invalid watch list in checkpoint metadata")
    if meta["record_sha256"] != hashlib.sha256(content).hexdigest():
        raise ValueError("saved Markdown has changed since capture; inspect the edited record")
    _, start, body = content.decode("utf-8").partition("\n## Now\n")
    if not start:
        raise ValueError("saved record has no Now section")
    return meta, sections_of("## Now\n" + body)


def merge_record(sections, earlier, resolved):
    retained = anchors(earlier)
    new = anchors(sections)
    for key in resolved:
        if key not in retained:
            raise ValueError(f"cannot resolve unknown prior Keep key: {key}")
        del retained[key]
    for key, fact in new.items():
        if key in retained and retained[key] != fact:
            raise ValueError(f"Keep fact [{key}] changed; use --resolve {key} to supersede it")
        retained[key] = fact
    if retained:
        sections["Keep"] = "\n".join(f"- [{key}] {fact}" for key, fact in retained.items())
    return "\n\n".join(
        f"## {name}\n\n{sections[name]}" for name in ("Now", "Next", "Keep", "Finish") if name in sections
    )


def git(*args):
    try:
        result = subprocess.run(
            ["git", *args], capture_output=True, text=True, check=False
        )
    except FileNotFoundError:
        return None
    return result.stdout.rstrip("\n") if result.returncode == 0 else None


def publish(args, record):
    sections = sections_of(record)
    prior, earlier = read_saved(args.prior) if args.prior else ({}, {})
    record = merge_record(sections, earlier, args.resolve)
    cwd = Path.cwd()
    git_root = git("rev-parse", "--show-toplevel")
    root = Path(git_root) if git_root else cwd
    watch = sorted(set(args.watch if args.watch is not None else prior.get("watch", [])))
    evidence = capture(root, watch)
    watch = sorted(evidence["paths"])
    # A path given relative to a subdirectory is recorded as "missing", and every later
    # check would report a match no matter what happens to the real file.
    for path, entry in evidence["paths"].items():
        if entry["status"] != "missing":
            continue
        if cwd != root and os.path.lexists(cwd / path):
            fixed = (cwd / path).relative_to(root)
            raise ValueError(f"--watch {path} is relative to {cwd}; pass --watch {fixed} (paths are relative to {root})")
        print(f"note: watched {path} does not exist yet; any later creation reads as drift", file=sys.stderr)
    timestamp = datetime.now(timezone.utc)
    captured_at = timestamp.isoformat(timespec="microseconds")
    header = [
        f"# {args.slug}",
        "",
        f"Captured UTC: {captured_at}",
        f"Workspace: {root}",
        f"Working directory: {cwd.relative_to(root)}",
    ]
    if git_root:
        header.append(f"Git: {evidence['branch'] or '(detached)'} @ {evidence['head'] or '(no commit)'}")
    if watch:
        header.append("File evidence: [changes.json](changes.json)")
    header.extend([
        "",
        "On continuation, check this record against the current checkout and any live job before taking Next. "
        "With compact-session installed, use its scripts/validate_state.py --check-resume on this file.",
    ])

    store = root / ".compact-session"
    if store.is_symlink():
        raise ValueError(f"choose a workspace-local directory; {store} is a symlink")
    store.mkdir(mode=0o700, exist_ok=True)
    # The workspace copy is local by default, even under a broad git add.
    if git_root:
        try:
            with (store / ".gitignore").open("x", encoding="utf-8") as ignore:
                ignore.write("*\n")
        except FileExistsError:
            pass

    # A private directory per cut also keeps simultaneous sessions independent.
    prefix = f"{args.slug}-{timestamp:%Y%m%dT%H%M%SZ}-"
    directory = Path(tempfile.mkdtemp(prefix=prefix, dir=store))
    draft = directory / ".writing"
    target = directory / "state.md"
    content = "\n".join(header) + "\n\n" + record.rstrip() + "\n"
    meta = {
        "format": 1,
        "workspace": str(root),
        "git": bool(git_root),
        "captured_at": captured_at,
        "session_id": args.session_id,
        "watch": watch,
        "record_sha256": hashlib.sha256(content.encode("utf-8")).hexdigest(),
    }
    evidence_path = directory / "changes.json"
    meta_path = directory / "meta.json"
    try:
        raw = (json.dumps(evidence, ensure_ascii=True, indent=2) + "\n").encode("utf-8")
        evidence_path.write_bytes(raw)
        meta["changes_sha256"] = hashlib.sha256(raw).hexdigest()
        meta_path.write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
        draft.write_text(content, encoding="utf-8")
        os.replace(draft, target)
        if target.read_text(encoding="utf-8") != content:
            raise OSError("checkpoint read-back differed from the submitted record")
    except BaseException:
        for path in (draft, target, meta_path, evidence_path):
            path.unlink(missing_ok=True)
        directory.rmdir()
        raise
    return target


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("slug", help="short lowercase task name, e.g. csv-import")
    parser.add_argument("--watch", action="append", metavar="FILE", help="Git root-relative file relevant to Next; repeatable")
    parser.add_argument("--prior", type=Path, help="earlier state.md for this task")
    parser.add_argument("--resolve", action="append", default=[], metavar="KEY", help="retire or replace a superseded prior Keep fact")
    parser.add_argument("--session-id", help="active host's own session identifier for optional hooks")
    args = parser.parse_args()
    if len(args.slug) > 64 or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", args.slug):
        parser.error("use up to 64 lowercase letters, digits and separating hyphens")
    try:
        print(publish(args, sys.stdin.read()))
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
        parser.exit(1, f"checkpoint not saved: {exc}\n")


if __name__ == "__main__":
    main()
