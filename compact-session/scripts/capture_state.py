"""Capture Git evidence for explicitly selected files. Compare returned dicts on resume."""

import ast
import hashlib
import os
from pathlib import Path
import re
import stat
import subprocess


HEADER = re.compile(rb"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@(?: (.*))?$")
DECLARATION = re.compile(
    r"^\s*(?:(?:export|default|public|private|protected|static|async|open|final|pub)\s+)*"
    r"(?:def|class|function|func|fn|struct|enum|interface|trait)\s+([^\W\d]\w*)\b"
)
DIFF = ("diff", "--no-ext-diff", "--no-textconv", "--no-color", "--no-relative",
        "--ignore-submodules=none", "--find-renames")
CHANGES = {"A": "added", "D": "deleted", "M": "modified", "R": "renamed",
           "T": "type-changed", "U": "unmerged"}


def _git(root, *args, optional=False):
    result = subprocess.run(
        ["git", "--no-optional-locks", "--literal-pathspecs", "-C", root, *args],
        capture_output=True, env={**os.environ, "LC_ALL": "C"},
    )
    if result.returncode:
        if optional:
            return None
        raise ValueError(f"git {args[0]} could not read checkpoint evidence in {root}")
    return result.stdout


def _selected(root, paths):
    selected = set()
    for raw in paths:
        path = Path(raw)
        if path.is_absolute() or not path.parts or any(p.lower() in {"..", ".git"} for p in path.parts):
            raise ValueError(f"select a workspace-relative file: {raw!r}")
        if any((root / parent).is_symlink() for parent in path.parents):
            raise ValueError(f"selected file passes through a symlink: {raw!r}")
        if not (root / path).is_symlink() and (root / path).is_dir():
            raise ValueError(f"select individual files inside {raw!r}")
        selected.add(str(path))
    return sorted(selected)


def _local(file):
    """Fingerprint a regular file or the link itself. Never open devices or FIFOs."""
    try:
        mode = file.lstat().st_mode
    except FileNotFoundError:
        return None
    digest = hashlib.sha256()
    if stat.S_ISLNK(mode):
        digest.update(os.fsencode(os.readlink(file)))
        kind = "symlink"
    elif stat.S_ISREG(mode):
        with file.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
        kind = "executable" if mode & stat.S_IXUSR else "file"
    else:
        raise ValueError(f"select a regular file or symlink: {file}")
    return {"kind": kind, "sha256": digest.hexdigest()}


def _scopes(root, revision, path):
    if not path.endswith(".py"):
        return []
    if revision == "worktree":
        file = root / path
        if file.is_symlink() or not file.is_file():
            return []
        code = file.read_bytes()
    else:
        prefix = "HEAD:" if revision == "head" else ":0:"
        code = _git(root, "cat-file", "blob", prefix + path, optional=True)
    if code is None:
        return []
    try:
        tree = ast.parse(code)
    except (SyntaxError, ValueError, RecursionError, UnicodeError):
        return []

    scopes = []
    pending = [(tree, ())]
    while pending:
        node, parent = pending.pop()
        if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            parent = (*parent, node.name)
            start = min([node.lineno, *(d.lineno for d in node.decorator_list)])
            scopes.append((start, node.end_lineno, parent))
        pending.extend((child, parent) for child in reversed(list(ast.iter_child_nodes(node))))
    return scopes


def _symbols(scopes, start, count):
    if not count:
        return []
    end = start + count - 1
    overlapping = [name for first, last, name in scopes if first <= end and last >= start]
    # When the whole hunk is inside a method, its enclosing class is redundant.
    containing = [name for first, last, name in scopes if first <= start and last >= end]
    ancestors = {name[:i] for name in containing for i in range(1, len(name))}
    return [".".join(name) for name in dict.fromkeys(overlapping) if name not in ancestors]


def _changes(root, layer, selected):
    flags = ["--cached"] if layer == "staged" else []
    names = _git(root, *DIFF, *flags, "--name-status", "-z", "--", *selected)
    fields = iter(names.split(b"\0")[:-1])
    for field in fields:
        kind = chr(field[0])
        old = os.fsdecode(next(fields))
        new = os.fsdecode(next(fields)) if kind == "R" else old
        if old not in selected or new not in selected:
            raise ValueError("select individual files, including deleted files, by exact path")
        yield kind, old, new


