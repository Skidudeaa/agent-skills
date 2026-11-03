#!/usr/bin/env python3
"""Deterministic evidence ledger for coverage-honest engineering review."""

from __future__ import annotations

import argparse
import copy
from contextlib import contextmanager
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import time
from typing import Any, Iterable, Sequence

VERSION = "1.2.0"
SCHEMA_VERSION = "1.2.0"

REVIEW_MODES = {"review", "ambition"}
REVIEW_SCOPES = {"change", "repository", "release"}
VERDICTS = {"clear", "fix", "unproven"}
PATH_COVERAGE_STATUSES = {"full", "partial", "excluded", "not-supplied"}
PATH_REVIEW_STATUSES = {"unexamined", "verified", "finding", "gap", "excluded"}
VERIFICATION_METHODS = {"command", "static", "contract"}
OUTPUT_POLICIES = {"capture", "hash-only"}
EXCLUSION_KINDS = {"binary", "generated", "vendor", "sensitive"}
EDGE_RESULTS = {"matched", "mismatch", "unproven"}
SEVERITIES = {"blocker", "defect"}
ATTRIBUTIONS = {"introduced", "activated", "preexisting", "unknown"}
DISPOSITIONS = {"auto", "lean", "owner"}
PROOF_KINDS = {
    "reproduction",
    "contract",
    "mutant",
    "differential",
    "metamorphic",
    "lifecycle",
    "measurement",
    "counterfactual",
}

SENSITIVE_PATH_RE = re.compile(
    r"(?:^|/)(?:\.env(?:\..*)?|id_(?:rsa|dsa|ecdsa|ed25519)(?:\.pub)?|"
    r"credentials?(?:\.[^/]*)?|secrets?(?:\.[^/]*)?|[^/]+\.(?:pem|key|p12|pfx))$",
    re.IGNORECASE,
)
HUNK_RE = re.compile(
    rb"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@",
    re.MULTILINE,
)
ID_RE = re.compile(r"^[SCEQGFOR]-\d{3,}$")


class ReviewError(RuntimeError):
    """Raised for user-correctable review ledger errors."""


class ValidationError(ReviewError):
    """Raised when a ledger violates the deterministic contract."""

    def __init__(self, errors: Sequence[str]) -> None:
        self.errors = list(errors)
        super().__init__("ledger validation failed:\n" + "\n".join(f"- {e}" for e in errors))


def sha256_bytes(data: bytes) -> str:
    """Return a lowercase SHA-256 digest for bytes."""

    return hashlib.sha256(data).hexdigest()


def canonical_json_bytes(value: Any) -> bytes:
    """Serialize JSON deterministically for target fingerprints."""

    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")


def decode_path(raw: bytes) -> str:
    """Decode a Git path without losing undecodable bytes."""

    return os.fsdecode(raw)


def normalize_relative_path(raw: str) -> str:
    """Normalize and validate a repository-relative path."""

    path = raw.replace("\\", "/")
    candidate = Path(path)
    if candidate.is_absolute():
        raise ReviewError(f"path must be repository-relative: {raw}")
    parts = candidate.parts
    if not parts or any(part in {"", ".", ".."} for part in parts):
        raise ReviewError(f"invalid repository-relative path: {raw}")
    return "/".join(parts)


