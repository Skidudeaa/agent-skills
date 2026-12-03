#!/usr/bin/env python3
"""afterburn — mechanical evidence and enforcement for the afterburn skill.

Subcommands:
  brief         Mine the session transcript + git into the raw evidence Phase 0/1/2 start from:
                done-claim docket, tool errors, retries, test timeline, edits after the last test,
                paths cited in prose but never opened, change set, foreign dirty files, callers of
                changed symbols, untouched definitions beside each hunk.
  revert-check  Two-armed coverage check in a throwaway worktree: run the tests with the change,
                then with the changed paths restored to <base>. --keep holds a path (a test written
                this session) at its changed state in both arms. Never touches the user's tree.
  lint          Validate the last AFTERBURN entry of a record file, the **Swing:** verdict included
                (its branch must exist and its tip must match), and compute the scoreboard from it.
                --pre-swing accepts a record whose swing is not taken yet. Exit 1 on any violation.

Stdlib only. Python 3.10+.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"

TEST_RE = re.compile(
    r"\b(pytest|python3? -m (pytest|unittest)|unittest|swift test|xcodebuild\b.*\btest\b|"
    r"npm (run )?test|pnpm (run )?test|yarn test|vitest|jest|go test|cargo test|make (test|check)|"
    r"tox\b|nox\b|playwright test|bun test)"
)
# Write verbs count only at command position, so `grep -n rm x` or `git log | grep cp` is not a write.
SHELL_WRITE_RE = re.compile(
    r"((?:^|[;&|(\n]|\$\(|\b(?:do|then|else)\s|\bxargs(?:\s+-\S+)*|-exec)\s*(?:sudo\s+|env\s+)?(?:\w+=\S*\s+)*"
    r"(?:sed\s+(?:-\S+\s+)*-i|perl\s+-pi|tee|mv|rm|cp|install|truncate|scp|rsync|systemctl|"
    r"git\s+(?:commit|push|reset|checkout|restore|apply|stash|rebase|merge|rm|mv))\b"
    r"|(?<![0-9&])>>?\s*(?!/dev/null\b)[~./\w\"'$])"
)


HEREDOC_WRITE_RE = re.compile(r"(?:<<-?\s*['\"]?\w+|\s-[ce]\s)[\s\S]*(\.write(?:_text|_bytes)?\(|open\([^)\n]*['\"][wax]b?\+?['\"]|writeFileSync)")


def is_shell_write(cmd: str) -> bool:
    """True if a Bash command writes files: a write verb at command position or a redirect (quoted
    text blanked first, so `rg 'mv|cp'` is a read), or a heredoc script that writes (`python3 - <<EOF`)."""
    return bool(SHELL_WRITE_RE.search(re.sub(r"'[^']*'|\"[^\"]*\"", "''", cmd)) or HEREDOC_WRITE_RE.search(cmd))
# Exit status lies when the test command is piped (`pytest | tail` exits 0), so outcome is read
# from the output too.
TEST_FAIL_RE = re.compile(
    r"(^FAILED\b|\bFAILED \(|\b\d+ (failed|failing|errors?)\b|^FAIL[: ]|failures=\d|^ERROR[: ]|"
    r"Test Suite '.*' failed|\*\* TEST FAILED \*\*|npm ERR!|Traceback \(most recent call last\)|✘|✗)",
    re.M,
)
DENIED_PREFIX = ("Permission to use", "The user doesn't want", "User rejected")
CLAIM_RE = re.compile(
    r"\b(pass(es|ed|ing)?|green|verified|confirmed|works?|working|fixed|resolved|deployed|live|synced|"
    r"shipped|tested|faster|slower|better|reduced|improved|no (errors|regressions|failures)|parses|"
    r"valid(ates|ated)?|installed|done|clean(ly)?|identical|matches)\b",
    re.I,
)
CODE_EXT = {
    "py", "swift", "js", "mjs", "cjs", "ts", "tsx", "jsx", "md", "json", "jsonl", "yaml", "yml", "toml",
    "sh", "txt", "html", "css", "sql", "rs", "go", "kt", "java", "c", "h", "cpp", "m", "mm", "plist",
    "cfg", "ini", "service", "conf", "lock", "xcconfig", "pbxproj", "env",
}
PATH_RE = re.compile(r"(?<![\w/@.-])((?:~|\.{1,2})?/?[\w.-]+(?:/[\w.-]+)*\.([A-Za-z][A-Za-z0-9]{0,8}))(?::(\d+))?")
URL_RE = re.compile(r"\b[a-z]+://\S+")
SYMBOL_RE = re.compile(
    r"^[+-]\s*(?:export\s+)?(?:public\s+|private\s+|internal\s+|fileprivate\s+|static\s+|final\s+|override\s+)*"
    r"(?:async\s+def|def|class|func|function|struct|enum|protocol|actor|interface|type|const|let)\s+([A-Za-z_]\w*)"
)
SYMBOL_SKIP = {"main", "init", "setUp", "tearDown", "self", "body", "run", "test", "data", "value", "result"}


# ---------------------------------------------------------------- shared helpers


def git(repo: Path, *args: str, check: bool = True) -> str:
    """Run git in repo; return stdout. Raises CalledProcessError on failure when check."""
    proc = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True)
    if check and proc.returncode != 0:
        raise subprocess.CalledProcessError(proc.returncode, proc.args, proc.stdout, proc.stderr)
    return proc.stdout


def toplevel(path: Path) -> Path | None:
    proc = subprocess.run(["git", "-C", str(path), "rev-parse", "--show-toplevel"], capture_output=True, text=True)
    return Path(proc.stdout.strip()) if proc.returncode == 0 else None


def die(msg: str, code: int = 2) -> None:
    print(f"afterburn: {msg}", file=sys.stderr)
    sys.exit(code)


# ---------------------------------------------------------------- transcript


@dataclass
class ToolCall:
    seq: int
    name: str
    input: dict[str, Any]
    is_error: bool = False
    result: str = ""
    result_ts: str | None = None


@dataclass
class Transcript:
    path: Path
    start_ts: str | None = None
    calls: list[ToolCall] = field(default_factory=list)
    prompts: list[tuple[int, str]] = field(default_factory=list)  # (seq, text) of real user prompts
    anchors: list[tuple[int, str]] = field(default_factory=list)  # (seq, "prompt"|"skill") afterburn invocations
    texts: list[tuple[int, str]] = field(default_factory=list)  # (seq, text) of assistant prose


BRIEF_CALL_RE = re.compile(r"(?:afterburn(?:\.py)?|\$\{?AB\}?)\s+brief\b")


def _last_bash_command(path: Path, tail_bytes: int = 2_000_000) -> str | None:
    """Command of the last main-thread Bash tool_use within the file's tail, or None."""
    with path.open("rb") as fh:
        size = fh.seek(0, 2)
        fh.seek(max(0, size - tail_bytes))
        lines = fh.read().decode("utf-8", errors="replace").splitlines()
    if size > tail_bytes:
        lines = lines[1:]  # first line is cut mid-record
    for line in reversed(lines):
        try:
            rec = json.loads(line)
        except json.JSONDecodeError:
            continue
        if rec.get("type") != "assistant" or rec.get("isSidechain"):
            continue
        content = rec.get("message", {}).get("content")
        for b in reversed(content if isinstance(content, list) else []):
            if isinstance(b, dict) and b.get("type") == "tool_use" and b.get("name") == "Bash":
                return str((b.get("input") or {}).get("command", ""))
    return None