def _layer(root, layer, kind, old, new):
    flags = ["--cached"] if layer == "staged" else []
    patch = _git(root, *DIFF, *flags, "--unified=0", "--inter-hunk-context=0",
                 "--full-index", "--diff-algorithm=myers", "--no-indent-heuristic",
                 "--src-prefix=a/", "--dst-prefix=b/", "--submodule=short",
                 "--output-indicator-new=+", "--output-indicator-old=-",
                 "--", *dict.fromkeys([old, new]))
    evidence = {"change": CHANGES[kind], "sha256": hashlib.sha256(patch).hexdigest(),
                "binary": False, "hunks": []}
    scopes = {}
    for line in patch.split(b"\n"):
        if line.startswith(b"Binary files "):
            evidence["binary"] = True
        header = HEADER.fullmatch(line)
        if not header:
            continue
        a, n, b, m, heading = header.groups()
        hunk = {"old": [int(a), int(n or 1)], "new": [int(b), int(m or 1)]}
        # Git's heading can include a default argument, a literal, or arbitrary prose.
        if heading:
            context = DECLARATION.match(os.fsdecode(heading))
            if context:
                hunk["git_context"] = context.group(1)
        for side, path, revision in (
            ("old", old, "head" if layer == "staged" else "index"),
            ("new", new, "index" if layer == "staged" else "worktree"),
        ):
            if hunk[side][1] and path.endswith(".py"):
                if side not in scopes:
                    scopes[side] = _scopes(root, revision, path)
                symbols = _symbols(scopes[side], *hunk[side])
                if symbols:
                    hunk[f"{side}_symbols"] = symbols
        evidence["hunks"].append(hunk)
    return evidence


def capture(workspace, paths):
    """Return branch, HEAD, and evidence indexed by literal workspace-relative file name.

    Old/new coordinates are Git [start, count] ranges, including count-zero anchors.
    A layer digest covers its full patch, including binary object IDs and mode changes.
    No raw diff, Git heading, or file contents are returned.
    """
    root = Path(workspace).resolve(strict=True)
    selected = _selected(root, paths)
    try:
        top = _git(root, "rev-parse", "--show-toplevel", optional=True)
    except FileNotFoundError:
        top = None
    entries = {p: {"status": "missing", "staged": None, "unstaged": None} for p in selected}
    state = {"branch": None, "head": None, "paths": entries}
    if top is None:
        for path, entry in entries.items():
            local = _local(root / path)
            if local:
                entry.update(status="local", local=local)
        return state
    if Path(os.fsdecode(top[:-1])).resolve() != root:
        raise ValueError("capture requires the root of the Git worktree")
    branch = _git(root, "symbolic-ref", "--quiet", "--short", "HEAD", optional=True)
    head = _git(root, "rev-parse", "--verify", "HEAD", optional=True)
    state.update(branch=os.fsdecode(branch.rstrip(b"\n")) if branch else None,
                 head=head.decode().strip() if head else None)
    if not selected:
        return state

    index = _git(root, "ls-files", "--stage", "-z", "--", *selected)
    indexed = set()
    for line in index.split(b"\0")[:-1]:
        info, name = line.split(b"\t", 1)
        path = os.fsdecode(name)
        if path not in entries:
            raise ValueError("select individual tracked files by exact path")
        indexed.add(path)
        mode, oid, stage = info.decode().split()
        entry = entries[path]
        if stage == "0":
            entry["status"] = "tracked"
        else:
            entry["status"] = "unmerged"
            entry.setdefault("index_stages", {})[stage] = [mode, oid]
    for layer in ("staged", "unstaged"):
        for kind, old, new in _changes(root, layer, selected):
            entry = entries[new]
            if entry["status"] == "unmerged":
                continue
            entry["status"] = "tracked"
            entry[layer] = _layer(root, layer, kind, old, new)
            if old != new:
                entries[old]["status"] = "tracked"
                entries[old][layer] = {"change": "renamed-to", "to": new}
                entry[layer]["from"] = old
    others = _git(root, "ls-files", "--others", "--exclude-standard", "-z", "--", *selected)
    untracked = {os.fsdecode(name) for name in others.split(b"\0")[:-1]}
    for path, entry in entries.items():
        file = root / path
        # Git may suppress a tracked edit (assume-unchanged, skip-worktree,
        # or a clean filter). Check actual bytes independently of the patch.
        local = _local(file)
        if path in untracked:
            entry["status"] = "untracked"
        elif path not in indexed and local:
            entry["status"] = "ignored"
        if local or entry["status"] == "unmerged":
            entry["local"] = local
    return state