def run_git(
    repo: Path,
    args: Sequence[str],
    *,
    check: bool = True,
    input_bytes: bytes | None = None,
) -> subprocess.CompletedProcess[bytes]:
    """Run Git in a repository and surface exact failures."""

    process = subprocess.run(
        ["git", "-C", str(repo), *args],
        input=input_bytes,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    if check and process.returncode != 0:
        command = shlex.join(["git", "-C", str(repo), *args])
        stderr = process.stderr.decode("utf-8", errors="replace").strip()
        raise ReviewError(f"Git command failed ({process.returncode}): {command}\n{stderr}")
    return process


def resolve_repo(raw: str | None) -> Path:
    """Resolve a path to its Git repository root."""

    start = Path(raw or ".").expanduser().resolve()
    process = subprocess.run(
        ["git", "-C", str(start), "rev-parse", "--show-toplevel"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    if process.returncode != 0:
        stderr = process.stderr.decode("utf-8", errors="replace").strip()
        raise ReviewError(f"not inside a Git repository: {start}\n{stderr}")
    return Path(process.stdout.decode("utf-8", errors="strict").strip()).resolve()


def resolve_commit(repo: Path, ref: str) -> str:
    """Resolve a Git ref to an exact commit SHA."""

    process = run_git(repo, ["rev-parse", "--verify", f"{ref}^{{commit}}"])
    return process.stdout.decode("ascii").strip()


def merge_ranges(ranges: Iterable[Sequence[int]]) -> list[list[int]]:
    """Merge overlapping or adjacent inclusive line ranges."""

    normalized = sorted((int(start), int(end)) for start, end in ranges if int(end) >= int(start))
    merged: list[list[int]] = []
    for start, end in normalized:
        if not merged or start > merged[-1][1] + 1:
            merged.append([start, end])
        else:
            merged[-1][1] = max(merged[-1][1], end)
    return merged


def parse_hunk_ranges(diff: bytes) -> tuple[list[list[int]], list[list[int]]]:
    """Return new and old inclusive changed line ranges from a zero-context diff."""

    new_ranges: list[list[int]] = []
    old_ranges: list[list[int]] = []
    for match in HUNK_RE.finditer(diff):
        old_start = int(match.group(1))
        old_count = int(match.group(2) or b"1")
        new_start = int(match.group(3))
        new_count = int(match.group(4) or b"1")
        if old_count > 0:
            old_ranges.append([old_start, old_start + old_count - 1])
        if new_count > 0:
            new_ranges.append([new_start, new_start + new_count - 1])
    return merge_ranges(new_ranges), merge_ranges(old_ranges)


def path_kind(path: Path) -> tuple[bool, str]:
    """Return existence and a stable path kind."""

    if path.is_symlink():
        return True, "symlink"
    if path.is_file():
        return True, "file"
    if path.exists():
        return True, "other"
    return False, "missing"


def file_looks_binary(path: Path) -> bool:
    """Detect likely binary files by a bounded NUL probe."""

    if not path.is_file() or path.is_symlink():
        return False
    try:
        with path.open("rb") as handle:
            return b"\0" in handle.read(8192)
    except OSError as exc:
        raise ReviewError(f"cannot inspect {path}: {exc}") from exc


def git_name_set(repo: Path, args: Sequence[str]) -> set[str]:
    """Return repository-relative names emitted by a NUL-delimited Git command."""

    data = run_git(repo, list(args)).stdout
    return {decode_path(item) for item in data.split(b"\0") if item}


def parse_name_status(data: bytes) -> list[dict[str, str | None]]:
    """Parse `git diff --name-status -z` output, including renames and copies."""

    tokens = [token for token in data.split(b"\0") if token]
    entries: list[dict[str, str | None]] = []
    index = 0
    while index < len(tokens):
        status = tokens[index].decode("ascii", errors="replace")
        index += 1
        if status.startswith(("R", "C")):
            if index + 1 >= len(tokens):
                raise ReviewError("malformed Git name-status output for rename/copy")
            old_path = decode_path(tokens[index])
            new_path = decode_path(tokens[index + 1])
            index += 2
            entries.append({"status": status, "path": new_path, "base_path": old_path})
        else:
            if index >= len(tokens):
                raise ReviewError("malformed Git name-status output")
            path = decode_path(tokens[index])
            index += 1
            entries.append({"status": status, "path": path, "base_path": path})
    return entries


def untracked_manifest(repo: Path) -> list[dict[str, Any]]:
    """Hash all untracked non-ignored paths for exact target identity."""

    raw = run_git(repo, ["ls-files", "--others", "--exclude-standard", "-z"]).stdout
    paths = sorted(decode_path(item) for item in raw.split(b"\0") if item)
    manifest: list[dict[str, Any]] = []
    for relative in paths:
        absolute = repo / relative
        try:
            if absolute.is_symlink():
                target = os.readlink(absolute)
                manifest.append(
                    {
                        "path": relative,
                        "kind": "symlink",
                        "target": target,
                        "sha256": sha256_bytes(target.encode("utf-8", errors="surrogateescape")),
                    }
                )
            elif absolute.is_file():
                digest = hashlib.sha256()
                size = 0
                with absolute.open("rb") as handle:
                    for block in iter(lambda: handle.read(1024 * 1024), b""):
                        size += len(block)
                        digest.update(block)
                manifest.append(
                    {
                        "path": relative,
                        "kind": "file",
                        "size": size,
                        "sha256": digest.hexdigest(),
                    }
                )
            else:
                manifest.append({"path": relative, "kind": "other"})
        except OSError as exc:
            raise ReviewError(f"cannot hash untracked path {relative}: {exc}") from exc
    return manifest


def diff_line_ranges(
    repo: Path,
    merge_base_sha: str,
    path: str,
) -> tuple[list[list[int]], list[list[int]], bool]:
    """Capture final worktree-vs-base line ranges for one tracked path."""

    process = run_git(
        repo,
        [
            "diff",
            "--no-ext-diff",
            "--no-color",
            "--unified=0",
            "--find-renames",
            merge_base_sha,
            "--",
            path,
        ],
    )
    diff = process.stdout
    binary = b"GIT binary patch" in diff or b"Binary files " in diff
    new_ranges, old_ranges = parse_hunk_ranges(diff)
    return new_ranges, old_ranges, binary


def capture_target(repo: Path, base: str | None) -> dict[str, Any]:
    """Freeze the exact Git target, including dirty and untracked state."""

    head_sha = resolve_commit(repo, "HEAD")
    if base is None:
        base_ref: str | None = None
        base_sha = head_sha
        merge_base_sha = head_sha
    else:
        base_ref = base
        base_sha = resolve_commit(repo, base)
        merge_base_sha = resolve_commit(repo, run_git(repo, ["merge-base", head_sha, base_sha]).stdout.decode("ascii").strip())

    committed_diff = run_git(
        repo,
        ["diff", "--binary", "--no-ext-diff", f"{merge_base_sha}..{head_sha}"],
    ).stdout
    staged_diff = run_git(repo, ["diff", "--cached", "--binary", "--no-ext-diff"]).stdout
    unstaged_diff = run_git(repo, ["diff", "--binary", "--no-ext-diff"]).stdout
    manifest = untracked_manifest(repo)

    committed_names = git_name_set(
        repo,
        ["diff", "--name-only", "-z", f"{merge_base_sha}..{head_sha}"],
    )
    staged_names = git_name_set(repo, ["diff", "--cached", "--name-only", "-z"])
    unstaged_names = git_name_set(repo, ["diff", "--name-only", "-z"])
    untracked_names = {item["path"] for item in manifest}

    status_data = run_git(
        repo,
        ["diff", "--name-status", "-z", "--find-renames", merge_base_sha],
    ).stdout
    status_entries = parse_name_status(status_data)
    status_by_path = {str(item["path"]): item for item in status_entries}
    for relative in sorted(untracked_names):
        status_by_path.setdefault(
            relative,
            {"status": "A?", "path": relative, "base_path": None},
        )

    changed_paths: list[dict[str, Any]] = []
    for relative in sorted(status_by_path):
        entry = status_by_path[relative]
        absolute = repo / relative
        exists, kind = path_kind(absolute)
        sources: list[str] = []
        if relative in committed_names or str(entry.get("base_path")) in committed_names:
            sources.append("committed")
        if relative in staged_names or str(entry.get("base_path")) in staged_names:
            sources.append("staged")
        if relative in unstaged_names or str(entry.get("base_path")) in unstaged_names:
            sources.append("unstaged")
        if relative in untracked_names:
            sources.append("untracked")

        if relative in untracked_names:
            if absolute.is_symlink():
                line_count = 1
                binary = False
            elif absolute.is_file():
                data = absolute.read_bytes()
                binary = b"\0" in data[:8192]
                line_count = max(1, len(data.decode("utf-8", errors="replace").splitlines()))
            else:
                binary = False
                line_count = 1
            new_ranges = [[1, line_count]]
            old_ranges: list[list[int]] = []
        else:
            new_ranges, old_ranges, binary = diff_line_ranges(
                repo,
                merge_base_sha,
                relative,
            )
            if exists and file_looks_binary(absolute):
                binary = True

        changed_paths.append(
            {
                "path": relative,
                "base_path": entry.get("base_path"),
                "status": str(entry["status"]),
                "sources": sorted(set(sources)),
                "exists": exists,
                "kind": kind,
                "binary": binary,
                "new_line_ranges": new_ranges,
                "old_line_ranges": old_ranges,
            }
        )

    fingerprint_payload = {
        "head_sha": head_sha,
        "base_sha": base_sha,
        "merge_base_sha": merge_base_sha,
        "committed_diff_sha256": sha256_bytes(committed_diff),
        "staged_diff_sha256": sha256_bytes(staged_diff),
        "unstaged_diff_sha256": sha256_bytes(unstaged_diff),
        "untracked_manifest_sha256": sha256_bytes(canonical_json_bytes(manifest)),
    }
    fingerprint = sha256_bytes(canonical_json_bytes(fingerprint_payload))

    return {
        "repo_root": str(repo),
        "base_ref": base_ref,
        **fingerprint_payload,
        "fingerprint": fingerprint,
        "changed_paths": changed_paths,
        "untracked_manifest": manifest,
    }


def default_ledger_path(repo: Path, fingerprint: str, mode: str) -> Path:
    """Return a stable user-cache path outside the repository."""

    cache_root = Path(os.environ.get("XDG_CACHE_HOME", str(Path.home() / ".cache"))).expanduser()
    repo_name = re.sub(r"[^a-zA-Z0-9._-]+", "-", repo.name).strip("-") or "repo"
    repo_identity = sha256_bytes(str(repo).encode("utf-8"))[:10]
    filename = "review.json" if mode == "review" else "ambition.json"
    return cache_root / "fracture-review" / f"{repo_name}-{repo_identity}" / fingerprint[:16] / filename



def make_template(target: dict[str, Any], mode: str, scope: str) -> dict[str, Any]:
    """Create an empty target-bound ledger."""

    coverage = {
        "content_supplied": [],
        "commands_executed": [],
        "queries_executed": [],
        "contract_edges_examined": [],
        "changed_path_coverage": [
            {
                "path": item["path"],
                "status": "not-supplied",
                "source_refs": [],
                "reason": "",
                "exclusion_kind": None,
                "verification": None,
                "review_status": "unexamined",
            }
            for item in target["changed_paths"]
        ],
    }
    ledger: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "mode": mode,
        "scope": scope,
        "target": target,
        "coverage": coverage,
        "critical_gaps": [],
        "retractions": [],
    }
    if mode == "review":
        ledger["verdict"] = None
        ledger["findings"] = []
    else:
        ledger["opportunities"] = []
    return ledger



def write_json_atomic(path: Path, value: Any) -> None:
    """Write JSON atomically with owner-only permissions."""

    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp-{os.getpid()}")
    data = json.dumps(value, ensure_ascii=False, indent=2, sort_keys=False) + "\n"
    try:
        with temporary.open("w", encoding="utf-8") as handle:
            os.chmod(temporary, 0o600)
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
        os.chmod(path, 0o600)
        directory_fd = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
    finally:
        if temporary.exists():
            temporary.unlink()


def write_bytes_atomic(path: Path, data: bytes) -> None:
    """Write immutable evidence bytes atomically with owner-only permissions."""

    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp-{os.getpid()}")
    try:
        with temporary.open("wb") as handle:
            os.chmod(temporary, 0o600)
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
        os.chmod(path, 0o600)
    finally:
        if temporary.exists():
            temporary.unlink()


def artifact_dir_for_ledger(path: Path) -> Path:
    """Return the ledger-owned immutable evidence directory."""

    return path.parent / f"{path.stem}.artifacts"


def lock_path_for_ledger(path: Path) -> Path:
    """Return the sidecar advisory lock path."""

    return path.with_name(f".{path.name}.lock")


@contextmanager
def ledger_lock(path: Path, *, exclusive: bool) -> Iterable[None]:
    """Hold an advisory lock for one ledger transaction."""

    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(lock_path_for_ledger(path), os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(descriptor, fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH)
        yield
    finally:
        fcntl.flock(descriptor, fcntl.LOCK_UN)
        os.close(descriptor)


@contextmanager
def mutate_ledger(path: Path) -> Iterable[dict[str, Any]]:
    """Load, mutate, and atomically commit a ledger under an exclusive lock."""

    with ledger_lock(path, exclusive=True):
        ledger = load_json_object(path)
        yield ledger
        write_json_atomic(path, ledger)


def load_json_object(path: Path) -> dict[str, Any]:
    """Load a JSON object or raise a precise error."""

    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ReviewError(f"ledger not found: {path}") from exc
    except json.JSONDecodeError as exc:
        raise ReviewError(f"invalid JSON in {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise ReviewError(f"ledger root must be an object: {path}")
    return value


def ledger_path(raw: str) -> Path:
    """Resolve a ledger path."""

    return Path(raw).expanduser().resolve()


def target_changed_message(stored: dict[str, Any], current: dict[str, Any]) -> str:
    """Describe a stale target compactly."""

    return (
        "review target changed; reinitialize\n"
        f"stored={stored.get('fingerprint', '?')}\n"
        f"current={current.get('fingerprint', '?')}"
    )


def ensure_target_current(ledger: dict[str, Any], repo_override: str | None = None) -> Path:
    """Return the repository after proving the ledger target is current."""

    target = ledger.get("target")
    if not isinstance(target, dict):
        raise ReviewError("ledger.target must be an object")
    stored_root = target.get("repo_root")
    if not isinstance(stored_root, str):
        raise ReviewError("ledger.target.repo_root must be a string")
    repo = resolve_repo(repo_override or stored_root)
    if str(repo) != str(Path(stored_root).resolve()):
        raise ReviewError(f"ledger belongs to {stored_root}, not {repo}")
    base = target.get("base_sha") if target.get("base_ref") is not None else None
    current = capture_target(repo, str(base) if base is not None else None)
    if current["fingerprint"] != target.get("fingerprint"):
        raise ReviewError(target_changed_message(target, current))
    return repo


def invalidate_verdict(ledger: dict[str, Any]) -> None:
    """Clear a review verdict after any ledger mutation."""

    if ledger.get("mode") == "review":
        ledger["verdict"] = None


def next_id(items: Sequence[dict[str, Any]], prefix: str) -> str:
    """Return the next stable evidence or result ID."""

    highest = 0
    pattern = re.compile(rf"^{re.escape(prefix)}-(\d+)$")
    for item in items:
        identifier = item.get("id")
        if isinstance(identifier, str):
            match = pattern.match(identifier)
            if match:
                highest = max(highest, int(match.group(1)))
    return f"{prefix}-{highest + 1:03d}"


def source_bytes(repo: Path, relative: str, revision: str) -> bytes:
    """Read source bytes from the worktree or an exact Git revision."""

    if revision == "WORKTREE":
        absolute = repo / relative
        if absolute.is_symlink():
            return os.readlink(absolute).encode("utf-8", errors="surrogateescape") + b"\n"
        try:
            return absolute.read_bytes()
        except FileNotFoundError as exc:
            raise ReviewError(f"worktree path does not exist: {relative}") from exc
        except OSError as exc:
            raise ReviewError(f"cannot read {relative}: {exc}") from exc
    process = run_git(repo, ["show", f"{revision}:{relative}"], check=False)
    if process.returncode != 0:
        stderr = process.stderr.decode("utf-8", errors="replace").strip()
        raise ReviewError(f"cannot read {relative} at {revision[:12]}: {stderr}")
    return process.stdout


def line_span(data: bytes, start: int, end: int) -> tuple[bytes, int, int, int]:
    """Return an inclusive UTF-8-tolerant line span and actual bounds."""

    if start < 1 or end < start:
        raise ReviewError(f"invalid line range {start}-{end}")
    decoded = data.decode("utf-8", errors="replace")
    lines = decoded.splitlines(keepends=True)
    if not lines:
        lines = [""]
    line_count = len(lines)
    actual_start = min(start, line_count)
    actual_end = min(end, line_count)
    selected = "".join(lines[actual_start - 1 : actual_end]).encode("utf-8")
    return selected, actual_start, actual_end, line_count


def intervals_cover(required: Sequence[Sequence[int]], supplied: Sequence[Sequence[int]]) -> tuple[bool, bool]:
    """Return whether all and whether any required lines are covered."""

    merged_required = merge_ranges(required)
    merged_supplied = merge_ranges(supplied)
    if not merged_required:
        return bool(merged_supplied), bool(merged_supplied)
    any_overlap = False
    all_covered = True
    for req_start, req_end in merged_required:
        cursor = req_start
        for sup_start, sup_end in merged_supplied:
            if sup_end < cursor:
                continue
            if sup_start > cursor:
                break
            if sup_start <= cursor <= sup_end:
                any_overlap = True
                cursor = sup_end + 1
                if cursor > req_end:
                    break
        if cursor <= req_end:
            all_covered = False
            for sup_start, sup_end in merged_supplied:
                if max(req_start, sup_start) <= min(req_end, sup_end):
                    any_overlap = True
                    break
    return all_covered, any_overlap



def retracted_ids(ledger: dict[str, Any]) -> set[str]:
    """Return IDs hidden by append-only retraction events."""

    return {
        item["target_id"]
        for item in ledger.get("retractions", [])
        if isinstance(item, dict) and isinstance(item.get("target_id"), str)
    }


def active_items(ledger: dict[str, Any], key: str) -> list[dict[str, Any]]:
    """Return non-retracted objects from one top-level list."""

    hidden = retracted_ids(ledger)
    value = ledger.get(key, [])
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, dict) and item.get("id") not in hidden]


def active_coverage_items(ledger: dict[str, Any], key: str) -> list[dict[str, Any]]:
    """Return non-retracted evidence objects from coverage."""

    hidden = retracted_ids(ledger)
    coverage = ledger.get("coverage", {})
    value = coverage.get(key, []) if isinstance(coverage, dict) else []
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, dict) and item.get("id") not in hidden]