def default_transcript(cwd: Path, wait_s: float = 3.0) -> Path:
    """The JSONL in ~/.claude/projects/<mangled cwd>/ whose last Bash call is this `brief` run.

    Newest-by-mtime alone picks the wrong session when two share a cwd. The in-flight Bash call
    identifies its own session, but Claude Code appends it 0-50 ms after the command starts, so
    poll for up to `wait_s`. With no match (brief run outside Claude Code), fall back to the
    newest file and say so on stderr.

    The project dir is keyed by the directory Claude Code was launched in, which is often an
    ancestor of the repo (launched in ~, working in ~/repo), so cwd and every parent are searched,
    plus any session file in any project written in the last 2 minutes.
    """
    root = Path.home() / ".claude" / "projects"
    dirs = [root / re.sub(r"[^A-Za-z0-9]", "-", str(d)) for d in (cwd, *cwd.parents)]
    proj = next((d for d in dirs if any(d.glob("*.jsonl"))), dirs[0])
    deadline = time.monotonic() + wait_s
    while True:
        files = sorted(proj.glob("*.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True)
        now = time.time()
        recent = [f for f in root.glob("*/*.jsonl") if now - f.stat().st_mtime < 120]
        for f in dict.fromkeys([*sorted(recent, key=lambda p: p.stat().st_mtime, reverse=True), *files]):
            cmd = _last_bash_command(f)
            if cmd and BRIEF_CALL_RE.search(cmd):
                return f
        if time.monotonic() >= deadline:
            break
        time.sleep(0.1)
    if not files:
        die(f"no transcript under {dirs[0]} or any parent's project dir; pass --transcript")
    print(f"warning: no transcript in {proj} has `afterburn brief` as its last Bash call; "
          f"using newest {files[0].name} — pass --transcript if that is the wrong session", file=sys.stderr)
    return files[0]


def _result_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(b.get("text", "") for b in content if isinstance(b, dict))
    return ""


def load_transcript(path: Path) -> Transcript:
    """Parse main-thread user/assistant records; sidechains (subagents) are excluded."""
    t = Transcript(path=path)
    by_id: dict[str, ToolCall] = {}
    seq = 0
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            rec = json.loads(line)
        except json.JSONDecodeError:
            continue
        if rec.get("type") not in ("user", "assistant") or rec.get("isSidechain"):
            continue
        t.start_ts = t.start_ts or rec.get("timestamp")
        content = rec.get("message", {}).get("content")
        blocks = [{"type": "text", "text": content}] if isinstance(content, str) else (content or [])
        has_result = any(b.get("type") == "tool_result" for b in blocks if isinstance(b, dict))
        for b in blocks:
            if not isinstance(b, dict):
                continue
            seq += 1
            kind = b.get("type")
            if kind == "tool_use":
                raw = b.get("input")
                call = ToolCall(seq, str(b.get("name", "?")), raw if isinstance(raw, dict) else {})
                by_id[b.get("id", "")] = call
                t.calls.append(call)
                if call.name == "Skill" and "afterburn" in str(call.input.get("skill", "")):
                    t.anchors.append((seq, "skill"))
            elif kind == "tool_result":
                call = by_id.get(b.get("tool_use_id", ""))
                if call:
                    call.is_error = bool(b.get("is_error"))
                    call.result = _result_text(b.get("content"))
                    call.result_ts = rec.get("timestamp")
            elif kind == "text" and b.get("text", "").strip():
                if rec["type"] == "assistant":
                    t.texts.append((seq, b["text"]))
                elif not has_result and not b["text"].lstrip().startswith("<system-reminder>"):
                    t.prompts.append((seq, b["text"]))
                    if re.search(r"(^|[\s/>])afterburn\b", b["text"]):
                        t.anchors.append((seq, "prompt"))
    return t


def done_claim(t: Transcript) -> str:
    """Assistant prose of the turn that declared done.

    Anchor = the latest afterburn invocation (user prompt or Skill tool call). A prompt anchor means
    the claim is the previous turn. A Skill anchor means the claim is the prose earlier in that same
    turn, falling back to the previous turn when the skill was called before any prose. No anchor
    (script run by hand): the previous completed turn.
    """
    def turn_text(lo: int, hi: int) -> str:
        return "\n\n".join(text for s, text in t.texts if lo < s < hi)

    def prompt_before(seq: int) -> int:
        earlier = [s for s, _ in t.prompts if s < seq]
        return earlier[-1] if earlier else 0

    if t.anchors:
        seq, kind = t.anchors[-1]
        if kind == "skill":
            same = turn_text(prompt_before(seq), seq)
            if same.strip():
                return same
            seq = prompt_before(seq)
        return turn_text(prompt_before(seq), seq)
    if len(t.prompts) >= 2:
        return turn_text(t.prompts[-2][0], t.prompts[-1][0])
    return turn_text(0, 10**12)


def claim_docket(claim: str) -> list[str]:
    # Bold markers glue to sentence ends (`check.** It`) and block the split.
    parts = re.split(r"(?<=[.!?])\s+|\n+", claim.replace("**", "").replace("__", ""))
    out = [p.strip(" -*") for p in parts if CLAIM_RE.search(p) and len(p.strip()) > 3]
    return out[:30]


def call_paths(c: ToolCall) -> list[str]:
    inp = c.input
    if c.name in ("Read", "Edit", "Write", "NotebookEdit", "MultiEdit"):
        return [str(inp.get("file_path") or inp.get("notebook_path") or "")]
    if c.name in ("Grep", "Glob"):
        return [str(inp.get("path", "")), str(inp.get("pattern", ""))]
    if c.name == "Bash":
        return [m.group(1) for m in PATH_RE.finditer(str(inp.get("command", "")))]
    return []


def edited_files(t: Transcript) -> list[tuple[int, str]]:
    return [(c.seq, str(c.input.get("file_path") or c.input.get("notebook_path")))
            for c in t.calls if c.name in ("Edit", "Write", "NotebookEdit", "MultiEdit") and not c.is_error]


def unread_citations(t: Transcript) -> list[str]:
    """Paths the assistant named in prose that no tool call ever opened, edited or passed to a shell."""
    raw = [p for c in t.calls for p in call_paths(c) if p]
    names = {Path(p).name for p in raw}
    fulls = {str(Path(p).expanduser()) for p in raw}
    cited: dict[str, None] = {}
    for _, text in t.texts:
        for m in PATH_RE.finditer(URL_RE.sub(" ", text)):
            token, ext, line = m.group(1), m.group(2), m.group(3)
            name = Path(token).name
            plausible = "/" in token or line or (ext.lower() in CODE_EXT and not name[:1].isupper())
            if "/" in token.lstrip("./~"):  # a path with a directory must match a touched path's tail
                opened = any(f.endswith(token.lstrip(".~")) for f in fulls)
            else:
                opened = name in names
            if plausible and ext.lower() in CODE_EXT | {"jsonl"} and not opened:
                cited[token + (f":{line}" if line else "")] = None
    return list(cited)


# ---------------------------------------------------------------- brief


def brief(args: argparse.Namespace) -> int:
    cwd = Path(args.repo or os.getcwd()).resolve()
    tpath = Path(args.transcript).expanduser() if args.transcript else default_transcript(cwd)
    t = load_transcript(tpath)
    out: dict[str, Any] = {"transcript": str(tpath), "session_start": t.start_ts}

    claim = done_claim(t)
    out["done_claim_docket"] = claim_docket(claim)
    out["done_claim_chars"] = len(claim)

    out["tool_errors"] = [
        {"seq": c.seq, "tool": c.name,
         "input": str(c.input.get("command") or c.input.get("file_path") or c.input)[:240],
         "error": c.result.strip()[:300]}
        for c in t.calls if c.is_error
    ]
    bash = [re.sub(r"\s+", " ", str(c.input.get("command", ""))).strip() for c in t.calls if c.name == "Bash"]
    out["repeated_commands"] = [{"count": n, "command": cmd[:240]} for cmd, n in Counter(bash).items() if n > 1]

    tests = [c for c in t.calls if c.name == "Bash" and TEST_RE.search(str(c.input.get("command", "")))]
    def outcome(c: ToolCall) -> str:
        if c.result_ts is None:
            return "IN-FLIGHT"  # started in the same call as brief, or still running: no outcome yet
        if c.result.startswith(DENIED_PREFIX):
            return "DENIED"
        if c.is_error:
            return "FAILED"
        return "FAILED (exit 0 — output shows failures; piped?)" if TEST_FAIL_RE.search(c.result) else "passed"

    tests = [c for c in tests if not c.result.startswith(DENIED_PREFIX)] + [c for c in tests if c.result.startswith(DENIED_PREFIX)]
    tests.sort(key=lambda c: c.seq)
    out["test_runs"] = [{"seq": c.seq, "outcome": outcome(c), "command": str(c.input["command"])[:240]} for c in tests]
    tests = [c for c in tests if outcome(c) not in ("DENIED", "IN-FLIGHT")]
    edits = edited_files(t)
    shell_writes = [c for c in t.calls if c.name == "Bash" and is_shell_write(str(c.input.get("command", "")))]
    last_test = tests[-1].seq if tests else -1
    out["edits_after_last_test"] = sorted({p for s, p in edits if s > last_test})
    out["shell_writes_after_last_test"] = [str(c.input["command"])[:240] for c in shell_writes if c.seq > last_test]
    out["no_test_ran"] = not tests
    out["files_edited"] = sorted({p for _, p in edits})
    out["cited_never_opened"] = unread_citations(t)

    root = toplevel(cwd)
    out["repo"] = str(root) if root else None
    if root:
        out.update(scope(root, t, args.base, out["files_edited"]))
        if tests:
            # Catches shell/heredoc edits the tool-call log cannot attribute.
            cutoff = datetime.fromisoformat(tests[-1].result_ts.replace("Z", "+00:00")).timestamp()
            late = [f for f in out["changed_vs_base"] + out["untracked"]
                    if (root / f).is_file() and (root / f).stat().st_mtime > cutoff and f not in out["foreign_dirty"]]
            out["modified_after_last_test_mtime"] = sorted(late)

    if args.json:
        print(json.dumps(out, indent=2))
    else:
        print_brief(out)
    return 0


def scope(root: Path, t: Transcript, base_arg: str | None, edited: list[str]) -> dict[str, Any]:
    res: dict[str, Any] = {"branch": git(root, "branch", "--show-current").strip()}
    if base_arg:
        base, how = git(root, "rev-parse", base_arg).strip(), f"--base {base_arg}"
    else:
        found = git(root, "rev-list", "-1", f"--before={t.start_ts}", "HEAD", check=False).strip() if t.start_ts else ""
        base, how = (found, f"last commit before session start {t.start_ts}") if found else (EMPTY_TREE, "empty tree (no commit predates session)")
    res["base"], res["base_source"] = base, how
    res["commits_since_base"] = git(root, "log", "--oneline", f"{base}..HEAD", check=False).splitlines() if base != EMPTY_TREE else git(root, "log", "--oneline").splitlines()

    changed = [l.split("\t")[-1] for l in git(root, "diff", "--name-status", base, check=False).splitlines() if l]
    untracked = git(root, "ls-files", "--others", "--exclude-standard").splitlines()
    res["changed_vs_base"], res["untracked"] = changed, untracked

    edited_rel: set[str] = set()
    outside: list[str] = []
    for p in edited:
        ap = Path(p).expanduser().resolve()
        try:
            edited_rel.add(str(ap.relative_to(root)))
        except ValueError:
            outside.append(str(ap))
    res["edited_outside_repo"] = sorted(set(outside))
    dirty = [l[3:].split(" -> ")[-1] for l in git(root, "status", "--porcelain").splitlines() if l]
    committed = set()
    if base != EMPTY_TREE:
        committed = set(git(root, "diff", "--name-only", base, "HEAD", check=False).splitlines())
    res["foreign_dirty"] = sorted(
        d for d in dirty
        if d.rstrip("/") not in edited_rel and d not in committed
        and not any(e.startswith(d.rstrip("/") + "/") for e in edited_rel)
    )

    diff = git(root, "diff", "-U0", base, "--", *changed, check=False) if changed else ""
    symbols: dict[str, None] = {}

    def keep(name: str) -> None:
        if len(name) >= 4 and name not in SYMBOL_SKIP and not name.startswith("test"):
            symbols[name] = None

    cur_file: list[str] = []
    cur_rel = ""
    hunks: dict[str, list[tuple[int, int]]] = {}
    for line in diff.splitlines():
        if line.startswith("+++ "):
            cur_rel = line[6:] if line.startswith("+++ b/") else ""
            post = root / cur_rel if cur_rel else None
            cur_file = post.read_text(errors="replace").splitlines() if post and post.is_file() else []
            continue
        hunk = re.match(r"^@@ -\S+ \+(\d+)(?:,(\d+))?", line)
        if hunk and cur_file:
            start, n = int(hunk.group(1)), int(hunk.group(2) or 1)
            hunks.setdefault(cur_rel, []).append((start, start + max(n, 1) - 1))
            # Body edits never show the def line; walk back to the enclosing definition(s).
            indent = 10**6
            for src in reversed(cur_file[: int(hunk.group(1))]):
                stripped = src.lstrip()
                width = len(src) - len(stripped)
                m = SYMBOL_RE.match("+" + src)
                if m and width < indent:
                    keep(m.group(1))
                    indent = width
                    if width == 0:
                        break
            continue
        m = SYMBOL_RE.match(line)
        if m:
            keep(m.group(1))
    callers: dict[str, list[str]] = {}
    excl = [f":(exclude){c}" for c in changed]
    for sym in list(symbols)[:30]:
        hits = git(root, "grep", "-n", "-w", "-I", sym, "--", ".", *excl, check=False).splitlines()
        if hits:
            callers[sym] = hits[:6] + ([f"... +{len(hits) - 6} more"] if len(hits) > 6 else [])
    res["changed_symbols"] = list(symbols)
    res["callers_outside_change_set"] = callers
    res["neighbours"] = neighbours(root, hunks)

    instr = {str(p.relative_to(root)) for p in root.glob("*.md") if p.name in ("CLAUDE.md", "AGENTS.md")}
    for c in changed:
        for parent in (root / c).parents:
            if parent == root or root not in parent.parents:
                break
            for name in ("CLAUDE.md", "AGENTS.md"):
                if (parent / name).exists():
                    instr.add(str((parent / name).relative_to(root)))
    res["instruction_files"] = sorted(instr)
    handoffs_touched = sorted(e for e in edited_rel | set(untracked) if re.search(r"(HANDOFF|AFTERBURN)[^/]*\.md$", e))
    res["record_destination"] = handoffs_touched[0] if handoffs_touched else "AFTERBURN.md (unless the repo CLAUDE.md names a handoff file)"
    return res


TEST_PATH_RE = re.compile(r"(^|/)(tests?/|test_)|_test\.|\.test\.|\.spec\.")


def neighbours(root: Path, hunks: dict[str, list[tuple[int, int]]]) -> list[str]:
    """Return the nearest untouched definition before and after each hunk, as
    "path:line  signature — first docstring/comment line". Callers cover who uses the change;
    this covers the existing design the change sits beside (acceptance run 2026-11-03 added a
    function directly above the truncating one and never read it). Test files are skipped."""
    out: dict[str, None] = {}
    for rel, spans in hunks.items():
        if TEST_PATH_RE.search(rel):
            continue
        lines = (root / rel).read_text(errors="replace").splitlines()
        starts = [i + 1 for i, src in enumerate(lines) if SYMBOL_RE.match("+" + src)]
        defs = [(s, (starts[k + 1] - 1) if k + 1 < len(starts) else len(lines)) for k, s in enumerate(starts)]
        untouched = [d for d in defs if not any(a <= d[1] and b >= d[0] for a, b in spans)]
        for a, b in spans:
            before = [d for d in untouched if d[1] < a][-1:]
            after = [d for d in untouched if d[0] > b][:1]
            for s, _ in before + after:
                note = next((x.strip() for x in lines[s:s + 3] if x.strip()), "")
                doc = f" — {note[:100]}" if note.startswith(('"""', "'''", "#", "//", "/*", "*")) else ""
                out[f"{rel}:{s}  {lines[s - 1].strip()[:100]}{doc}"] = None
    return list(out)[:20]


def print_brief(o: dict[str, Any]) -> None:
    def sec(title: str, items: Any, empty: str = "none") -> None:
        print(f"\n## {title}")
        if not items:
            print(f"  {empty}")
        elif isinstance(items, dict):
            for k, v in items.items():
                print(f"  {k}:")
                for x in v:
                    print(f"      {x}")
        else:
            for x in items:
                print(f"  - {json.dumps(x) if isinstance(x, dict) else x}")

    print(f"transcript: {o['transcript']}\nsession start: {o['session_start']}")
    if o.get("repo"):
        print(f"repo: {o['repo']}  branch: {o['branch']}\nbase: {o['base']}  ({o['base_source']})")
    else:
        print("repo: not a git repository — scope from transcript only")
    sec(f"Done-claim docket (Phase 0) — {o['done_claim_chars']} chars of claim prose", o["done_claim_docket"],
        "no claim sentences found — quote the done message by hand")
    sec("Tool errors (each is a Phase 1 'that's weird' candidate until explained)", o["tool_errors"])
    sec("Repeated commands (retries = something did not behave)", o["repeated_commands"])
    sec("Test runs (outcome read from output, not just exit code)", o["test_runs"], "NO TEST COMMAND RAN THIS SESSION")
    sec("Files edited after the last test run (unverified by tests)", o["edits_after_last_test"])
    sec("Shell writes after the last test run", o["shell_writes_after_last_test"])
    sec("Paths cited in prose but never opened/edited/passed to a shell", o["cited_never_opened"])
    if o.get("repo"):
        sec("Commits since base", o["commits_since_base"])
        sec("Changed vs base (working tree)", o["changed_vs_base"])
        sec("Untracked", o["untracked"])
        sec("Edited outside this repo (verify separately)", o["edited_outside_repo"])
        sec("FOREIGN dirty files — not edited this session; never stage", o["foreign_dirty"])
        sec("Callers of changed symbols outside the change set (blast radius)", o["callers_outside_change_set"])
        sec("Untouched neighbours of each hunk (existing design the change sits beside; read each)", o["neighbours"])
        sec("Instruction files governing the change", o["instruction_files"])
        if "modified_after_last_test_mtime" in o:
            sec("Repo files modified after the last test (by mtime; includes shell edits)", o["modified_after_last_test_mtime"])
        print(f"\nrecord destination: {o['record_destination']}")


# ---------------------------------------------------------------- revert-check


def _purge_bytecode(wt: Path) -> None:
    """Stale .pyc defeats the revert arm: checkout restores a same-size file within the same mtime
    second, so CPython's (mtime, size) validation reuses arm A's bytecode. os.walk does not follow
    symlinks, so linked .venv/node_modules are untouched."""
    for dirpath, dirnames, _ in os.walk(wt):
        if "__pycache__" in dirnames:
            shutil.rmtree(Path(dirpath) / "__pycache__")
            dirnames.remove("__pycache__")


def _run(cmd: str, cwd: Path, timeout: int) -> tuple[bool, str]:
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
    try:
        p = subprocess.run(cmd, shell=True, cwd=cwd, env=env, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return False, f"TIMEOUT after {timeout}s"
    return p.returncode == 0, (p.stdout + p.stderr)[-1500:]


TESTPATH_RE = re.compile(r"(^|/)(tests?|__tests__|spec)/|(^|/)test_[^/]*$|_test\.\w+$|\.(test|spec)\.\w+$|Tests?\.swift$")


def revert_check(args: argparse.Namespace) -> int:
    found = toplevel(Path(args.repo or os.getcwd()).resolve())
    if found is None:
        die("not a git repository")
        return 2
    root: Path = found
    base = git(root, "rev-parse", args.base).strip()
    changed = [
        l.split("\t")[-1] for l in git(root, "diff", "--name-status", base).splitlines() if l
    ] + git(root, "ls-files", "--others", "--exclude-standard").splitlines()

    def under(p: str, roots: list[str]) -> bool:
        return any(p == r or p.startswith(r.rstrip("/") + "/") for r in roots)

    def norm(p: str) -> str:
        """The repo-relative spelling git prints: `./x`, `x/` and an absolute path under the repo all
        become `x`. Without this a `--keep ./tests` matches nothing and the test is silently reverted."""
        q = Path(p).expanduser()
        if q.is_absolute():
            try:
                q = q.resolve().relative_to(root.resolve())
            except ValueError:
                return p
        return os.path.normpath(str(q))

    # --keep: changed paths held at their working-tree state in BOTH arms. A test written this
    # session must be kept, or arm B loses it with the revert and passes on the old tests alone.
    keep = [norm(k) for k in args.keep]
    for k, raw in zip(keep, args.keep):
        if not any(under(p, [k]) for p in changed):
            die(f"--keep {raw} matches no changed path, so nothing would be held for it. Changed vs base: {', '.join(changed[:12]) or 'none'}")
    kept = [p for p in dict.fromkeys(changed) if p and under(p, keep)]
    # Positional paths select changed FILES. Left as a directory, `pkg` is skipped by arm A's file copy
    # and checked out whole in arm B, which restores a kept test under it to base.
    wanted = [norm(a) for a in args.paths]
    for w, raw in zip(wanted, args.paths):
        if not any(under(p, [w]) for p in changed):
            die(f"path {raw} matches no changed path, so reverting it proves nothing. Changed vs base: {', '.join(changed[:12]) or 'none'}")
    paths = [p for p in dict.fromkeys(changed) if p and (not wanted or under(p, wanted)) and not under(p, keep)]
    if not paths:
        die("no changed paths vs base; nothing to revert")
    for p in paths + kept:
        if under(p, [norm(l) for l in args.link]):
            die(f"changed path {p} lies under linked dir; copying into the worktree would write into the real repo")

    holder = Path(tempfile.mkdtemp(prefix="afterburn-revert-"))
    wt = holder / "wt"
    git(root, "worktree", "add", "--detach", "-q", str(wt), "HEAD")
    try:
        for l in args.link:
            src, dst = root / l, wt / l
            if src.exists() and not dst.exists():
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.symlink_to(src)
        for p in paths + kept:  # arm A: exact working-tree state of the changed paths
            src, dst = root / p, wt / p
            if src.is_file():
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dst)
            elif dst.exists() and not src.exists():
                dst.unlink()
        _purge_bytecode(wt)
        with_ok, with_out = _run(args.test, wt, args.timeout)
        for p in paths:  # arm B: those paths restored to base
            in_base = subprocess.run(["git", "-C", str(root), "cat-file", "-e", f"{base}:{p}"], capture_output=True).returncode == 0
            if in_base:
                git(wt, "checkout", "-q", base, "--", p)
            elif (wt / p).exists():
                (wt / p).unlink()
        _purge_bytecode(wt)
        rev_ok, rev_out = _run(args.test, wt, args.timeout)
    finally:
        subprocess.run(["git", "-C", str(root), "worktree", "remove", "--force", str(wt)], capture_output=True)
        subprocess.run(["git", "-C", str(root), "worktree", "prune"], capture_output=True)
        shutil.rmtree(holder, ignore_errors=True)

    print(f"base {base[:12]}  paths {len(paths)}: {', '.join(paths[:12])}{' ...' if len(paths) > 12 else ''}")
    if kept:
        print(f"kept in both arms {len(kept)}: {', '.join(kept[:12])}{' ...' if len(kept) > 12 else ''}")
    print(f"arm A (with change):     {'PASS' if with_ok else 'FAIL'}")
    print(f"arm B (reverted to base): {'PASS' if rev_ok else 'FAIL'}")
    if not with_ok:
        print("VERDICT: INCONCLUSIVE — suite fails with the change in a clean worktree (env-dependent, or broken). Tail:")
        print(with_out)
        return 4
    # Reverting a test with the source corrupts both verdicts: a discovering runner passes arm B on
    # the old tests alone (false DOES_NOT_COVER), a command that names the new test file fails arm B
    # on the missing file (false COVERS).
    testish = [p for p in paths if TESTPATH_RE.search(p)]
    note = (f"note: {len(testish)} reverted path(s) look like tests ({', '.join(testish[:4])}). Arm B ran without the "
            "tests this change added or edited, so this verdict is about the missing tests, not the change. "
            "Re-run with --keep <those paths>.") if testish else ""
    if rev_ok:
        print("VERDICT: DOES_NOT_COVER — tests pass with the change reverted; 'tests pass' proves nothing about it.")
        if note:
            print(note)
        return 3
    print("VERDICT: COVERS — tests fail without the change. Arm B tail:")
    print(rev_out[-600:])
    if note:
        print(note)
    return 0


# ---------------------------------------------------------------- lint

SECTIONS = ["Scope", "Task", "Interpretations", "Done-claim audit", "Fixed now", "Open — HIGH premium", "Open — LOW premium",
            "Dumped context", "Searched", "Next most likely failure"]
BANNED = ["looks good", "should work", "minor", "nit", "consider", "might want to", "in the future we could",
          "probably fine", "seems to"]
HEDGES = ["seems", "appears", "should", "likely", "probably"]
REF_RE = re.compile(r"((?:~|/|\.{1,2}/)?[\w.-]+(?:/[\w.-]+)*\.[A-Za-z][A-Za-z0-9]{0,8}):(\d+)")


def parse_entry(text: str) -> tuple[str, dict[str, list[str]], dict[str, str]]:
    idx = [m.start() for m in re.finditer(r"^### AFTERBURN ", text, re.M)]
    if not idx:
        die("no '### AFTERBURN ' entry found", 1)
    entry = text[idx[-1]:]
    bullets: dict[str, list[str]] = {}
    inline: dict[str, str] = {}
    cur = None
    for line in entry.splitlines()[1:]:
        m = re.match(r"^\*\*(.+?):\*\*\s*(.*)$", line)
        if m:
            cur = m.group(1).strip()
            inline[cur] = m.group(2).strip()
            bullets[cur] = []
        elif cur and line.lstrip().startswith("- "):
            bullets[cur].append(line.strip()[2:].strip())
    return entry, bullets, inline


def _real(items: list[str]) -> list[str]:
    return [i for i in items if i.lower().strip(" .") not in ("none", "n/a", "")]


SWING_NEEDS = {
    "LANDED": ("class", "number", "branch", "reviewer", "merge"),
    "DEAD": ("class", "number", "branch", "cause of death"),
    "BLOCKED": ("class", "blocked by"),
}
SWING_HEAD_RE = re.compile(r"^(LANDED|DEAD|BLOCKED|PENDING|none)\b\s*[—-]\s*(\S.*)$")
SWING_BRANCH_RE = re.compile(r"(afterburn/swing-[\w./-]*\w)\s*@\s*([0-9a-f]{7,40})\b")
SWING_ARMS_RE = re.compile(r"\bbase\s+(\S.*?)\s*(?:→|->)\s*swing\s+(\S.*)$")
VALUE_RE = re.compile(r"-?\d+(?:[.,]\d+)*")


def _value(arm: str) -> float | None:
    """The measured value of one arm: its first number. `12 (no change)` and `12` are the same value."""
    m = VALUE_RE.search(arm)
    return float(m.group(0).replace(",", "")) if m else None


def lint_swing(bullets: dict[str, list[str]], inline: dict[str, str], root: Path, pre_swing: bool) -> tuple[list[str], str]:
    """(violations, scoreboard line) for the **Swing:** section.

    The verdict is checked against git, not taken on trust: the named branch must exist in `root`
    and its tip must be the recorded sha. A LANDED number must show two different arms.
    """
    head = SWING_HEAD_RE.match(inline.get("Swing", ""))
    if "Swing" not in bullets or (head and head.group(1) == "PENDING"):
        if pre_swing:
            return [], "swing: PENDING — pre-swing lint, not a closing scoreboard"
        return ["**Swing:** is missing or PENDING — take the swing (Phase 5), or record 'none' with the candidate you rejected"], ""
    if not head:
        return [f"**Swing:** needs 'LANDED|DEAD|BLOCKED|none — <the move>': {inline.get('Swing', '')[:90]}"], ""
    verdict, move = head.group(1), head.group(2)
    fields: dict[str, str] = {}
    for b in bullets["Swing"]:
        key, sep, val = b.partition(":")
        if sep:
            fields[key.strip().lower()] = val.strip()
    if verdict == "none":
        ok = fields.get("rejected") or fields.get("skipped")
        return ([] if ok else ["Swing 'none' needs '- rejected: <candidate> — <why>' or '- skipped: <reason>'"]), f"swing: none — {move[:80]}"

    errs = [f"Swing {verdict} lacks '- {k}: …'" for k in SWING_NEEDS[verdict] if not fields.get(k)]
    number = fields.get("number", "")
    if number:
        arms = SWING_ARMS_RE.search(number)
        if "`" not in number or not arms:
            errs.append("Swing number needs its command in backticks and both arms: `<command>` — base <n> → swing <n>")
        else:
            a, b = _value(arm_a := arms.group(1).strip()), _value(arm_b := arms.group(2).strip())
            if a is None or b is None:
                errs.append(f"Swing number needs a measured value in each arm, number first: base {arm_a} → swing {arm_b}")
            elif verdict == "LANDED" and a == b:
                errs.append(f"Swing LANDED but the measured value did not move (first number in each arm): base {arm_a} → swing {arm_b}")
    where = ""
    if fields.get("branch"):
        bm = SWING_BRANCH_RE.search(fields["branch"])
        if not bm:
            errs.append("Swing branch needs 'afterburn/swing-<slug> @ <sha>'")
        else:
            name, sha = bm.group(1), bm.group(2)
            where = f" {name} @ {sha}"
            tip = subprocess.run(["git", "-C", str(root), "rev-parse", "--verify", "--quiet", f"refs/heads/{name}"],
                                 capture_output=True, text=True).stdout.strip()
            if not tip:
                errs.append(f"Swing branch {name} does not exist in {root}")
            elif not tip.startswith(sha):
                errs.append(f"Swing branch {name} tip is {tip[:12]}, record says {sha}")
    return errs, f"swing: {verdict}{where} — {move[:80]}"


def lint(args: argparse.Namespace) -> int:
    rec = Path(args.record).expanduser().resolve()
    root = Path(args.repo).resolve() if args.repo else (toplevel(rec.parent) or rec.parent)
    entry, bullets, inline = parse_entry(rec.read_text(encoding="utf-8"))
    errs: list[str] = []

    for s in SECTIONS:
        if s not in bullets:
            errs.append(f"missing section **{s}:**")
    if "Searched" in bullets and not (_real(bullets["Searched"]) or inline.get("Searched")):
        errs.append("**Searched:** is empty — a clean bill without a search ledger is not accepted")
    if "Next most likely failure" in inline and not inline["Next most likely failure"] and not _real(bullets.get("Next most likely failure", [])):
        errs.append("**Next most likely failure:** is empty")

    if "Task" in inline and not inline["Task"] and not _real(bullets.get("Task", [])):
        errs.append("**Task:** is empty — restate the original task before auditing claims")
    readings = _real(bullets.get("Interpretations", []))
    if "Interpretations" in bullets and len(readings) < 3:
        errs.append(f"**Interpretations:** has {len(readings)} reading(s); 0a requires three")
    for r in readings:
        if not re.search(r"[—-]\s*assumes\b", r):
            errs.append(f"interpretation lacks '— assumes <critical assumption>': {r[:90]}")
    if readings and sum("[BUILT]" in r for r in readings) != 1:
        errs.append("exactly one interpretation must be tagged [BUILT]")
    gaps = [r for r in readings if "[GAP]" in r]

    audit = _real(bullets.get("Done-claim audit", []))
    if not audit:
        errs.append("Done-claim audit has no claims")
    weakened = falsec = 0
    for a in audit:
        m = re.search(r"→\s*(HELD|WEAKENED|FALSE)\b(.*)$", a)
        if not m:
            errs.append(f"audit line lacks '→ HELD|WEAKENED|FALSE': {a[:90]}")
            continue
        if not re.search(r"\(.{4,}\)", m.group(2)):
            errs.append(f"{m.group(1)} without parenthesised evidence/reason: {a[:90]}")
        elif m.group(1) == "HELD" and not re.search(r"\(.{4,}?\bcounter(?:-case)?:\s*\S.{3,}\)", m.group(2), re.I):
            errs.append(f"HELD without '(evidence; counter-case: strongest case — why it fails)': {a[:90]}")
        weakened += m.group(1) == "WEAKENED"
        falsec += m.group(1) == "FALSE"

    fixed = _real(bullets.get("Fixed now", []))
    sha = inline.get("Fixed now", "").split()[0] if inline.get("Fixed now") else ""
    if fixed and sha.lower() in ("", "none", "n/a"):
        errs.append("Fixed-now items listed but no commit sha")
    if sha and sha.lower() not in ("none", "n/a"):
        if subprocess.run(["git", "-C", str(root), "cat-file", "-e", f"{sha}^{{commit}}"], capture_output=True).returncode != 0:
            errs.append(f"Fixed-now sha {sha} is not a commit in {root}")

    high = _real(bullets.get("Open — HIGH premium", []))
    low = _real(bullets.get("Open — LOW premium", []))
    for h in high:
        if not re.match(r"^\[[A-Z]+\]", h):
            errs.append(f"HIGH item lacks leading [SEV]: {h[:90]}")
        if h.count("—") < 4:
            errs.append(f"HIGH item needs file:line — what — evidence — fix path — why: {h[:90]}")
    for l in low:
        if l.count("—") < 2:
            errs.append(f"LOW item needs file:line — what — fix: {l[:90]}")
    if gaps and not any("interpretation" in h.lower() for h in high):
        errs.append("[GAP] interpretation has no HIGH item naming the interpretation gap")
    for item in high + low:
        if not REF_RE.search(item):
            errs.append(f"open item without file:line: {item[:90]}")

    for m in REF_RE.finditer(entry):
        p, ln = m.group(1), int(m.group(2))
        fp = Path(p).expanduser()
        fp = fp if fp.is_absolute() else root / fp
        if not fp.is_file():
            errs.append(f"cited path does not exist: {p}:{ln}")
        else:
            n = sum(1 for _ in fp.open(encoding="utf-8", errors="replace"))
            if ln < 1 or ln > n:
                errs.append(f"cited line beyond EOF: {p}:{ln} (file has {n} lines)")

    # Quoted spans (the defendant's own words) and the template's section labels are not prose.
    scrub = re.sub(r"`[^`]*`|\"[^\"]*\"|“[^”]*”|^\*\*[^*]+:\*\*", " ", entry, flags=re.M)
    for line in scrub.splitlines():
        low_line = line.lower()
        for w in BANNED:
            if re.search(rf"\b{re.escape(w)}\b", low_line):
                errs.append(f"banned phrase '{w}': {line.strip()[:90]}")
        if "UNVERIFIED" not in line:
            for w in HEDGES:
                if re.search(rf"\b{w}\b", low_line):
                    errs.append(f"hedge '{w}' (verify it or tag UNVERIFIED): {line.strip()[:90]}")

    swing_errs, swing_line = lint_swing(bullets, inline, root, args.pre_swing)
    errs.extend(swing_errs)

    findings = len(fixed) + len(high) + len(low)
    if findings < 12:
        print(f"note: {findings} findings < 12 floor — the **Searched:** ledger must account for the shortfall", file=sys.stderr)
    for e in errs:
        print(f"LINT: {e}", file=sys.stderr)
    if errs:
        print(f"{len(errs)} violation(s); fix the record and re-run", file=sys.stderr)
        return 1
    print(f"claims: {len(audit)} audited / {weakened} weakened / {falsec} false")
    print(f"findings: {findings} | fixed: {len(fixed)} | open-high: {len(high)} | open-low: {len(low)}")
    print(swing_line)
    return 0


# ---------------------------------------------------------------- cli


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="afterburn")
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("brief", help="transcript + git evidence for Phases 0-2")
    b.add_argument("--transcript", help="session JSONL (default: newest for this cwd)")
    b.add_argument("--repo", help="repo path (default: cwd)")
    b.add_argument("--base", help="task base commit (default: last commit before session start)")
    b.add_argument("--json", action="store_true")
    r = sub.add_parser("revert-check", help="two-armed test coverage check in a throwaway worktree")
    r.add_argument("--base", required=True)
    r.add_argument("--test", required=True, help="test command, run via shell in the worktree root")
    r.add_argument("--repo")
    r.add_argument("--link", action="append", default=[], help="repo-relative dir to symlink in (e.g. .venv, node_modules)")
    r.add_argument("--timeout", type=int, default=600)
    r.add_argument("--keep", action="append", default=[],
                   help="changed path or dir held at its working-tree state in both arms (a test written this session)")
    r.add_argument("paths", nargs="*", help="paths to revert (default: all changed vs base + untracked)")
    l = sub.add_parser("lint", help="validate the last AFTERBURN entry and compute the scoreboard")
    l.add_argument("record")
    l.add_argument("--repo", help="root for resolving file:line refs and the swing branch (default: record's git toplevel)")
    l.add_argument("--pre-swing", action="store_true",
                   help="Phase 4 lint: accept a record with no **Swing:** verdict yet; the scoreboard says PENDING")
    a = ap.parse_args(argv)
    return {"brief": brief, "revert-check": revert_check, "lint": lint}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