def changed_path_map(ledger: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Return frozen changed paths keyed by path."""

    target = ledger.get("target", {})
    value = target.get("changed_paths", []) if isinstance(target, dict) else []
    return {
        item["path"]: item
        for item in value
        if isinstance(item, dict) and isinstance(item.get("path"), str)
    }


def structural_only_path(target_item: dict[str, Any]) -> bool:
    """Return whether a rename/copy changed no file content."""

    status_text = str(target_item.get("status", ""))
    return (
        status_text.startswith(("R", "C"))
        and not target_item.get("new_line_ranges")
        and not target_item.get("old_line_ranges")
    )


def derive_verdict(ledger: dict[str, Any]) -> str:
    """Derive the only honest review verdict from active evidence state."""

    if active_items(ledger, "findings"):
        return "fix"
    if active_items(ledger, "critical_gaps"):
        return "unproven"
    recompute_path_coverage(ledger)
    path_entries = ledger.get("coverage", {}).get("changed_path_coverage", [])
    for item in path_entries:
        if not isinstance(item, dict):
            return "unproven"
        if item.get("status") not in {"full", "excluded"}:
            return "unproven"
        if item.get("review_status") not in {"verified", "excluded"}:
            return "unproven"
    return "clear"



def recompute_path_coverage(ledger: dict[str, Any]) -> None:
    """Derive capture and semantic-review status for every changed path."""

    target = ledger.get("target", {})
    coverage = ledger.get("coverage", {})
    changed = target.get("changed_paths", [])
    path_entries = coverage.get("changed_path_coverage", [])
    sources = active_coverage_items(ledger, "content_supplied")
    by_path = {item.get("path"): item for item in path_entries if isinstance(item, dict)}

    finding_paths = {
        relative
        for finding in active_items(ledger, "findings")
        for relative in finding.get("affected_paths", [])
        if isinstance(relative, str)
    }
    gap_paths = {
        relative
        for gap in active_items(ledger, "critical_gaps")
        for relative in gap.get("paths", [])
        if isinstance(relative, str)
    }

    for target_item in changed:
        path = target_item["path"]
        entry = by_path.get(path)
        if entry is None:
            entry = {
                "path": path,
                "status": "not-supplied",
                "source_refs": [],
                "reason": "",
                "exclusion_kind": None,
                "verification": None,
                "review_status": "unexamined",
            }
            path_entries.append(entry)
            by_path[path] = entry
        entry.setdefault("verification", None)
        entry.setdefault("review_status", "unexamined")
        if entry.get("status") == "excluded":
            entry["review_status"] = "excluded"
            continue

        relevant = [source for source in sources if source.get("covers_path") == path]
        entry["source_refs"] = [source["id"] for source in relevant]
        if structural_only_path(target_item):
            entry["status"] = "full"
            entry["reason"] = "rename/copy metadata has no content delta"
            entry["exclusion_kind"] = None
        else:
            if target_item.get("exists"):
                required = target_item.get("new_line_ranges", [])
                supplied = [
                    [int(source["line_start"]), int(source["line_end"])]
                    for source in relevant
                    if source.get("revision") == "WORKTREE"
                ]
            else:
                required = target_item.get("old_line_ranges", [])
                supplied = [
                    [int(source["line_start"]), int(source["line_end"])]
                    for source in relevant
                    if source.get("revision") != "WORKTREE"
                ]

            full, partial = intervals_cover(required, supplied)
            if full:
                entry["status"] = "full"
                entry["reason"] = ""
            elif partial:
                entry["status"] = "partial"
                entry["reason"] = "some changed line ranges are not supplied"
            else:
                entry["status"] = "not-supplied"
                entry["reason"] = ""
            entry["exclusion_kind"] = None

        if path in finding_paths:
            entry["review_status"] = "finding"
        elif path in gap_paths:
            entry["review_status"] = "gap"
        elif isinstance(entry.get("verification"), dict):
            entry["review_status"] = "verified"
        else:
            entry["review_status"] = "unexamined"



def add_source_span(
    ledger: dict[str, Any],
    repo: Path,
    *,
    ledger_file: Path,
    path: str,
    covers_path: str,
    revision: str,
    start: int,
    end: int,
) -> dict[str, Any]:
    """Capture one source span and persist its exact bytes as immutable evidence."""

    if SENSITIVE_PATH_RE.search(path):
        raise ReviewError(
            f"refusing source capture of sensitive-looking path: {path}; capture a sanitized consumer or exclude it"
        )
    data = source_bytes(repo, path, revision)
    if b"\0" in data[:8192]:
        raise ReviewError(
            f"binary content cannot be captured as source: {path}; use exclude-path or inspect its generator/consumer"
        )
    span, actual_start, actual_end, file_line_count = line_span(data, start, end)
    entries = ledger["coverage"]["content_supplied"]
    hidden = retracted_ids(ledger)
    duplicate = next(
        (
            item
            for item in entries
            if item.get("id") not in hidden
            and item.get("path") == path
            and item.get("covers_path") == covers_path
            and item.get("revision") == revision
            and item.get("line_start") == actual_start
            and item.get("line_end") == actual_end
        ),
        None,
    )
    if duplicate is not None:
        return duplicate
    identifier = next_id(entries, "S")
    artifact_path = artifact_dir_for_ledger(ledger_file) / f"{identifier}.source"
    write_bytes_atomic(artifact_path, span)
    source = {
        "id": identifier,
        "path": path,
        "covers_path": covers_path,
        "revision": revision,
        "line_start": actual_start,
        "line_end": actual_end,
        "file_line_count": file_line_count,
        "file_sha256": sha256_bytes(data),
        "content_sha256": sha256_bytes(span),
        "byte_count": len(span),
        "artifact_path": str(artifact_path),
        "artifact_sha256": sha256_bytes(span),
    }
    entries.append(source)
    recompute_path_coverage(ledger)
    invalidate_verdict(ledger)
    return source



def evidence_map(ledger: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Return all active source, command, query, and edge evidence by ID."""

    items: list[dict[str, Any]] = []
    for key in (
        "content_supplied",
        "commands_executed",
        "queries_executed",
        "contract_edges_examined",
    ):
        items.extend(active_coverage_items(ledger, key))
    return {str(item.get("id")): item for item in items if isinstance(item.get("id"), str)}


def validate_refs(refs: Sequence[str], ledger: dict[str, Any], context: str) -> None:
    """Require all references to point at recorded evidence."""

    known = evidence_map(ledger)
    unknown = [ref for ref in refs if ref not in known]
    if unknown:
        raise ReviewError(f"{context} references unknown evidence IDs: {', '.join(unknown)}")


def require_text(value: Any, path: str, errors: list[str]) -> str | None:
    """Validate a non-empty string."""

    if not isinstance(value, str) or not value.strip():
        errors.append(f"{path} must be a non-empty string")
        return None
    return value


def require_enum(value: Any, allowed: set[str], path: str, errors: list[str]) -> str | None:
    """Validate an enum string."""

    if not isinstance(value, str) or value not in allowed:
        errors.append(f"{path} must be one of {sorted(allowed)}; got {value!r}")
        return None
    return value


def require_list(value: Any, path: str, errors: list[str]) -> list[Any] | None:
    """Validate a list."""

    if not isinstance(value, list):
        errors.append(f"{path} must be an array")
        return None
    return value



def valid_sha256(value: Any) -> bool:
    """Return whether value is a lowercase SHA-256 digest."""

    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def validate_ref_array(
    refs: Any,
    *,
    known_refs: set[str],
    path: str,
    errors: list[str],
    nonempty: bool,
) -> list[str]:
    """Validate and return one evidence-reference array."""

    if not isinstance(refs, list) or not all(isinstance(ref, str) for ref in refs):
        errors.append(f"{path} must be a string array")
        return []
    if nonempty and not refs:
        errors.append(f"{path} must not be empty")
    if len(set(refs)) != len(refs):
        errors.append(f"{path} contains duplicate IDs")
    missing = sorted(set(refs) - known_refs)
    if missing:
        errors.append(f"{path} contains unknown or retracted IDs: {', '.join(missing)}")
    return refs


def validate_evidence_mix(
    refs: Sequence[str],
    *,
    evidence: dict[str, dict[str, Any]],
    required_prefixes: set[str],
    path: str,
    errors: list[str],
) -> None:
    """Require specific evidence classes in a reference set."""

    present = {ref.split("-", 1)[0] for ref in refs if ref in evidence}
    missing = sorted(required_prefixes - present)
    if missing:
        errors.append(f"{path} requires evidence types: {', '.join(missing)}")


def validate_file_artifact(
    raw_path: Any,
    expected_sha: Any,
    *,
    expected_root: Path | None,
    path: str,
    errors: list[str],
) -> None:
    """Verify a persisted evidence artifact without trusting its metadata."""

    if not isinstance(raw_path, str) or not raw_path:
        errors.append(f"{path}.path must be a non-empty string")
        return
    if not valid_sha256(expected_sha):
        errors.append(f"{path}.sha256 must be a SHA-256 digest")
        return
    artifact = Path(raw_path).expanduser().resolve()
    if expected_root is not None:
        try:
            artifact.relative_to(expected_root.resolve())
        except ValueError:
            errors.append(f"{path}.path escapes ledger artifact directory: {artifact}")
            return
    if not artifact.is_file():
        errors.append(f"{path}.path does not exist: {artifact}")
        return
    try:
        actual = sha256_bytes(artifact.read_bytes())
    except OSError as exc:
        errors.append(f"{path}.path cannot be read: {exc}")
        return
    if actual != expected_sha:
        errors.append(f"{path}.sha256 mismatch: expected {expected_sha}, found {actual}")


def validate_path_verification(
    verification: Any,
    *,
    relative: str,
    target_item: dict[str, Any],
    evidence: dict[str, dict[str, Any]],
    path: str,
    errors: list[str],
) -> None:
    """Validate the semantic admission price for a cleared changed path."""

    if not isinstance(verification, dict):
        errors.append(f"{path} must be an object")
        return
    unknown = sorted(set(verification) - {"method", "reason", "evidence_refs"})
    if unknown:
        errors.append(f"{path} has unknown keys: {', '.join(unknown)}")
    method = require_enum(verification.get("method"), VERIFICATION_METHODS, f"{path}.method", errors)
    require_text(verification.get("reason"), f"{path}.reason", errors)
    refs = validate_ref_array(
        verification.get("evidence_refs"),
        known_refs=set(evidence),
        path=f"{path}.evidence_refs",
        errors=errors,
        nonempty=True,
    )
    if not refs:
        return
    required = {"E"}
    if not structural_only_path(target_item):
        required.add("S")
    if method == "command":
        required.add("C")
    validate_evidence_mix(
        refs,
        evidence=evidence,
        required_prefixes=required,
        path=f"{path}.evidence_refs",
        errors=errors,
    )
    source_refs = [ref for ref in refs if ref.startswith("S-")]
    if source_refs and not any(evidence[ref].get("covers_path") == relative for ref in source_refs if ref in evidence):
        errors.append(f"{path}.evidence_refs has no source span covering {relative}")
    edge_refs = [ref for ref in refs if ref.startswith("E-") and ref in evidence]
    if edge_refs and not any(evidence[ref].get("result") == "matched" for ref in edge_refs):
        errors.append(f"{path}.evidence_refs needs at least one matched contract edge")
    if any(evidence[ref].get("result") == "mismatch" for ref in edge_refs):
        errors.append(f"{path}.evidence_refs cannot clear a path using a mismatched contract edge")



def validate_finding_payload(
    finding: dict[str, Any],
    *,
    scope: str,
    evidence: dict[str, dict[str, Any]],
    target_paths: set[str],
    path: str,
) -> list[str]:
    """Validate one finding and bind every proof claim to typed evidence."""

    errors: list[str] = []
    allowed_keys = {
        "id", "severity", "claim", "mechanism", "impact", "affected_paths",
        "evidence_refs", "proof", "attribution", "falsification",
        "minimal_correction", "disposition", "root_cause_key",
    }
    unknown_keys = sorted(set(finding) - allowed_keys)
    if unknown_keys:
        errors.append(f"{path} has unknown keys: {', '.join(unknown_keys)}")
    identifier = finding.get("id")
    if identifier is not None and (not isinstance(identifier, str) or not re.match(r"^F-\d{3,}$", identifier)):
        errors.append(f"{path}.id must match F-###")
    require_enum(finding.get("severity"), SEVERITIES, f"{path}.severity", errors)
    require_text(finding.get("claim"), f"{path}.claim", errors)
    require_text(finding.get("mechanism"), f"{path}.mechanism", errors)
    impact = finding.get("impact")
    if not isinstance(impact, dict):
        errors.append(f"{path}.impact must be an object")
    else:
        require_text(impact.get("kind"), f"{path}.impact.kind", errors)
        require_text(impact.get("condition"), f"{path}.impact.condition", errors)

    affected = finding.get("affected_paths")
    if not isinstance(affected, list) or not affected or not all(isinstance(item, str) for item in affected):
        errors.append(f"{path}.affected_paths must be a non-empty string array")
        affected_paths: list[str] = []
    else:
        affected_paths = affected
        unknown_paths = sorted(set(affected_paths) - target_paths)
        if unknown_paths:
            errors.append(f"{path}.affected_paths contains paths outside the frozen target: {', '.join(unknown_paths)}")

    refs = validate_ref_array(
        finding.get("evidence_refs"), known_refs=set(evidence),
        path=f"{path}.evidence_refs", errors=errors, nonempty=True,
    )
    if refs:
        validate_evidence_mix(
            refs, evidence=evidence, required_prefixes={"S", "E"},
            path=f"{path}.evidence_refs", errors=errors,
        )
        source_covered = {
            evidence[ref].get("covers_path")
            for ref in refs if ref.startswith("S-") and ref in evidence
        }
        uncovered = sorted(set(affected_paths) - source_covered)
        if uncovered:
            errors.append(f"{path}.evidence_refs lacks source coverage for: {', '.join(uncovered)}")

    proof = finding.get("proof")
    if not isinstance(proof, dict):
        errors.append(f"{path}.proof must be an object")
    else:
        allowed_proof_keys = {
            "kind", "prediction", "observed", "evidence_refs",
            "baseline_refs", "intervention_refs", "restoration_refs",
        }
        unknown = sorted(set(proof) - allowed_proof_keys)
        if unknown:
            errors.append(f"{path}.proof has unknown keys: {', '.join(unknown)}")
        kind = require_enum(proof.get("kind"), PROOF_KINDS, f"{path}.proof.kind", errors)
        require_text(proof.get("prediction"), f"{path}.proof.prediction", errors)
        require_text(proof.get("observed"), f"{path}.proof.observed", errors)
        proof_refs = validate_ref_array(
            proof.get("evidence_refs"), known_refs=set(evidence),
            path=f"{path}.proof.evidence_refs", errors=errors, nonempty=True,
        )
        if proof_refs and refs and not set(proof_refs).issubset(set(refs)):
            errors.append(f"{path}.proof.evidence_refs must be included in finding.evidence_refs")
        if kind == "contract":
            validate_evidence_mix(
                proof_refs, evidence=evidence, required_prefixes={"S", "E"},
                path=f"{path}.proof.evidence_refs", errors=errors,
            )
        elif kind == "counterfactual":
            baseline = validate_ref_array(
                proof.get("baseline_refs"), known_refs=set(evidence),
                path=f"{path}.proof.baseline_refs", errors=errors, nonempty=True,
            )
            intervention = validate_ref_array(
                proof.get("intervention_refs"), known_refs=set(evidence),
                path=f"{path}.proof.intervention_refs", errors=errors, nonempty=True,
            )
            restoration = validate_ref_array(
                proof.get("restoration_refs", []), known_refs=set(evidence),
                path=f"{path}.proof.restoration_refs", errors=errors, nonempty=False,
            )
            for label, group in (("baseline_refs", baseline), ("intervention_refs", intervention)):
                validate_evidence_mix(
                    group, evidence=evidence, required_prefixes={"C"},
                    path=f"{path}.proof.{label}", errors=errors,
                )
            if restoration:
                validate_evidence_mix(
                    restoration, evidence=evidence, required_prefixes={"C"},
                    path=f"{path}.proof.restoration_refs", errors=errors,
                )
            paired = set(baseline) | set(intervention) | set(restoration)
            if proof_refs and not paired.issubset(set(proof_refs)):
                errors.append(f"{path}.proof paired command refs must be included in proof.evidence_refs")
            if set(baseline) & set(intervention):
                errors.append(f"{path}.proof baseline_refs and intervention_refs must be distinct")
        elif kind is not None:
            validate_evidence_mix(
                proof_refs, evidence=evidence, required_prefixes={"C"},
                path=f"{path}.proof.evidence_refs", errors=errors,
            )

    attribution = require_enum(finding.get("attribution"), ATTRIBUTIONS, f"{path}.attribution", errors)
    if scope == "change" and attribution not in {None, "introduced", "activated"}:
        errors.append(f"{path}.attribution must be introduced or activated for change scope")

    falsification = finding.get("falsification")
    survived = False
    if not isinstance(falsification, list) or not falsification:
        errors.append(f"{path}.falsification must be a non-empty array")
    else:
        for index, attempt in enumerate(falsification):
            attempt_path = f"{path}.falsification[{index}]"
            if not isinstance(attempt, dict):
                errors.append(f"{attempt_path} must be an object")
                continue
            require_text(attempt.get("attempt"), f"{attempt_path}.attempt", errors)
            result = require_enum(attempt.get("result"), {"survived", "failed"}, f"{attempt_path}.result", errors)
            if result == "survived":
                survived = True
            attempt_refs = validate_ref_array(
                attempt.get("evidence_refs"), known_refs=set(evidence),
                path=f"{attempt_path}.evidence_refs", errors=errors, nonempty=True,
            )
            if attempt_refs and refs and not set(attempt_refs).issubset(set(refs)):
                errors.append(f"{attempt_path}.evidence_refs must be included in finding.evidence_refs")
    if not survived:
        errors.append(f"{path}.falsification must include a survived attempt")
    require_text(finding.get("minimal_correction"), f"{path}.minimal_correction", errors)
    require_enum(finding.get("disposition"), DISPOSITIONS, f"{path}.disposition", errors)
    require_text(finding.get("root_cause_key"), f"{path}.root_cause_key", errors)
    return errors



def validate_opportunity_payload(
    opportunity: dict[str, Any],
    *,
    evidence: dict[str, dict[str, Any]],
    path: str,
) -> list[str]:
    """Validate one ambition opportunity."""

    errors: list[str] = []
    allowed_keys = {"id", "proposal", "upside", "cost", "tradeoff", "evidence_refs"}
    unknown_keys = sorted(set(opportunity) - allowed_keys)
    if unknown_keys:
        errors.append(f"{path} has unknown keys: {', '.join(unknown_keys)}")
    identifier = opportunity.get("id")
    if identifier is not None and (not isinstance(identifier, str) or not re.match(r"^O-\d{3,}$", identifier)):
        errors.append(f"{path}.id must match O-###")
    for key in ("proposal", "upside", "cost", "tradeoff"):
        require_text(opportunity.get(key), f"{path}.{key}", errors)
    validate_ref_array(
        opportunity.get("evidence_refs"), known_refs=set(evidence),
        path=f"{path}.evidence_refs", errors=errors, nonempty=True,
    )
    return errors



def validate_ledger_object(
    ledger: dict[str, Any],
    *,
    check_current: bool,
    repo_override: str | None,
    ledger_file: Path | None = None,
) -> list[str]:
    """Return every deterministic ledger validation error."""

    errors: list[str] = []
    working = copy.deepcopy(ledger)
    try:
        recompute_path_coverage(working)
    except Exception as exc:
        errors.append(f"coverage recomputation failed: {exc}")

    if working.get("schema_version") != SCHEMA_VERSION:
        errors.append(f"schema_version must equal {SCHEMA_VERSION}; got {working.get('schema_version')!r}")
    mode = require_enum(working.get("mode"), REVIEW_MODES, "mode", errors)
    scope = require_enum(working.get("scope"), REVIEW_SCOPES, "scope", errors)

    target = working.get("target")
    if not isinstance(target, dict):
        errors.append("target must be an object")
        target = {}
    else:
        for key in (
            "repo_root", "head_sha", "base_sha", "merge_base_sha",
            "committed_diff_sha256", "staged_diff_sha256", "unstaged_diff_sha256",
            "untracked_manifest_sha256", "fingerprint",
        ):
            require_text(target.get(key), f"target.{key}", errors)
        if not isinstance(target.get("changed_paths"), list):
            errors.append("target.changed_paths must be an array")
        if not isinstance(target.get("untracked_manifest"), list):
            errors.append("target.untracked_manifest must be an array")

    if check_current and isinstance(target.get("repo_root"), str):
        try:
            ensure_target_current(working, repo_override)
        except ReviewError as exc:
            errors.append(str(exc).replace("\n", " | "))

    coverage = working.get("coverage")
    if not isinstance(coverage, dict):
        errors.append("coverage must be an object")
        coverage = {}

    all_ids: set[str] = set()
    evidence_items: list[dict[str, Any]] = []
    expected_prefix = {
        "content_supplied": "S", "commands_executed": "C",
        "queries_executed": "Q", "contract_edges_examined": "E",
    }
    artifact_root = artifact_dir_for_ledger(ledger_file) if ledger_file is not None else None
    for key, prefix in expected_prefix.items():
        items = coverage.get(key)
        if not isinstance(items, list):
            errors.append(f"coverage.{key} must be an array")
            continue
        for index, item in enumerate(items):
            item_path = f"coverage.{key}[{index}]"
            if not isinstance(item, dict):
                errors.append(f"{item_path} must be an object")
                continue
            identifier = item.get("id")
            if not isinstance(identifier, str) or not re.fullmatch(rf"{prefix}-\d{{3,}}", identifier):
                errors.append(f"{item_path}.id must match {prefix}-###")
            elif identifier in all_ids:
                errors.append(f"duplicate ledger ID: {identifier}")
            else:
                all_ids.add(identifier)
            evidence_items.append(item)
            if key == "content_supplied":
                require_text(item.get("path"), f"{item_path}.path", errors)
                require_text(item.get("covers_path"), f"{item_path}.covers_path", errors)
                require_text(item.get("revision"), f"{item_path}.revision", errors)
                for numeric in ("line_start", "line_end", "file_line_count", "byte_count"):
                    if not isinstance(item.get(numeric), int) or item[numeric] < 0:
                        errors.append(f"{item_path}.{numeric} must be a non-negative integer")
                for digest in ("file_sha256", "content_sha256", "artifact_sha256"):
                    if not valid_sha256(item.get(digest)):
                        errors.append(f"{item_path}.{digest} must be a SHA-256 digest")
                validate_file_artifact(
                    item.get("artifact_path"), item.get("artifact_sha256"),
                    expected_root=artifact_root, path=f"{item_path}.artifact", errors=errors,
                )
            elif key == "commands_executed":
                argv = item.get("argv")
                if not isinstance(argv, list) or not argv or not all(isinstance(arg, str) for arg in argv):
                    errors.append(f"{item_path}.argv must be a non-empty string array")
                require_text(item.get("cwd"), f"{item_path}.cwd", errors)
                if not isinstance(item.get("exit_code"), int):
                    errors.append(f"{item_path}.exit_code must be an integer")
                if item.get("expected_exit") is not None and not isinstance(item.get("expected_exit"), int):
                    errors.append(f"{item_path}.expected_exit must be null or integer")
                if not isinstance(item.get("duration_seconds"), (int, float)) or item["duration_seconds"] < 0:
                    errors.append(f"{item_path}.duration_seconds must be non-negative")
                if not isinstance(item.get("timed_out"), bool):
                    errors.append(f"{item_path}.timed_out must be boolean")
                for digest in ("stdout_sha256", "stderr_sha256", "output_sha256"):
                    if not valid_sha256(item.get(digest)):
                        errors.append(f"{item_path}.{digest} must be a SHA-256 digest")
                require_enum(item.get("output_policy"), OUTPUT_POLICIES, f"{item_path}.output_policy", errors)
                if item.get("target_fingerprint") != target.get("fingerprint"):
                    errors.append(f"{item_path}.target_fingerprint does not match ledger target")
                if item.get("output_policy") == "capture":
                    validate_file_artifact(
                        item.get("log_path"), item.get("log_sha256"),
                        expected_root=artifact_root, path=f"{item_path}.log", errors=errors,
                    )
                elif item.get("output_policy") == "hash-only":
                    if item.get("log_path") is not None or item.get("log_sha256") is not None:
                        errors.append(f"{item_path} hash-only output must not persist a log")
            elif key == "queries_executed":
                require_text(item.get("tool"), f"{item_path}.tool", errors)
                require_text(item.get("query"), f"{item_path}.query", errors)
                require_text(item.get("result"), f"{item_path}.result", errors)
            elif key == "contract_edges_examined":
                for field in ("producer", "consumer", "contract", "mechanism"):
                    require_text(item.get(field), f"{item_path}.{field}", errors)
                require_enum(item.get("result"), EDGE_RESULTS, f"{item_path}.result", errors)

    for key, prefix in (("critical_gaps", "G"), ("findings", "F"), ("opportunities", "O")):
        value = working.get(key)
        if value is None and key not in working:
            continue
        if not isinstance(value, list):
            errors.append(f"{key} must be an array")
            continue
        for index, item in enumerate(value):
            item_path = f"{key}[{index}]"
            if not isinstance(item, dict):
                errors.append(f"{item_path} must be an object")
                continue
            identifier = item.get("id")
            if not isinstance(identifier, str) or not re.fullmatch(rf"{prefix}-\d{{3,}}", identifier):
                errors.append(f"{item_path}.id must match {prefix}-###")
            elif identifier in all_ids:
                errors.append(f"duplicate ledger ID: {identifier}")
            else:
                all_ids.add(identifier)

    retractions = working.get("retractions")
    if not isinstance(retractions, list):
        errors.append("retractions must be an array")
        retractions = []
    retracted_targets: set[str] = set()
    seen_before_retractions = set(all_ids)
    for index, item in enumerate(retractions):
        item_path = f"retractions[{index}]"
        if not isinstance(item, dict):
            errors.append(f"{item_path} must be an object")
            continue
        identifier = item.get("id")
        if not isinstance(identifier, str) or not re.fullmatch(r"R-\d{3,}", identifier):
            errors.append(f"{item_path}.id must match R-###")
        elif identifier in all_ids:
            errors.append(f"duplicate ledger ID: {identifier}")
        else:
            all_ids.add(identifier)
        target_id = item.get("target_id")
        if not isinstance(target_id, str) or target_id not in seen_before_retractions:
            errors.append(f"{item_path}.target_id must reference a ledger item")
        elif target_id.startswith("R-"):
            errors.append(f"{item_path}.target_id cannot retract a retraction")
        elif target_id in retracted_targets:
            errors.append(f"{item_path}.target_id is already retracted: {target_id}")
        else:
            retracted_targets.add(target_id)
        require_text(item.get("reason"), f"{item_path}.reason", errors)
        require_text(item.get("created_at"), f"{item_path}.created_at", errors)

    active_evidence = evidence_map(working)
    active_ids = set(active_evidence)
    for item in evidence_items:
        if item.get("id") in retracted_targets:
            continue
        refs = validate_ref_array(
            item.get("evidence_refs", []), known_refs=active_ids,
            path=f"evidence item {item.get('id', '?')}.evidence_refs", errors=errors,
            nonempty=str(item.get("id", "")).startswith("E-"),
        )
        if str(item.get("id", "")).startswith("E-") and refs:
            validate_evidence_mix(
                refs, evidence=active_evidence, required_prefixes={"S"},
                path=f"evidence item {item.get('id')}.evidence_refs", errors=errors,
            )
            if len(set(refs)) < 2:
                errors.append(f"evidence item {item.get('id')}.evidence_refs needs at least two independent anchors")

    target_by_path = changed_path_map(working)
    target_paths = set(target_by_path)
    path_coverage = coverage.get("changed_path_coverage")
    if not isinstance(path_coverage, list):
        errors.append("coverage.changed_path_coverage must be an array")
        path_coverage = []
    coverage_paths: set[str] = set()
    not_supplied: list[str] = []
    partial: list[str] = []
    for index, item in enumerate(path_coverage):
        item_path = f"coverage.changed_path_coverage[{index}]"
        if not isinstance(item, dict):
            errors.append(f"{item_path} must be an object")
            continue
        relative = require_text(item.get("path"), f"{item_path}.path", errors)
        if relative:
            if relative in coverage_paths:
                errors.append(f"duplicate changed-path coverage entry: {relative}")
            coverage_paths.add(relative)
        capture_status = require_enum(item.get("status"), PATH_COVERAGE_STATUSES, f"{item_path}.status", errors)
        review_status = require_enum(item.get("review_status"), PATH_REVIEW_STATUSES, f"{item_path}.review_status", errors)
        validate_ref_array(
            item.get("source_refs"), known_refs=active_ids,
            path=f"{item_path}.source_refs", errors=errors, nonempty=False,
        )
        if capture_status == "excluded":
            require_enum(item.get("exclusion_kind"), EXCLUSION_KINDS, f"{item_path}.exclusion_kind", errors)
            require_text(item.get("reason"), f"{item_path}.reason", errors)
            exclusion_refs = validate_ref_array(
                item.get("source_refs"), known_refs=active_ids,
                path=f"{item_path}.source_refs", errors=errors, nonempty=True,
            )
            validate_evidence_mix(
                exclusion_refs, evidence=active_evidence, required_prefixes={"E"},
                path=f"{item_path}.source_refs", errors=errors,
            )
            edge_refs = [ref for ref in exclusion_refs if ref.startswith("E-") and ref in active_evidence]
            if edge_refs and not any(active_evidence[ref].get("result") == "matched" for ref in edge_refs):
                errors.append(f"{item_path}.source_refs needs a matched consumer/generator contract edge")
            if review_status != "excluded":
                errors.append(f"{item_path}.review_status must be excluded")
        else:
            if item.get("exclusion_kind") is not None:
                errors.append(f"{item_path}.exclusion_kind must be null unless excluded")
            verification = item.get("verification")
            if verification is not None and isinstance(relative, str) and relative in target_by_path:
                validate_path_verification(
                    verification, relative=relative, target_item=target_by_path[relative],
                    evidence=active_evidence, path=f"{item_path}.verification", errors=errors,
                )
            if review_status == "verified" and verification is None:
                errors.append(f"{item_path}.review_status verified requires verification evidence")
        if capture_status == "not-supplied" and relative:
            not_supplied.append(relative)
        if capture_status == "partial" and relative:
            partial.append(relative)

    missing_path_entries = sorted(target_paths - coverage_paths)
    extra_path_entries = sorted(coverage_paths - target_paths)
    if missing_path_entries:
        errors.append(f"missing changed-path coverage entries: {', '.join(missing_path_entries)}")
    if extra_path_entries:
        errors.append(f"coverage contains paths outside target: {', '.join(extra_path_entries)}")

    gap_items = active_items(working, "critical_gaps")
    for index, gap in enumerate(gap_items):
        item_path = f"critical_gaps[{index}]"
        for field in ("surface", "reason", "consequence", "next_check"):
            require_text(gap.get(field), f"{item_path}.{field}", errors)
        paths = gap.get("paths")
        if not isinstance(paths, list) or not paths or not all(isinstance(item, str) for item in paths):
            errors.append(f"{item_path}.paths must be a non-empty string array")
        else:
            unknown = sorted(set(paths) - target_paths)
            if unknown:
                errors.append(f"{item_path}.paths contains paths outside target: {', '.join(unknown)}")
        validate_ref_array(
            gap.get("evidence_refs", []), known_refs=active_ids,
            path=f"{item_path}.evidence_refs", errors=errors, nonempty=False,
        )

    if not any(active_coverage_items(working, key) for key in expected_prefix):
        errors.append("ledger has no active recorded evidence")
    if not_supplied:
        errors.append("final ledger cannot leave changed paths not supplied: " + ", ".join(not_supplied))
    if partial and not gap_items:
        errors.append("partial changed-path capture requires a critical gap: " + ", ".join(partial))

    if mode == "review":
        finding_items = active_items(working, "findings")
        root_causes: set[str] = set()
        for index, finding in enumerate(finding_items):
            item_path = f"findings[{index}]"
            errors.extend(validate_finding_payload(
                finding, scope=scope or "change", evidence=active_evidence,
                target_paths=target_paths, path=item_path,
            ))
            root = finding.get("root_cause_key")
            if isinstance(root, str):
                if root in root_causes:
                    errors.append(f"duplicate finding root_cause_key: {root}")
                root_causes.add(root)
        verdict = require_enum(working.get("verdict"), VERDICTS, "verdict", errors)
        expected_verdict = derive_verdict(working)
        if verdict is not None and verdict != expected_verdict:
            errors.append(f"verdict must be {expected_verdict} for current evidence state")
        if verdict == "clear":
            for item in path_coverage:
                if not isinstance(item, dict):
                    continue
                if item.get("status") not in {"full", "excluded"} or item.get("review_status") not in {"verified", "excluded"}:
                    errors.append(f"clear verdict cannot include unresolved path: {item.get('path')}")
    elif mode == "ambition":
        if "verdict" in working:
            errors.append("ambition ledger must not contain verdict")
        if "findings" in working:
            errors.append("ambition ledger must not contain findings")
        for index, opportunity in enumerate(active_items(working, "opportunities")):
            errors.extend(validate_opportunity_payload(
                opportunity, evidence=active_evidence, path=f"opportunities[{index}]",
            ))

    for target_id in retracted_targets:
        users = referrers(working, target_id, include_retracted=False)
        if users:
            errors.append(f"retracted ID {target_id} is still referenced by: {', '.join(users)}")

    return errors



def validate_ledger(
    path: Path,
    *,
    check_current: bool = True,
    repo_override: str | None = None,
) -> dict[str, Any]:
    """Load and validate a ledger, raising all deterministic errors."""

    with ledger_lock(path, exclusive=False):
        ledger = load_json_object(path)
        errors = validate_ledger_object(
            ledger, check_current=check_current, repo_override=repo_override,
            ledger_file=path,
        )
    if errors:
        raise ValidationError(errors)
    return ledger


def read_payload(raw: str) -> dict[str, Any]:
    """Read one JSON object from a file or stdin."""

    try:
        if raw == "-":
            value = json.load(sys.stdin)
        else:
            value = json.loads(Path(raw).expanduser().read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ReviewError(f"cannot read JSON payload {raw}: {exc}") from exc
    if not isinstance(value, dict):
        raise ReviewError("payload must be one JSON object")
    return value



def command_init(args: argparse.Namespace) -> int:
    """Freeze a target and create a new ledger."""

    repo = resolve_repo(args.repo)
    target = capture_target(repo, args.base)
    output = Path(args.out).expanduser().resolve() if args.out else default_ledger_path(repo, target["fingerprint"], args.mode)
    if output.is_relative_to(repo):
        raise ReviewError(
            f"ledger must live outside the reviewed repository because writing it would stale the frozen target: {output}"
        )
    with ledger_lock(output, exclusive=True):
        if output.exists() and not args.overwrite:
            raise ReviewError(f"ledger already exists: {output}; pass --overwrite explicitly")
        ledger = make_template(target, args.mode, args.scope)
        recompute_path_coverage(ledger)
        write_json_atomic(output, ledger)
    print(output)
    return 0


def command_target(args: argparse.Namespace) -> int:
    """Print exact target identity as JSON."""

    repo = resolve_repo(args.repo)
    print(json.dumps(capture_target(repo, args.base), ensure_ascii=False, indent=2))
    return 0



def command_capture_span(args: argparse.Namespace) -> int:
    """Capture a source span, persist it, and print it with line numbers."""

    path = ledger_path(args.ledger)
    with mutate_ledger(path) as ledger:
        repo = ensure_target_current(ledger, args.repo)
        relative = normalize_relative_path(args.path)
        covers = normalize_relative_path(args.covers or args.path)
        revision = "WORKTREE" if args.revision is None else resolve_commit(repo, args.revision)
        source = add_source_span(
            ledger,
            repo,
            ledger_file=path,
            path=relative,
            covers_path=covers,
            revision=revision,
            start=args.start,
            end=args.end,
        )
        data = source_bytes(repo, relative, revision)
        span, actual_start, actual_end, _ = line_span(data, args.start, args.end)
    decoded = span.decode("utf-8", errors="replace").splitlines()
    for offset, line in enumerate(decoded, start=actual_start):
        print(f"{offset:>6}  {line}")
    if not decoded:
        print(f"{actual_start:>6}  ")
    print(f"RECORDED {source['id']} {relative}:{actual_start}-{actual_end} covers={covers}")
    return 0


def expanded_ranges(ranges: Sequence[Sequence[int]], context: int, line_count: int) -> list[list[int]]:
    """Expand changed ranges by context and clamp to a file."""

    return merge_ranges(
        [max(1, int(start) - context), min(line_count, int(end) + context)]
        for start, end in ranges
    )



def command_capture_changed(args: argparse.Namespace) -> int:
    """Capture changed line ranges for selected or all target paths."""

    path = ledger_path(args.ledger)
    recorded: list[str] = []
    skipped: list[str] = []
    with mutate_ledger(path) as ledger:
        repo = ensure_target_current(ledger, args.repo)
        target_paths = {item["path"]: item for item in ledger["target"]["changed_paths"]}
        selected = [normalize_relative_path(item) for item in args.paths] if args.paths else list(target_paths)
        unknown = sorted(set(selected) - set(target_paths))
        if unknown:
            raise ReviewError(f"paths are not in frozen target: {', '.join(unknown)}")
        coverage_by_path = {item["path"]: item for item in ledger["coverage"]["changed_path_coverage"]}

        for relative in selected:
            target = target_paths[relative]
            coverage_entry = coverage_by_path[relative]
            if coverage_entry.get("status") == "excluded":
                skipped.append(f"{relative} (excluded)")
                continue
            if SENSITIVE_PATH_RE.search(relative):
                raise ReviewError(
                    f"refusing automatic capture of sensitive-looking path: {relative}; inspect safely and use exclude-path --kind sensitive or capture a sanitized consumer"
                )
            if target.get("binary"):
                raise ReviewError(
                    f"refusing automatic capture of binary path: {relative}; use exclude-path --kind binary and validate through a generator or consumer"
                )
            if structural_only_path(target):
                recompute_path_coverage(ledger)
                skipped.append(f"{relative} (structural rename/copy only)")
                continue

            if target.get("exists"):
                source_path = relative
                revision = "WORKTREE"
                required = target.get("new_line_ranges", [])
            else:
                base_path = target.get("base_path")
                if not isinstance(base_path, str):
                    raise ReviewError(f"deleted target lacks base_path: {relative}")
                source_path = base_path
                revision = str(ledger["target"]["merge_base_sha"])
                required = target.get("old_line_ranges", [])

            data = source_bytes(repo, source_path, revision)
            if b"\0" in data[:8192]:
                raise ReviewError(f"binary content cannot be captured: {source_path}")
            line_count = max(1, len(data.decode("utf-8", errors="replace").splitlines()))
            ranges = [[1, line_count]] if line_count <= args.full_small or not required else expanded_ranges(required, args.context, line_count)
            for start, end in ranges:
                source = add_source_span(
                    ledger,
                    repo,
                    ledger_file=path,
                    path=source_path,
                    covers_path=relative,
                    revision=revision,
                    start=start,
                    end=end,
                )
                recorded.append(f"{source['id']} {source_path}:{source['line_start']}-{source['line_end']} covers={relative}")
        recompute_path_coverage(ledger)

    for item in recorded:
        print(f"RECORDED {item}")
    for item in skipped:
        print(f"SKIPPED {item}")
    if not recorded and not skipped:
        print("NO CHANGED PATHS")
    return 0



def write_command_log(path: Path, stdout: bytes, stderr: bytes) -> str:
    """Write private command output atomically and return its artifact digest."""

    payload = b"=== STDOUT ===\n" + stdout + b"\n=== STDERR ===\n" + stderr
    write_bytes_atomic(path, payload)
    return sha256_bytes(payload)



def command_capture_command(args: argparse.Namespace) -> int:
    """Execute argv, record exact evidence, and preserve its exit semantics."""

    path = ledger_path(args.ledger)
    argv = list(args.command)
    if argv and argv[0] == "--":
        argv = argv[1:]
    if not argv:
        raise ReviewError("capture-command requires argv after --")

    with mutate_ledger(path) as ledger:
        repo = ensure_target_current(ledger, args.repo)
        entries = ledger["coverage"]["commands_executed"]
        identifier = next_id(entries, "C")
        started = time.monotonic()
        timed_out = False
        try:
            process = subprocess.run(
                argv,
                cwd=repo,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=args.timeout,
                check=False,
            )
            stdout = process.stdout
            stderr = process.stderr
            exit_code = process.returncode
        except subprocess.TimeoutExpired as exc:
            timed_out = True
            stdout = exc.stdout or b""
            stderr = exc.stderr or b""
            exit_code = 124
        except OSError as exc:
            raise ReviewError(f"cannot execute {shlex.join(argv)}: {exc}") from exc
        duration = time.monotonic() - started

        log_path: Path | None = None
        log_sha256: str | None = None
        if args.output_policy == "capture":
            log_path = artifact_dir_for_ledger(path) / f"{identifier}.log"
            log_sha256 = write_command_log(log_path, stdout, stderr)
        combined = b"STDOUT\0" + stdout + b"STDERR\0" + stderr
        entry = {
            "id": identifier,
            "argv": argv,
            "cwd": str(repo),
            "exit_code": int(exit_code),
            "expected_exit": args.expect_exit,
            "duration_seconds": round(duration, 6),
            "timed_out": timed_out,
            "stdout_sha256": sha256_bytes(stdout),
            "stderr_sha256": sha256_bytes(stderr),
            "output_sha256": sha256_bytes(combined),
            "stdout_bytes": len(stdout),
            "stderr_bytes": len(stderr),
            "output_policy": args.output_policy,
            "log_path": str(log_path) if log_path is not None else None,
            "log_sha256": log_sha256,
            "target_fingerprint": ledger["target"]["fingerprint"],
            "evidence_refs": [],
        }
        entries.append(entry)
        invalidate_verdict(ledger)

    if args.output_policy == "capture":
        if stdout:
            sys.stdout.buffer.write(stdout)
            if not stdout.endswith(b"\n"):
                sys.stdout.buffer.write(b"\n")
        if stderr:
            sys.stderr.buffer.write(stderr)
            if not stderr.endswith(b"\n"):
                sys.stderr.buffer.write(b"\n")
    print(
        f"RECORDED {identifier} exit={exit_code} expected={args.expect_exit!r} duration={duration:.3f}s output={args.output_policy}",
        file=sys.stderr,
    )

    try:
        with ledger_lock(path, exclusive=False):
            ensure_target_current(load_json_object(path), args.repo)
    except ReviewError as exc:
        print(f"STALE: {exc}", file=sys.stderr)
        return 3

    if args.expect_exit is not None:
        if exit_code == args.expect_exit:
            return 0
        return exit_code if exit_code != 0 else 4
    return exit_code



def command_record_query(args: argparse.Namespace) -> int:
    """Record one semantic or repository query."""

    path = ledger_path(args.ledger)
    with mutate_ledger(path) as ledger:
        ensure_target_current(ledger, args.repo)
        refs = list(args.evidence_ref or [])
        validate_refs(refs, ledger, "query")
        entries = ledger["coverage"]["queries_executed"]
        entry = {
            "id": next_id(entries, "Q"),
            "tool": args.tool.strip(),
            "query": args.query.strip(),
            "result": args.result.strip(),
            "evidence_refs": refs,
        }
        for key in ("tool", "query", "result"):
            if not entry[key]:
                raise ReviewError(f"--{key.replace('_', '-')} must not be empty")
        entries.append(entry)
        invalidate_verdict(ledger)
    print(f"RECORDED {entry['id']}")
    return 0



def command_record_edge(args: argparse.Namespace) -> int:
    """Record one producer-consumer contract edge backed by source evidence."""

    path = ledger_path(args.ledger)
    with mutate_ledger(path) as ledger:
        ensure_target_current(ledger, args.repo)
        refs = list(args.evidence_ref or [])
        validate_refs(refs, ledger, "contract edge")
        if len(set(refs)) < 2 or not any(ref.startswith("S-") for ref in refs):
            raise ReviewError("contract edge requires at least two evidence refs, including source evidence")
        entries = ledger["coverage"]["contract_edges_examined"]
        entry = {
            "id": next_id(entries, "E"),
            "producer": args.producer.strip(),
            "consumer": args.consumer.strip(),
            "contract": args.contract.strip(),
            "result": args.result,
            "mechanism": args.mechanism.strip(),
            "evidence_refs": refs,
        }
        for key in ("producer", "consumer", "contract", "mechanism"):
            if not entry[key]:
                raise ReviewError(f"--{key.replace('_', '-')} must not be empty")
        entries.append(entry)
        invalidate_verdict(ledger)
    print(f"RECORDED {entry['id']}")
    return 0



def command_mark_verified(args: argparse.Namespace) -> int:
    """Mark one changed path verified only after typed evidence admission."""

    path = ledger_path(args.ledger)
    with mutate_ledger(path) as ledger:
        ensure_target_current(ledger, args.repo)
        relative = normalize_relative_path(args.path)
        refs = list(args.evidence_ref or [])
        validate_refs(refs, ledger, "path verification")
        entries = ledger["coverage"]["changed_path_coverage"]
        entry = next((item for item in entries if item.get("path") == relative), None)
        if entry is None:
            raise ReviewError(f"path is not in frozen target: {relative}")
        recompute_path_coverage(ledger)
        if entry.get("status") != "full":
            raise ReviewError(f"path source is not fully captured: {relative}")
        if not args.reason.strip():
            raise ReviewError("--reason must not be empty")
        candidate = {
            "method": args.method,
            "reason": args.reason.strip(),
            "evidence_refs": refs,
        }
        errors: list[str] = []
        validate_path_verification(
            candidate,
            relative=relative,
            target_item=changed_path_map(ledger)[relative],
            evidence=evidence_map(ledger),
            path="verification",
            errors=errors,
        )
        if errors:
            raise ValidationError(errors)
        entry["verification"] = candidate
        recompute_path_coverage(ledger)
        invalidate_verdict(ledger)
    print(f"VERIFIED {relative} method={args.method}")
    return 0



def command_exclude_path(args: argparse.Namespace) -> int:
    """Explicitly exclude one changed path from source and semantic review."""

    path = ledger_path(args.ledger)
    with mutate_ledger(path) as ledger:
        ensure_target_current(ledger, args.repo)
        relative = normalize_relative_path(args.path)
        refs = list(args.evidence_ref or [])
        validate_refs(refs, ledger, "path exclusion")
        evidence = evidence_map(ledger)
        if not refs or not any(ref.startswith("E-") for ref in refs):
            raise ReviewError("path exclusion requires a matched consumer or generator contract edge")
        edge_refs = [ref for ref in refs if ref.startswith("E-") and ref in evidence]
        if not any(evidence[ref].get("result") == "matched" for ref in edge_refs):
            raise ReviewError("path exclusion requires a matched consumer or generator contract edge")
        entries = ledger["coverage"]["changed_path_coverage"]
        entry = next((item for item in entries if item.get("path") == relative), None)
        if entry is None:
            raise ReviewError(f"path is not in frozen target: {relative}")
        if not args.reason.strip():
            raise ReviewError("--reason must not be empty")
        entry.update({
            "status": "excluded",
            "source_refs": refs,
            "reason": args.reason.strip(),
            "exclusion_kind": args.kind,
            "verification": None,
            "review_status": "excluded",
        })
        invalidate_verdict(ledger)
    print(f"EXCLUDED {relative} kind={args.kind}")
    return 0



def command_record_gap(args: argparse.Namespace) -> int:
    """Record one verdict-changing validation gap and its affected paths."""

    path = ledger_path(args.ledger)
    with mutate_ledger(path) as ledger:
        ensure_target_current(ledger, args.repo)
        refs = list(args.evidence_ref or [])
        validate_refs(refs, ledger, "critical gap")
        paths = [normalize_relative_path(item) for item in args.paths]
        unknown = sorted(set(paths) - set(changed_path_map(ledger)))
        if unknown:
            raise ReviewError(f"gap paths are not in frozen target: {', '.join(unknown)}")
        entries = ledger["critical_gaps"]
        entry = {
            "id": next_id(entries, "G"),
            "paths": paths,
            "surface": args.surface.strip(),
            "reason": args.reason.strip(),
            "consequence": args.consequence.strip(),
            "next_check": args.next_check.strip(),
            "evidence_refs": refs,
        }
        for key in ("surface", "reason", "consequence", "next_check"):
            if not entry[key]:
                raise ReviewError(f"--{key.replace('_', '-')} must not be empty")
        entries.append(entry)
        recompute_path_coverage(ledger)
        invalidate_verdict(ledger)
    print(f"RECORDED {entry['id']}")
    return 0



def command_record_finding(args: argparse.Namespace) -> int:
    """Record one already-falsified finding with typed proof evidence."""

    path = ledger_path(args.ledger)
    payload = read_payload(args.from_file)
    with mutate_ledger(path) as ledger:
        ensure_target_current(ledger, args.repo)
        if ledger.get("mode") != "review":
            raise ReviewError("record-finding requires a review ledger")
        payload.pop("id", None)
        if args.paths:
            supplied_paths = [normalize_relative_path(item) for item in args.paths]
            if payload.get("affected_paths") not in (None, supplied_paths):
                raise ReviewError("payload affected_paths disagrees with --path")
            payload["affected_paths"] = supplied_paths
        evidence = evidence_map(ledger)
        errors = validate_finding_payload(
            payload,
            scope=str(ledger.get("scope", "change")),
            evidence=evidence,
            target_paths=set(changed_path_map(ledger)),
            path="finding",
        )
        if errors:
            raise ValidationError(errors)
        existing_roots = {
            item.get("root_cause_key") for item in active_items(ledger, "findings")
        }
        if payload.get("root_cause_key") in existing_roots:
            raise ReviewError(f"duplicate root_cause_key: {payload.get('root_cause_key')}")
        payload = {"id": next_id(ledger["findings"], "F"), **payload}
        ledger["findings"].append(payload)
        recompute_path_coverage(ledger)
        invalidate_verdict(ledger)
    print(f"RECORDED {payload['id']}")
    return 0



def command_record_opportunity(args: argparse.Namespace) -> int:
    """Record one ambition opportunity."""

    path = ledger_path(args.ledger)
    payload = read_payload(args.from_file)
    with mutate_ledger(path) as ledger:
        ensure_target_current(ledger, args.repo)
        if ledger.get("mode") != "ambition":
            raise ReviewError("record-opportunity requires an ambition ledger")
        payload.pop("id", None)
        errors = validate_opportunity_payload(payload, evidence=evidence_map(ledger), path="opportunity")
        if errors:
            raise ValidationError(errors)
        payload = {"id": next_id(ledger["opportunities"], "O"), **payload}
        ledger["opportunities"].append(payload)
    print(f"RECORDED {payload['id']}")
    return 0



def referrers(ledger: dict[str, Any], identifier: str, *, include_retracted: bool = True) -> list[str]:
    """Return ledger objects that actively reference an ID."""

    hidden = set() if include_retracted else retracted_ids(ledger)
    references: list[str] = []

    def walk(value: Any) -> bool:
        if isinstance(value, str):
            return value == identifier
        if isinstance(value, list):
            return any(walk(item) for item in value)
        if isinstance(value, dict):
            return any(walk(item) for key, item in value.items() if key != "id")
        return False

    coverage = ledger.get("coverage", {})
    for key in ("content_supplied", "commands_executed", "queries_executed", "contract_edges_examined"):
        for item in coverage.get(key, []) if isinstance(coverage, dict) else []:
            if isinstance(item, dict) and item.get("id") not in hidden and walk(item.get("evidence_refs", [])):
                references.append(str(item.get("id", key)))
    for item in coverage.get("changed_path_coverage", []) if isinstance(coverage, dict) else []:
        if isinstance(item, dict) and walk(item.get("verification")):
            references.append(f"path:{item.get('path', '?')}")
    for key in ("critical_gaps", "findings", "opportunities"):
        for item in ledger.get(key, []) if isinstance(ledger.get(key, []), list) else []:
            if isinstance(item, dict) and item.get("id") not in hidden and walk(item):
                references.append(str(item.get("id", key)))
    return sorted(set(references))



def command_retract(args: argparse.Namespace) -> int:
    """Append a retraction event without deleting evidence or history."""

    path = ledger_path(args.ledger)
    identifier = args.id.strip()
    if not ID_RE.fullmatch(identifier) or identifier.startswith("R-"):
        raise ReviewError(f"invalid retractable ledger ID: {identifier}")
    with mutate_ledger(path) as ledger:
        ensure_target_current(ledger, args.repo)
        if identifier in retracted_ids(ledger):
            raise ReviewError(f"ledger ID is already retracted: {identifier}")
        known: set[str] = set(evidence_map({**ledger, "retractions": []}))
        for key in ("critical_gaps", "findings", "opportunities"):
            known.update(
                str(item.get("id"))
                for item in ledger.get(key, [])
                if isinstance(item, dict) and isinstance(item.get("id"), str)
            )
        if identifier not in known:
            raise ReviewError(f"ledger ID not found: {identifier}")
        users = referrers(ledger, identifier, include_retracted=False)
        if users:
            raise ReviewError(f"cannot retract {identifier}; active referrers: {', '.join(users)}")
        reason = args.reason.strip()
        if not reason:
            raise ReviewError("--reason must not be empty")
        entry = {
            "id": next_id(ledger["retractions"], "R"),
            "target_id": identifier,
            "reason": reason,
            "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        }
        ledger["retractions"].append(entry)
        recompute_path_coverage(ledger)
        invalidate_verdict(ledger)
    print(f"RETRACTED {identifier} AS {entry['id']}")
    return 0


def command_remove(args: argparse.Namespace) -> int:
    """Compatibility alias that now appends a retraction instead of deleting."""

    if not getattr(args, "reason", None):
        args.reason = "retracted through legacy remove command"
    return command_retract(args)



def coverage_counts(ledger: dict[str, Any]) -> dict[str, int]:
    """Return capture, semantic-review, and evidence counts."""

    working = copy.deepcopy(ledger)
    recompute_path_coverage(working)
    coverage = working["coverage"]
    counts = {status: 0 for status in PATH_COVERAGE_STATUSES}
    counts.update({f"review_{status}": 0 for status in PATH_REVIEW_STATUSES})
    for item in coverage["changed_path_coverage"]:
        counts[item["status"]] = counts.get(item["status"], 0) + 1
        key = f"review_{item.get('review_status', 'unexamined')}"
        counts[key] = counts.get(key, 0) + 1
    counts.update({
        "spans": len(active_coverage_items(working, "content_supplied")),
        "commands": len(active_coverage_items(working, "commands_executed")),
        "queries": len(active_coverage_items(working, "queries_executed")),
        "edges": len(active_coverage_items(working, "contract_edges_examined")),
        "retractions": len(working.get("retractions", [])),
    })
    return counts



def command_status(args: argparse.Namespace) -> int:
    """Print current target, capture state, and semantic review state."""

    path = ledger_path(args.ledger)
    with ledger_lock(path, exclusive=False):
        ledger = load_json_object(path)
        current = True
        stale_message = ""
        try:
            ensure_target_current(ledger, args.repo)
        except ReviewError as exc:
            current = False
            stale_message = str(exc).replace("\n", " | ")
        recompute_path_coverage(ledger)
        counts = coverage_counts(ledger)
        target = ledger["target"]
        print(f"TARGET: {'CURRENT' if current else 'STALE'} {target['fingerprint'][:16]} HEAD={target['head_sha'][:12]} BASE={target['base_sha'][:12]}")
        if stale_message:
            print(f"STALE REASON: {stale_message}")
        print(f"MODE: {ledger['mode']} SCOPE={ledger['scope']}")
        print(
            "CAPTURE: "
            f"complete={counts['full']} partial={counts['partial']} excluded={counts['excluded']} missing={counts['not-supplied']}"
        )
        print(
            "REVIEW: "
            f"verified={counts['review_verified']} finding={counts['review_finding']} gap={counts['review_gap']} "
            f"excluded={counts['review_excluded']} unexamined={counts['review_unexamined']}"
        )
        print(
            "EVIDENCE: "
            f"spans={counts['spans']} commands={counts['commands']} queries={counts['queries']} "
            f"edges={counts['edges']} retractions={counts['retractions']}"
        )
        if ledger["mode"] == "review":
            print(
                f"RESULTS: findings={len(active_items(ledger, 'findings'))} gaps={len(active_items(ledger, 'critical_gaps'))} "
                f"verdict={ledger.get('verdict') or 'UNSET'} derived={derive_verdict(ledger).upper()}"
            )
        else:
            print(
                f"RESULTS: opportunities={len(active_items(ledger, 'opportunities'))} gaps={len(active_items(ledger, 'critical_gaps'))}"
            )
        open_paths = [
            item["path"] for item in ledger["coverage"]["changed_path_coverage"]
            if item["status"] in {"partial", "not-supplied"}
            or item.get("review_status") in {"unexamined", "gap"}
        ]
        if args.details:
            target_by_path = changed_path_map(ledger)
            print("INVENTORY:")
            for item in ledger["coverage"]["changed_path_coverage"]:
                target_item = target_by_path[item["path"]]
                flags = []
                if target_item.get("binary"):
                    flags.append("binary")
                if SENSITIVE_PATH_RE.search(item["path"]):
                    flags.append("sensitive-looking")
                flag_text = f" flags={','.join(flags)}" if flags else ""
                sources = ",".join(target_item.get("sources", [])) or "none"
                print(
                    f"- capture={item['status']} review={item.get('review_status')} git={target_item.get('status')} "
                    f"sources={sources}{flag_text} {item['path']}"
                )
        if open_paths:
            print("OPEN PATHS: " + ", ".join(open_paths))
    if not current:
        print("NEXT: reinitialize against the current repository state")
        return 3
    if open_paths:
        print("NEXT: capture and verify, find, gap, or exclude each open path")
    elif ledger["mode"] == "review" and ledger.get("verdict") is None:
        print("NEXT: finalize after candidate falsification is complete")
    else:
        print("NEXT: validate and render")
    return 0



def command_finalize(args: argparse.Namespace) -> int:
    """Derive the only valid verdict and validate the complete ledger."""

    path = ledger_path(args.ledger)
    with ledger_lock(path, exclusive=True):
        ledger = load_json_object(path)
        ensure_target_current(ledger, args.repo)
        recompute_path_coverage(ledger)
        if ledger.get("mode") == "review":
            ledger["verdict"] = derive_verdict(ledger)
        errors = validate_ledger_object(
            ledger,
            check_current=True,
            repo_override=args.repo,
            ledger_file=path,
        )
        if errors:
            raise ValidationError(errors)
        write_json_atomic(path, ledger)
    if ledger.get("mode") == "review":
        print(f"FINALIZED {ledger['verdict'].upper()} {path}")
    else:
        print(f"FINALIZED AMBITION {path}")
    return 0


def command_validate(args: argparse.Namespace) -> int:
    """Validate a ledger and optionally its current target state."""

    path = ledger_path(args.ledger)
    validate_ledger(
        path,
        check_current=not args.no_current_check,
        repo_override=args.repo,
    )
    print(f"VALID {path}")
    return 0


def evidence_label(identifier: str, evidence: dict[str, dict[str, Any]]) -> str:
    """Render one evidence reference compactly."""

    entry = evidence.get(identifier, {})
    if identifier.startswith("S-"):
        revision = str(entry.get("revision", "?"))
        revision_label = "WORKTREE" if revision == "WORKTREE" else revision[:12]
        return (
            f"{identifier} {entry.get('path', '?')}:{entry.get('line_start', '?')}-"
            f"{entry.get('line_end', '?')}@{revision_label}"
        )
    if identifier.startswith("C-"):
        argv = entry.get("argv")
        command = shlex.join(argv) if isinstance(argv, list) else "?"
        return f"{identifier} exit={entry.get('exit_code', '?')} {command}"
    if identifier.startswith("Q-"):
        return f"{identifier} {entry.get('tool', '?')}: {entry.get('query', '?')}"
    if identifier.startswith("E-"):
        return f"{identifier} {entry.get('result', '?')}: {entry.get('producer', '?')} -> {entry.get('consumer', '?')}"
    return identifier



def coverage_line(ledger: dict[str, Any]) -> str:
    """Render compact capture and semantic review coverage."""

    counts = coverage_counts(ledger)
    return (
        f"capture complete={counts['full']} partial={counts['partial']} excluded={counts['excluded']} missing={counts['not-supplied']}; "
        f"review verified={counts['review_verified']} finding={counts['review_finding']} gap={counts['review_gap']} "
        f"excluded={counts['review_excluded']} unexamined={counts['review_unexamined']}; "
        f"spans={counts['spans']} commands={counts['commands']} queries={counts['queries']} edges={counts['edges']}"
    )



def render_review(ledger: dict[str, Any], path: Path) -> str:
    """Render a validated review ledger as terse plain text."""

    target = ledger["target"]
    evidence = evidence_map(ledger)
    lines = [
        f"FRACTURE REVIEW: {ledger['verdict'].upper()}",
        (
            f"TARGET: {target['fingerprint'][:16]} | HEAD {target['head_sha'][:12]} | "
            f"BASE {target['base_sha'][:12]} | SCOPE {ledger['scope']}"
        ),
    ]
    findings = active_items(ledger, "findings")
    if findings:
        lines.append("FINDINGS:")
        severity_order = {"blocker": 0, "defect": 1}
        for item in sorted(findings, key=lambda value: (severity_order[value["severity"]], value["id"])):
            lines.extend([
                f"{item['id']} {item['severity'].upper()} {item['disposition'].upper()} — {item['claim']}",
                f"MECHANISM: {item['mechanism']}",
                f"IMPACT: {item['impact']['kind']}",
                f"CONDITION: {item['impact']['condition']}",
                f"PATHS: {', '.join(item['affected_paths'])}",
                "EVIDENCE: " + "; ".join(evidence_label(ref, evidence) for ref in item["evidence_refs"]),
                f"CORRECTION: {item['minimal_correction']}",
            ])
    gaps = active_items(ledger, "critical_gaps")
    if gaps:
        lines.append("CRITICAL GAPS:")
        for gap in gaps:
            lines.append(
                f"{gap['id']} [{', '.join(gap['paths'])}] {gap['surface']}: {gap['reason']} | NEXT CHECK: {gap['next_check']}"
            )
    unresolved = [
        item["path"] for item in ledger["coverage"]["changed_path_coverage"]
        if item.get("review_status") == "unexamined"
    ]
    if unresolved:
        lines.append("UNEXAMINED: " + ", ".join(unresolved))
    lines.extend([f"COVERAGE: {coverage_line(ledger)}", f"LEDGER: {path}"])
    return "\n".join(lines).rstrip() + "\n"



def render_ambition(ledger: dict[str, Any], path: Path) -> str:
    """Render a validated ambition ledger as terse plain text."""

    target = ledger["target"]
    evidence = evidence_map(ledger)
    lines = [
        "FRACTURE REVIEW: AMBITION",
        (
            f"TARGET: {target['fingerprint'][:16]} | HEAD {target['head_sha'][:12]} | "
            f"BASE {target['base_sha'][:12]} | SCOPE {ledger['scope']}"
        ),
    ]
    opportunities = active_items(ledger, "opportunities")
    if opportunities:
        lines.append("OPPORTUNITIES:")
        for item in opportunities:
            lines.extend([
                f"{item['id']} — {item['proposal']}",
                f"UPSIDE: {item['upside']}",
                f"COST: {item['cost']}",
                f"TRADEOFF: {item['tradeoff']}",
                "EVIDENCE: " + "; ".join(evidence_label(ref, evidence) for ref in item["evidence_refs"]),
            ])
    gaps = active_items(ledger, "critical_gaps")
    if gaps:
        lines.append("CRITICAL GAPS:")
        for gap in gaps:
            lines.append(
                f"{gap['id']} [{', '.join(gap['paths'])}] {gap['surface']}: {gap['reason']} | NEXT CHECK: {gap['next_check']}"
            )
    lines.extend([f"COVERAGE: {coverage_line(ledger)}", f"LEDGER: {path}"])
    return "\n".join(lines).rstrip() + "\n"


def command_render(args: argparse.Namespace) -> int:
    """Validate and render a review or ambition ledger."""

    path = ledger_path(args.ledger)
    ledger = validate_ledger(
        path,
        check_current=not args.no_current_check,
        repo_override=args.repo,
    )
    output = render_review(ledger, path) if ledger["mode"] == "review" else render_ambition(ledger, path)
    if args.output:
        output_path = Path(args.output).expanduser().resolve()
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(output, encoding="utf-8")
        print(output_path)
    else:
        print(output, end="")
    return 0


def add_common_ledger_options(parser: argparse.ArgumentParser) -> None:
    """Add optional repository override to a ledger subcommand."""

    parser.add_argument("--repo", help="override repository path after ledger")


def build_parser() -> argparse.ArgumentParser:
    """Build the complete command-line parser."""

    parser = argparse.ArgumentParser(
        prog="fracture-review",
        description="Deterministic evidence gate for coverage-honest engineering review.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {VERSION}")
    subparsers = parser.add_subparsers(dest="subcommand", required=True)

    init_parser = subparsers.add_parser("init", help="freeze target and create ledger")
    init_parser.add_argument("--repo", default=".", help="Git repository path")
    init_parser.add_argument(
        "--base",
        help="explicit base ref; omit only for dirty-worktree review against HEAD",
    )
    init_parser.add_argument("--scope", choices=sorted(REVIEW_SCOPES), default="change")
    init_parser.add_argument("--mode", choices=sorted(REVIEW_MODES), default="review")
    init_parser.add_argument("--out", help="ledger path")
    init_parser.add_argument("--overwrite", action="store_true", help="replace existing ledger")
    init_parser.set_defaults(handler=command_init)

    target_parser = subparsers.add_parser("target", help="print exact current target JSON")
    target_parser.add_argument("--repo", default=".")
    target_parser.add_argument("--base")
    target_parser.set_defaults(handler=command_target)

    span_parser = subparsers.add_parser("capture-span", help="record one source span")
    span_parser.add_argument("ledger")
    span_parser.add_argument("path")
    span_parser.add_argument("start", type=int)
    span_parser.add_argument("end", type=int)
    span_parser.add_argument("--revision", help="Git revision; default WORKTREE")
    span_parser.add_argument("--covers", help="logical changed path covered by this span")
    add_common_ledger_options(span_parser)
    span_parser.set_defaults(handler=command_capture_span)

    changed_parser = subparsers.add_parser(
        "capture-changed",
        help="capture all or selected changed line ranges",
    )
    changed_parser.add_argument("ledger")
    changed_parser.add_argument("paths", nargs="*")
    changed_parser.add_argument("--context", type=int, default=12)
    changed_parser.add_argument("--full-small", type=int, default=240)
    add_common_ledger_options(changed_parser)
    changed_parser.set_defaults(handler=command_capture_changed)

    command_parser = subparsers.add_parser("capture-command", help="execute and record argv")
    command_parser.add_argument("ledger")
    command_parser.add_argument("--expect-exit", type=int)
    command_parser.add_argument("--timeout", type=float, default=300.0)
    command_parser.add_argument(
        "--output-policy",
        choices=sorted(OUTPUT_POLICIES),
        default="capture",
        help="capture persists private output; hash-only stores only digests and byte counts",
    )
    add_common_ledger_options(command_parser)
    command_parser.add_argument("command", nargs="+")
    command_parser.set_defaults(handler=command_capture_command)

    query_parser = subparsers.add_parser("record-query", help="record a semantic query")
    query_parser.add_argument("ledger")
    query_parser.add_argument("--tool", required=True)
    query_parser.add_argument("--query", required=True)
    query_parser.add_argument("--result", required=True)
    query_parser.add_argument("--evidence-ref", action="append")
    add_common_ledger_options(query_parser)
    query_parser.set_defaults(handler=command_record_query)

    edge_parser = subparsers.add_parser("record-edge", help="record a contract edge")
    edge_parser.add_argument("ledger")
    edge_parser.add_argument("--producer", required=True)
    edge_parser.add_argument("--consumer", required=True)
    edge_parser.add_argument("--contract", required=True)
    edge_parser.add_argument("--result", choices=sorted(EDGE_RESULTS), required=True)
    edge_parser.add_argument("--mechanism", required=True)
    edge_parser.add_argument("--evidence-ref", action="append")
    add_common_ledger_options(edge_parser)
    edge_parser.set_defaults(handler=command_record_edge)

    verified_parser = subparsers.add_parser(
        "mark-verified",
        help="mark one changed path semantically verified with typed evidence",
    )
    verified_parser.add_argument("ledger")
    verified_parser.add_argument("path")
    verified_parser.add_argument("--method", choices=sorted(VERIFICATION_METHODS), required=True)
    verified_parser.add_argument("--reason", required=True)
    verified_parser.add_argument("--evidence-ref", action="append", required=True)
    add_common_ledger_options(verified_parser)
    verified_parser.set_defaults(handler=command_mark_verified)

    exclusion_parser = subparsers.add_parser("exclude-path", help="exclude one changed path")
    exclusion_parser.add_argument("ledger")
    exclusion_parser.add_argument("path")
    exclusion_parser.add_argument("--kind", choices=sorted(EXCLUSION_KINDS), required=True)
    exclusion_parser.add_argument("--reason", required=True)
    exclusion_parser.add_argument("--evidence-ref", action="append")
    add_common_ledger_options(exclusion_parser)
    exclusion_parser.set_defaults(handler=command_exclude_path)

    gap_parser = subparsers.add_parser("record-gap", help="record a critical validation gap")
    gap_parser.add_argument("ledger")
    gap_parser.add_argument("--path", dest="paths", action="append", required=True)
    gap_parser.add_argument("--surface", required=True)
    gap_parser.add_argument("--reason", required=True)
    gap_parser.add_argument("--consequence", required=True)
    gap_parser.add_argument("--next-check", required=True)
    gap_parser.add_argument("--evidence-ref", action="append")
    add_common_ledger_options(gap_parser)
    gap_parser.set_defaults(handler=command_record_gap)

    finding_parser = subparsers.add_parser("record-finding", help="record a surviving finding")
    finding_parser.add_argument("ledger")
    finding_parser.add_argument("--from", dest="from_file", required=True, help="JSON file or -")
    finding_parser.add_argument("--path", dest="paths", action="append")
    add_common_ledger_options(finding_parser)
    finding_parser.set_defaults(handler=command_record_finding)

    opportunity_parser = subparsers.add_parser(
        "record-opportunity",
        help="record one ambition opportunity",
    )
    opportunity_parser.add_argument("ledger")
    opportunity_parser.add_argument("--from", dest="from_file", required=True, help="JSON file or -")
    add_common_ledger_options(opportunity_parser)
    opportunity_parser.set_defaults(handler=command_record_opportunity)

    retract_parser = subparsers.add_parser("retract", help="append a retraction without deleting history")
    retract_parser.add_argument("ledger")
    retract_parser.add_argument("id")
    retract_parser.add_argument("--reason", required=True)
    add_common_ledger_options(retract_parser)
    retract_parser.set_defaults(handler=command_retract)

    remove_parser = subparsers.add_parser("remove", help="compatibility alias for append-only retraction")
    remove_parser.add_argument("ledger")
    remove_parser.add_argument("id")
    remove_parser.add_argument("--reason")
    add_common_ledger_options(remove_parser)
    remove_parser.set_defaults(handler=command_remove)

    status_parser = subparsers.add_parser("status", help="show target and ledger progress")
    status_parser.add_argument("ledger")
    status_parser.add_argument("--details", action="store_true", help="list changed-path inventory")
    add_common_ledger_options(status_parser)
    status_parser.set_defaults(handler=command_status)

    finalize_parser = subparsers.add_parser("finalize", help="derive verdict and validate ledger")
    finalize_parser.add_argument("ledger")
    add_common_ledger_options(finalize_parser)
    finalize_parser.set_defaults(handler=command_finalize)

    validate_parser = subparsers.add_parser("validate", help="validate ledger")
    validate_parser.add_argument("ledger")
    validate_parser.add_argument("--no-current-check", action="store_true")
    add_common_ledger_options(validate_parser)
    validate_parser.set_defaults(handler=command_validate)

    render_parser = subparsers.add_parser("render", help="validate and render ledger")
    render_parser.add_argument("ledger")
    render_parser.add_argument("--output")
    render_parser.add_argument("--no-current-check", action="store_true")
    add_common_ledger_options(render_parser)
    render_parser.set_defaults(handler=command_render)

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point."""

    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.handler(args))
    except ValidationError as exc:
        print("ERROR: ledger validation failed", file=sys.stderr)
        for error in exc.errors:
            print(f"- {error}", file=sys.stderr)
        return 2
    except ReviewError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("ERROR: interrupted", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
