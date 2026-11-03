#!/usr/bin/env python3
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shlex
import shutil
import subprocess
import sys
import tarfile
from typing import Any, Sequence

VERSION = "1.1.1"
SCHEMA_VERSION = 2
MIN_CLAUDE_VERSION = (2, 1, 248)
DEFAULT_MAX_TURNS = 80
DEFAULT_ARCHAEOLOGY_TARGETS = 12
MAX_ARCHAEOLOGY_LINES = 400
MAX_PATCH_CHARS = 120_000
MAX_IMPORTED_COVERAGE_BYTES = 256 * 1024 * 1024
SHA_PATTERN = re.compile(r"^[0-9a-f]{40,64}$")
DATA_CLASSIFICATIONS = {
    "PUBLIC_CODE",
    "PRIVATE_CODE_NO_PHI",
    "PHI_ADJACENT_NO_PATIENT_DATA",
    "PHI_PRESENT_PROHIBITED",
}


class LabError(RuntimeError):
    """Raised for invalid run state or a failed laboratory workspace operation."""


def run_command(
    command: Sequence[str],
    *,
    cwd: Path | None = None,
    text: bool = True,
) -> subprocess.CompletedProcess[str] | subprocess.CompletedProcess[bytes]:
    completed = subprocess.run(command, cwd=cwd, text=text, capture_output=True, check=False)
    if completed.returncode != 0:
        stderr = completed.stderr if text else completed.stderr.decode("utf-8", errors="replace")
        raise LabError(
            f"command failed ({completed.returncode}): {shlex.join(command)}\n{stderr.strip()}"
        )
    return completed


def git(repo: Path, *args: str) -> str:
    completed = run_command(
        [
            "git",
            "-c",
            "core.quotepath=false",
            "-c",
            "core.hooksPath=/dev/null",
            "-C",
            str(repo),
            *args,
        ]
    )
    assert isinstance(completed.stdout, str)
    return completed.stdout


def git_bytes(repo: Path, *args: str) -> bytes:
    completed = run_command(
        [
            "git",
            "-c",
            "core.quotepath=false",
            "-c",
            "core.hooksPath=/dev/null",
            "-C",
            str(repo),
            *args,
        ],
        text=False,
    )
    assert isinstance(completed.stdout, bytes)
    return completed.stdout


def resolve_repo(path: Path) -> Path:
    candidate = path.expanduser().resolve()
    root = git(candidate, "rev-parse", "--show-toplevel").strip()
    return Path(root).resolve()


def resolve_commit(repo: Path, ref: str) -> str:
    commit = git(repo, "rev-parse", "--verify", f"{ref}^{{commit}}").strip()
    if not SHA_PATTERN.fullmatch(commit):
        raise LabError(f"resolved ref is not a commit object: {ref!r} -> {commit!r}")
    return commit


def utc_now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def timestamp_text(value: dt.datetime) -> str:
    return value.strftime("%Y-%m-%dT%H:%M:%SZ")


def default_state_root() -> Path:
    root = os.environ.get("XDG_STATE_HOME")
    if root:
        return Path(root).expanduser() / "residual-investigator"
    return Path.home() / ".local" / "state" / "residual-investigator"


def repo_slug(repo: Path) -> str:
    safe = "".join(character if character.isalnum() or character in {"-", "_"} else "-" for character in repo.name)
    digest = hashlib.sha256(str(repo).encode("utf-8")).hexdigest()[:8]
    return f"{safe or 'repo'}-{digest}"


def porcelain(repo: Path) -> str:
    return git(repo, "status", "--porcelain=v1", "--untracked-files=all")


def ensure_outside_repo(path: Path, repo: Path) -> None:
    try:
        path.resolve().relative_to(repo.resolve())
    except ValueError:
        return
    raise LabError(f"state root must be outside the target repository: {path}")


def validated_relative_path(path: Path, *, label: str) -> Path:
    if path.is_absolute() or ".." in path.parts:
        raise LabError(f"{label} must be a path relative to the detached worktree: {path}")
    normalized = Path(*[part for part in path.parts if part not in {"", "."}])
    if not normalized.parts:
        raise LabError(f"{label} must name a file inside the detached worktree")
    return normalized


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def source_fingerprint(repo: Path, status: str) -> str:
    """Hash tracked modifications and non-ignored untracked content without storing either."""
    digest = hashlib.sha256()
    digest.update(b"STATUS\0")
    digest.update(status.encode("utf-8", errors="surrogateescape"))
    digest.update(b"\0DIFF\0")
    digest.update(git_bytes(repo, "diff", "--binary", "--no-ext-diff", "--no-textconv", "HEAD", "--"))
    digest.update(b"\0UNTRACKED\0")
    raw_paths = git_bytes(repo, "ls-files", "--others", "--exclude-standard", "-z")
    for raw_path in sorted(part for part in raw_paths.split(b"\0") if part):
        relative = Path(os.fsdecode(raw_path))
        if relative.is_absolute() or ".." in relative.parts:
            raise LabError(f"git returned an unsafe untracked path: {os.fsdecode(raw_path)!r}")
        absolute = repo / relative
        digest.update(raw_path)
        digest.update(b"\0")
        if absolute.is_symlink():
            digest.update(b"SYMLINK\0")
            digest.update(os.fsencode(os.readlink(absolute)))
        elif absolute.is_file():
            digest.update(b"FILE\0")
            with absolute.open("rb") as handle:
                for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                    digest.update(chunk)
        else:
            digest.update(b"OTHER\0")
        digest.update(b"\0")
    return digest.hexdigest()


def atomic_json(path: Path, payload: Any) -> None:
    temporary = path.with_name(f".{path.name}.tmp.{os.getpid()}")
    temporary.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    temporary.replace(path)



def validate_manifest(payload: Any, *, run_dir: Path) -> dict[str, Any]:
    if not isinstance(payload, dict) or payload.get("schema_version") != SCHEMA_VERSION:
        raise LabError(f"unsupported or invalid manifest: {run_dir / 'manifest.json'}")
    for field in (
        "source_repo", "source_head", "worktree", "artifacts", "harness",
        "case_dir", "evidence", "outputs", "scratch", "data_classification", "scope",
    ):
        value = payload.get(field)
        if not isinstance(value, str) or not value:
            raise LabError(f"manifest field {field!r} is missing or invalid")
    if not SHA_PATTERN.fullmatch(payload["source_head"]):
        raise LabError("manifest source_head is invalid")
    if payload["data_classification"] not in DATA_CLASSIFICATIONS:
        raise LabError("manifest data_classification is invalid")
    if payload["data_classification"] == "PHI_PRESENT_PROHIBITED":
        raise LabError("PHI_PRESENT_PROHIBITED runs are forbidden")

    expected = {
        "worktree": (run_dir / "worktree").resolve(),
        "artifacts": (run_dir / "artifacts").resolve(),
        "harness": (run_dir / "harness").resolve(),
        "case_dir": (run_dir / "case").resolve(),
        "evidence": (run_dir / "evidence").resolve(),
        "outputs": (run_dir / "outputs").resolve(),
        "scratch": (run_dir / "scratch").resolve(),
    }
    for field, expected_path in expected.items():
        actual = Path(payload[field]).expanduser().resolve()
        if actual != expected_path:
            raise LabError(f"manifest {field} escapes run directory: {actual}")
    return payload


def load_manifest(run_dir: Path) -> dict[str, Any]:
    resolved_run_dir = run_dir.expanduser().resolve()
    manifest_path = resolved_run_dir / "manifest.json"
    try:
        payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise LabError(f"manifest does not exist: {manifest_path}") from exc
    except json.JSONDecodeError as exc:
        raise LabError(f"invalid manifest JSON at {manifest_path}:{exc.lineno}:{exc.colno}") from exc
    return validate_manifest(payload, run_dir=resolved_run_dir)


def write_manifest(run_dir: Path, manifest: dict[str, Any]) -> None:
    validate_manifest(manifest, run_dir=run_dir.resolve())
    atomic_json(run_dir / "manifest.json", manifest)


def resolve_imported_coverage(*, repo: Path, requested: Path) -> Path:
    candidate = requested.expanduser()
    if not candidate.is_absolute():
        candidate = repo / candidate
    try:
        resolved = candidate.resolve(strict=True)
    except FileNotFoundError as exc:
        raise LabError(f"imported coverage artifact does not exist: {candidate}") from exc
    if not resolved.is_file():
        raise LabError(f"imported coverage artifact is not a regular file: {resolved}")
    size = resolved.stat().st_size
    if size > MAX_IMPORTED_COVERAGE_BYTES:
        raise LabError(
            f"imported coverage artifact exceeds {MAX_IMPORTED_COVERAGE_BYTES} bytes: {resolved} ({size})"
        )
    return resolved


def snapshot_imported_coverage(
    *,
    source: Path,
    harness: Path,
    manifest: dict[str, Any],
) -> Path:
    destination = harness / "imported-coverage.json"
    shutil.copyfile(source, destination)
    destination.chmod(0o600)
    source_stat = source.stat()
    manifest.update(
        {
            "coverage_mode": "imported",
            "coverage_import_source": str(source),
            "coverage_import_source_size": source_stat.st_size,
            "coverage_import_source_mtime_ns": source_stat.st_mtime_ns,
            "coverage_import_sha256": sha256_file(destination),
            "coverage_target_correlation": "caller-asserted; not mechanically proven by residual-lab",
            "coverage_snapshot": str(destination),
        }
    )
    return destination



def write_harness_snapshot(*, run_dir: Path, manifest: dict[str, Any]) -> tuple[Path, Path, Path, Path]:
    harness = Path(manifest["harness"])
    harness.mkdir(mode=0o700, parents=True, exist_ok=True)
    skill_root = Path(__file__).resolve().parents[1]
    skill_source = skill_root / "SKILL.md"
    doctrine_source = skill_root / "references" / "program-doctrine.md"
    casefile_source = Path(__file__).resolve().with_name("casefile.py")
    residual_lab_source = Path(__file__).resolve()
    bullseye_source = Path(__file__).resolve().with_name("bullseye.py")

    skill_snapshot = harness / "SKILL.md"
    doctrine_snapshot = harness / "program-doctrine.md"
    casefile_snapshot = harness / "casefile.py"
    residual_lab_snapshot = harness / "residual_lab.py"
    bullseye_snapshot = harness / "bullseye.py"
    for source, destination in (
        (skill_source, skill_snapshot),
        (doctrine_source, doctrine_snapshot),
        (casefile_source, casefile_snapshot),
        (residual_lab_source, residual_lab_snapshot),
        (bullseye_source, bullseye_snapshot),
    ):
        destination.write_bytes(source.read_bytes())
        destination.chmod(0o700 if destination.suffix == ".py" else 0o600)

    bullseye_version = run_command([sys.executable, str(bullseye_snapshot), "--version"]).stdout.strip()
    casefile_version = run_command([sys.executable, str(casefile_snapshot), "--version"]).stdout.strip()
    environment = {
        "captured_at": timestamp_text(utc_now()),
        "python": sys.version,
        "platform": platform.platform(),
        "git": run_command(["git", "--version"]).stdout.strip(),
        "residual_lab_version": VERSION,
        "bullseye_version": bullseye_version,
        "casefile_version": casefile_version,
        "skill_sha256": sha256_file(skill_snapshot),
        "program_doctrine_sha256": sha256_file(doctrine_snapshot),
        "casefile_sha256": sha256_file(casefile_snapshot),
        "residual_lab_sha256": sha256_file(residual_lab_snapshot),
    }
    atomic_json(harness / "environment.json", environment)
    manifest.update(
        {
            "skill_snapshot": str(skill_snapshot),
            "skill_sha256": environment["skill_sha256"],
            "program_doctrine_snapshot": str(doctrine_snapshot),
            "program_doctrine_sha256": environment["program_doctrine_sha256"],
            "casefile_snapshot": str(casefile_snapshot),
            "casefile_sha256": environment["casefile_sha256"],
            "residual_lab_snapshot": str(residual_lab_snapshot),
            "residual_lab_sha256": environment["residual_lab_sha256"],
        }
    )
    return skill_snapshot, doctrine_snapshot, casefile_snapshot, residual_lab_snapshot


def run_bullseye(
    *,
    worktree: Path,
    artifacts: Path,
    coverage_path: Path | None,
    include_tests: bool,
    excludes: Sequence[str],
) -> dict[str, Any]:
    bullseye = Path(__file__).resolve().with_name("bullseye.py")
    base = [sys.executable, str(bullseye), "--repo", str(worktree), "--limit", "40"]
    if include_tests:
        base.append("--include-tests")
    for pattern in excludes:
        base.extend(["--exclude", pattern])
    if coverage_path is not None:
        if not coverage_path.is_file():
            raise LabError(f"coverage artifact is not a regular file: {coverage_path}")
        base.extend(["--coverage", str(coverage_path)])
    else:
        base.append("--allow-missing-coverage")

    json_path = artifacts / "bullseye.json"
    text_path = artifacts / "bullseye.txt"
    run_command([*base, "--format", "json", "--output", str(json_path)], cwd=worktree)
    run_command([*base, "--format", "text", "--output", str(text_path)], cwd=worktree)
    try:
        report = json.loads(json_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise LabError(f"Bullseye emitted invalid JSON at {json_path}:{exc.lineno}:{exc.colno}") from exc
    if not isinstance(report, dict):
        raise LabError("Bullseye report root is not an object")
    return report


def parse_blame_summary(raw: str) -> list[dict[str, Any]]:
    records: dict[str, dict[str, Any]] = {}
    current: dict[str, Any] | None = None
    for line in raw.splitlines():
        parts = line.split(" ")
        if parts and SHA_PATTERN.fullmatch(parts[0]) and len(parts) >= 3:
            sha = parts[0]
            current = records.setdefault(
                sha,
                {"commit": sha, "lines": 0, "author": None, "author_time": None, "summary": None},
            )
            current["lines"] += 1
            continue
        if current is None:
            continue
        if line.startswith("author ") and current["author"] is None:
            current["author"] = line.removeprefix("author ")
        elif line.startswith("author-time ") and current["author_time"] is None:
            value = line.removeprefix("author-time ")
            current["author_time"] = int(value) if value.isdigit() else value
        elif line.startswith("summary ") and current["summary"] is None:
            current["summary"] = line.removeprefix("summary ")
    return sorted(records.values(), key=lambda item: (-item["lines"], item["commit"]))


def parse_log_metadata(raw: str) -> list[dict[str, Any]]:
    commits: list[dict[str, Any]] = []
    for line in raw.splitlines():
        parts = line.split("\t", 3)
        if len(parts) != 4 or not SHA_PATTERN.fullmatch(parts[0]):
            continue
        timestamp = int(parts[1]) if parts[1].isdigit() else parts[1]
        commits.append(
            {"commit": parts[0], "author_time": timestamp, "author": parts[2], "subject": parts[3]}
        )
    return commits


def build_archaeology(
    *,
    worktree: Path,
    artifacts: Path,
    bullseye_report: dict[str, Any],
    target_limit: int,
) -> tuple[Path, Path]:
    selected: list[dict[str, Any]] = []
    seen: set[tuple[str, str, int, int]] = set()
    for section in ("targets", "unmeasured_targets"):
        raw_items = bullseye_report.get(section, [])
        if not isinstance(raw_items, list):
            raise LabError(f"Bullseye field {section!r} is not a list")
        for item in raw_items:
            if not isinstance(item, dict):
                continue
            try:
                key = (str(item["path"]), str(item["qualname"]), int(item["start_line"]), int(item["end_line"]))
            except (KeyError, TypeError, ValueError):
                continue
            if key in seen:
                continue
            seen.add(key)
            selected.append(item)
            if len(selected) >= target_limit:
                break
        if len(selected) >= target_limit:
            break

    evidence: list[dict[str, Any]] = []
    for item in selected:
        relative = validated_relative_path(Path(str(item["path"])), label="Bullseye target path")
        path_text = relative.as_posix()
        git(worktree, "ls-files", "--error-unmatch", "--", path_text)
        start = max(1, int(item["start_line"]))
        declared_end = max(start, int(item["end_line"]))
        blame_end = min(declared_end, start + MAX_ARCHAEOLOGY_LINES - 1)

        metadata_command = [
            "log",
            "--follow",
            "--no-merges",
            "--date-order",
            "--max-count=16",
            "--format=%H%x09%at%x09%aN%x09%s",
            "--",
            path_text,
        ]
        log_raw = git(worktree, *metadata_command)
        blame_command = [
            "blame",
            "--line-porcelain",
            "--no-progress",
            "--no-textconv",
            "-L",
            f"{start},{blame_end}",
            "--",
            path_text,
        ]
        blame_raw = git(worktree, *blame_command)
        patch_command = [
            "log",
            "--follow",
            "--no-merges",
            "--date-order",
            "--max-count=6",
            "--format=commit %H%nAuthor: %aN%nAuthorDateUnix: %at%nSubject: %s",
            "--patch",
            "--no-ext-diff",
            "--no-textconv",
            "--unified=12",
            "--",
            path_text,
        ]
        patch_raw = git(worktree, *patch_command)
        patch_truncated = len(patch_raw) > MAX_PATCH_CHARS
        if patch_truncated:
            patch_raw = patch_raw[:MAX_PATCH_CHARS] + "\n[TRUNCATED BY residual-lab]\n"

        evidence.append(
            {
                "path": path_text,
                "qualname": str(item["qualname"]),
                "declared_range": [start, declared_end],
                "blame_range": [start, blame_end],
                "blame_truncated": blame_end < declared_end,
                "line_ownership": parse_blame_summary(blame_raw),
                "recent_commits": parse_log_metadata(log_raw),
                "history_patch": patch_raw,
                "history_patch_truncated": patch_truncated,
                "commands": {
                    "metadata": ["git", *metadata_command],
                    "blame": ["git", *blame_command],
                    "patch": ["git", *patch_command],
                },
            }
        )

    payload = {
        "schema_version": 1,
        "tool": {"name": "residual-lab-archaeology", "version": VERSION},
        "target_head": git(worktree, "rev-parse", "HEAD").strip(),
        "selection": "Bullseye measured attention targets first, then unmeasured static/history surfaces, stable order",
        "target_limit": target_limit,
        "targets": evidence,
    }
    json_path = artifacts / "archaeology.json"
    text_path = artifacts / "archaeology.txt"
    atomic_json(json_path, payload)

    lines = [
        f"RESIDUAL ARCHAEOLOGY {VERSION}",
        f"TARGET {payload['target_head']}",
        "RULE   history prioritizes and contradicts; it does not prove causation",
        "",
    ]
    if not evidence:
        lines.append("NO BULLSEYE TARGETS")
    for index, target in enumerate(evidence, start=1):
        lines.append(
            f"{index}. {target['path']}::{target['qualname']}"
            f" [{target['declared_range'][0]}-{target['declared_range'][1]}]"
        )
        if target["blame_truncated"]:
            lines.append(
                f"   BLAME RANGE TRUNCATED TO {target['blame_range'][0]}-{target['blame_range'][1]}"
            )
        for owner in target["line_ownership"][:6]:
            lines.append(
                f"   OWNER {owner['commit'][:12]} lines={owner['lines']}"
                f" author={owner['author'] or '?'} subject={owner['summary'] or '?'}"
            )
        for commit in target["recent_commits"][:6]:
            lines.append(
                f"   COMMIT {commit['commit'][:12]} author={commit['author']} subject={commit['subject']}"
            )
        lines.append("   PATCH HISTORY: archaeology.json")
        lines.append("")
    text_path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
    return json_path, text_path


def permission_path(path: Path) -> str:
    resolved = path.resolve().as_posix()
    return f"//{resolved.lstrip('/')}"



def write_casefile_agent_wrapper(*, run_dir: Path, casefile_snapshot: Path) -> Path:
    """Create a fixed-case wrapper exposing only non-executing Casefile commands."""

    wrapper_path = run_dir / "harness" / "casefile-agent"
    case_dir = run_dir / "case"
    allowed = "capture-artifact|record|close-gap|retract|materialize|status|finalize"
    content = f"""#!/bin/sh
set -eu
[ "$#" -ge 1 ] || {{ echo "usage: casefile-agent <command> [args]" >&2; exit 2; }}
case_dir={shlex.quote(str(case_dir))}
# The wrapper owns CASE_DIR. Models copy the doctrine's `casefile <cmd> <case-dir>` shape or lead with the
# case dir; drop it from either position instead of rejecting the call (observed live, 2026-09-28).
if [ "$1" = "$case_dir" ] || [ "$1" = "$case_dir/" ]; then shift; fi
[ "$#" -ge 1 ] || {{ echo "usage: casefile-agent <command> [args]" >&2; exit 2; }}
command_name="$1"
shift
if [ "$#" -ge 1 ] && {{ [ "$1" = "$case_dir" ] || [ "$1" = "$case_dir/" ]; }}; then shift; fi
case "$command_name" in
  capture-artifact|record|close-gap|retract|materialize|status|finalize)
    exec python3 {shlex.quote(str(casefile_snapshot))} "$command_name" {shlex.quote(str(case_dir))} "$@"
    ;;
  *)
    echo "ERROR: command not allowed in static lab: $command_name ({allowed})" >&2
    exit 2
    ;;
esac
"""
    wrapper_path.write_text(content, encoding="utf-8")
    wrapper_path.chmod(0o700)
    return wrapper_path



def build_prompt(*, manifest: dict[str, Any], run_dir: Path, casefile_agent: Path) -> str:
    worktree = Path(manifest["worktree"])
    bullseye_json = run_dir / "artifacts" / "bullseye.json"
    archaeology_json = run_dir / "artifacts" / "archaeology.json"
    case_dir = run_dir / "case"
    scratch = run_dir / "scratch"
    report_path = run_dir / "outputs" / "report.txt"
    context_path = case_dir / "context.json"
    return f"""MODE: nightly audit error paths

TARGET_HEAD: {manifest['source_head']}
LAB_WORKTREE: {worktree}
RUN_STATE: {run_dir}
BULLSEYE_JSON: {bullseye_json}
ARCHAEOLOGY_JSON: {archaeology_json}
CASE_DIR: {case_dir}
CASEFILE_AGENT: {casefile_agent}
SCRATCH_DIR: {scratch}
CONTEXT_PATH: {context_path}
REPORT_PATH: {report_path}
SCOPE: {manifest['scope']}
DATA_CLASSIFICATION: {manifest['data_classification']}

This is a bounded static surveillance pass over committed HEAD in a detached worktree. Dirty and untracked source-checkout files are excluded. Read Bullseye and archaeology first. Bullseye is an attention ranker, not defect probability and not evidence.

UNATTENDED RUN: no human will answer questions or grant permissions; a question ends the run with no result.

Canonical investigation state must be written through CASEFILE_AGENT, the only permitted Bash command. Invoke it as a single command whose first word is `casefile-agent` (on PATH) or the CASEFILE_AGENT path: no `cd`, `&&`, `;`, pipes, heredocs, or leading blank lines. The wrapper supplies CASE_DIR; where the doctrine shows `casefile <cmd> <case-dir> ...`, write `casefile-agent <cmd> ...`:
  casefile-agent capture-artifact --kind source --from {worktree}/src/module.py
  casefile-agent record --type expectation_asserted --payload {scratch}/x1.json --artifact-ref A-<sha256>
  casefile-agent status --json
If a call is denied or rejected, read the error, correct the shape, and retry; never ask. Do not edit CASE_DIR, EVIDENCE, OUTPUTS, or the worktree. You may write temporary JSON payloads only under SCRATCH_DIR, then call CASEFILE_AGENT record or capture-artifact. Every expectation and observation needs captured artifact evidence. Capture source evidence directly from LAB_WORKTREE so Casefile binds it to TARGET_HEAD. Every opened hypothesis must be falsified/retracted or left in the surviving differential.

This launcher is static-only. CASEFILE_AGENT intentionally does not expose run-probe. Never claim W3, W4, root cause, or dynamic confirmation. Finish by calling CASEFILE_AGENT finalize with exactly one verdict:
- clear-bounded only after at least one evidence-backed expectation has a latest matched expectation_checked event backed by an independent exact source artifact, and no active hypotheses, contradictions, or blocking gaps remain;
- abstained when a candidate or missing dynamic boundary survives.

For an abstention, record the exact missing hermetic command, fixture, oracle, and counterfactual as a blocking gap before finalizing. The report is compiled from Casefile; do not author report.txt directly.
"""



def write_claude_settings(*, run_dir: Path, worktree: Path, casefile_agent: Path) -> Path:
    scratch = run_dir / "scratch"
    case_dir = run_dir / "case"
    evidence = run_dir / "evidence"
    outputs = run_dir / "outputs"
    harness = run_dir / "harness"
    worktree_rule = permission_path(worktree)
    scratch_rule = permission_path(scratch)
    case_rule = permission_path(case_dir)
    evidence_rule = permission_path(evidence)
    outputs_rule = permission_path(outputs)
    harness_rule = permission_path(harness)
    # Bash rules match the literal command prefix. The '//' absolute-path form belongs to Read/Edit rules;
    # as a Bash rule it matched nothing, so dontAsk denied every wrapper call (observed live, 2026-09-28).
    wrapper_literal = casefile_agent.resolve().as_posix()
    settings = {
        "$schema": "https://json.schemastore.org/claude-code-settings.json",
        "permissions": {
            "defaultMode": "dontAsk",
            "allow": [
                "Read",
                "Grep",
                "Glob",
                f"Edit({scratch_rule}/**)",
                f"Bash({wrapper_literal} *)",
                f"Bash({wrapper_literal}:*)",
                "Bash(casefile-agent *)",
                "Bash(casefile-agent:*)",
            ],
            "deny": [
                f"Edit({worktree_rule}/**)",
                f"Edit({case_rule}/**)",
                f"Edit({evidence_rule}/**)",
                f"Edit({outputs_rule}/**)",
                f"Edit({harness_rule}/**)",
                f"Read({worktree_rule}/**/.env)",
                f"Read({worktree_rule}/**/.env.*)",
                f"Read({worktree_rule}/**/*.pem)",
                f"Read({worktree_rule}/**/*.key)",
                f"Read({worktree_rule}/**/secrets/**)",
                "WebFetch",
                "WebSearch",
                "mcp__*",
                "Agent",
            ],
            "additionalDirectories": [str(run_dir)],
        },
    }
    settings_path = run_dir / "claude-settings.json"
    atomic_json(settings_path, settings)
    return settings_path



def write_readonly_launcher(
    *,
    run_dir: Path,
    worktree: Path,
    prompt_path: Path,
    skill_snapshot: Path,
    casefile_agent: Path,
    residual_lab_snapshot: Path,
    max_turns: int,
    model: str | None,
) -> Path:
    result_path = run_dir / "artifacts" / "claude-result.json"
    partial_path = run_dir / "artifacts" / "claude-result.partial.json"
    stderr_path = run_dir / "artifacts" / "claude-stderr.log"
    runtime_path = run_dir / "harness" / "claude-runtime.json"
    version_path = run_dir / "harness" / "claude-version.txt"
    launcher = run_dir / "run-claude-readonly.sh"
    settings_path = write_claude_settings(
        run_dir=run_dir, worktree=worktree, casefile_agent=casefile_agent,
    )
    model_line = f"  --model {shlex.quote(model)} \\\n" if model else ""
    minimum = ".".join(str(item) for item in MIN_CLAUDE_VERSION)
    content = f"""#!/bin/bash
set -euo pipefail
cd {shlex.quote(str(worktree))}
command -v claude >/dev/null 2>&1 || {{ echo "ERROR: claude is not on PATH" >&2; exit 1; }}
export CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1
export DISABLE_FEEDBACK_COMMAND=1
export RESIDUAL_CASEFILE_AGENT={shlex.quote(str(casefile_agent))}
export PATH={shlex.quote(str(casefile_agent.parent))}:"$PATH"
export RESIDUAL_CASE_DIR={shlex.quote(str(run_dir / 'case'))}
CLAUDE_VERSION_TEXT="$(claude --version 2>&1)"
printf '%s\\n' "$CLAUDE_VERSION_TEXT" > {shlex.quote(str(version_path))}
CLAUDE_VERSION="$(printf '%s\\n' "$CLAUDE_VERSION_TEXT" | grep -Eo '[0-9]+\\.[0-9]+\\.[0-9]+' | head -n 1 || true)"
[ -n "$CLAUDE_VERSION" ] || {{ echo "ERROR: could not parse Claude Code version: $CLAUDE_VERSION_TEXT" >&2; exit 1; }}
python3 - "$CLAUDE_VERSION" <<'PY_VERSION'
import sys
found = tuple(int(part) for part in sys.argv[1].split('.'))
required = {MIN_CLAUDE_VERSION!r}
if found < required:
    raise SystemExit(f"ERROR: residual-lab requires Claude Code >= {minimum}; found {{sys.argv[1]}}")
PY_VERSION
PROMPT="$(cat {shlex.quote(str(prompt_path))})"
RESULT_TMP={shlex.quote(str(result_path))}.tmp.$$
STARTED_AT="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
set +e
claude --restricted --bare -p "$PROMPT" \\
  --append-system-prompt-file {shlex.quote(str(skill_snapshot))} \\
  --permission-mode dontAsk \\
  --tools "Read,Grep,Glob,Edit,Write,Bash" \\
  --disallowedTools "WebFetch" "WebSearch" "mcp__*" "Agent" \\
  --add-dir {shlex.quote(str(run_dir))} \\
  --settings {shlex.quote(str(settings_path))} \\
  --no-session-persistence \\
  --max-turns {max_turns} \\
{model_line}  --output-format json > "$RESULT_TMP" 2> {shlex.quote(str(stderr_path))}
CLAUDE_STATUS=$?
set -e
FINISHED_AT="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
if [ "$CLAUDE_STATUS" -eq 0 ]; then
  mv "$RESULT_TMP" {shlex.quote(str(result_path))}
  rm -f {shlex.quote(str(partial_path))}
else
  if [ -s "$RESULT_TMP" ]; then
    mv "$RESULT_TMP" {shlex.quote(str(partial_path))}
  else
    rm -f "$RESULT_TMP"
  fi
fi
python3 - "$CLAUDE_STATUS" "$STARTED_AT" "$FINISHED_AT" "$CLAUDE_VERSION_TEXT" <<'PY_RUNTIME'
import hashlib
import json
from pathlib import Path
import sys
status = int(sys.argv[1])
result_path = Path({str(result_path)!r})
partial_path = Path({str(partial_path)!r})
chosen = result_path if result_path.exists() else partial_path if partial_path.exists() else None
payload = {{
    "exit_status": status,
    "started_at": sys.argv[2],
    "finished_at": sys.argv[3],
    "claude_version": sys.argv[4],
    "result_path": str(chosen) if chosen else None,
    "result_sha256": hashlib.sha256(chosen.read_bytes()).hexdigest() if chosen else None,
}}
Path({str(runtime_path)!r}).write_text(json.dumps(payload, indent=2, sort_keys=True) + "\\n", encoding="utf-8")
PY_RUNTIME
set +e
python3 {shlex.quote(str(residual_lab_snapshot))} complete-run {shlex.quote(str(run_dir))} --claude-exit "$CLAUDE_STATUS"
COMPLETE_STATUS=$?
set -e
if [ -s {shlex.quote(str(stderr_path))} ]; then
  cat {shlex.quote(str(stderr_path))} >&2
fi
if [ "$CLAUDE_STATUS" -ne 0 ]; then
  exit "$CLAUDE_STATUS"
fi
exit "$COMPLETE_STATUS"
"""
    launcher.write_text(content, encoding="utf-8")
    launcher.chmod(0o700)
    return launcher



def prepare(args: argparse.Namespace) -> int:
    repo = resolve_repo(args.repo)
    if args.data_classification == "PHI_PRESENT_PROHIBITED":
        raise LabError("refusing PHI_PRESENT_PROHIBITED run")
    if not args.scope.strip():
        raise LabError("--scope must not be empty")
    coverage_relative = validated_relative_path(args.coverage, label="--coverage")
    imported_coverage = (
        resolve_imported_coverage(repo=repo, requested=args.import_coverage)
        if args.import_coverage is not None
        else None
    )
    source_head = resolve_commit(repo, args.ref)
    source_status = porcelain(repo)
    source_state_fingerprint = source_fingerprint(repo, source_status)

    state_root = (args.state_root or default_state_root()).expanduser().resolve() / repo_slug(repo)
    ensure_outside_repo(state_root, repo)
    state_root.mkdir(mode=0o700, parents=True, exist_ok=True)
    state_root.chmod(0o700)
    now = utc_now()
    base_run_id = f"{now.strftime('%Y%m%dT%H%M%SZ')}-{source_head[:10]}"
    run_dir = state_root / base_run_id
    suffix = 1
    while run_dir.exists():
        suffix += 1
        run_dir = state_root / f"{base_run_id}-{suffix}"
    worktree = run_dir / "worktree"
    artifacts = run_dir / "artifacts"
    harness = run_dir / "harness"
    case_dir = run_dir / "case"
    evidence = run_dir / "evidence"
    outputs = run_dir / "outputs"
    scratch = run_dir / "scratch"
    for directory in (artifacts, harness, case_dir, evidence, outputs, scratch):
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    run_dir.chmod(0o700)

    manifest: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "tool_version": VERSION,
        "run_id": run_dir.name,
        "status": "preparing",
        "created_at": timestamp_text(now),
        "source_repo": str(repo),
        "source_ref": args.ref,
        "source_head": source_head,
        "source_status": source_status.splitlines(),
        "source_status_sha256": sha256_bytes(source_status.encode("utf-8", errors="surrogateescape")),
        "source_worktree_fingerprint_sha256": source_state_fingerprint,
        "source_dirty_excluded": bool(source_status),
        "worktree": str(worktree),
        "artifacts": str(artifacts),
        "harness": str(harness),
        "case_dir": str(case_dir),
        "evidence": str(evidence),
        "outputs": str(outputs),
        "scratch": str(scratch),
        "scope": args.scope.strip(),
        "data_classification": args.data_classification,
        "coverage_relative": coverage_relative.as_posix(),
        "coverage_import_requested": str(imported_coverage) if imported_coverage is not None else None,
        "coverage_mode": "pending",
        "claude_model_requested": args.model,
        "max_turns": args.max_turns,
        "model_pinned": bool(args.model),
        "single_attempt_only": True,
        "harness_mode": "static-readonly-surveillance",
        "dynamic_provocation_authorized": False,
        "minimum_claude_version": ".".join(str(item) for item in MIN_CLAUDE_VERSION),
        "available_claude_tools": ["Read", "Grep", "Glob", "Edit", "Write", "Bash(casefile-agent only)"],
        "investigation_status": "not-started",
        "artifact_status": "not-validated",
    }
    write_manifest(run_dir, manifest)

    try:
        run_command(["git", "-C", str(repo), "worktree", "add", "--detach", str(worktree), source_head])
        actual_head = git(worktree, "rev-parse", "HEAD").strip()
        if actual_head != source_head:
            raise LabError(f"detached worktree HEAD mismatch: expected {source_head}, found {actual_head}")

        skill_snapshot, _doctrine, casefile_snapshot, residual_lab_snapshot = write_harness_snapshot(
            run_dir=run_dir, manifest=manifest,
        )
        init_case = [
            sys.executable,
            str(casefile_snapshot),
            "init",
            str(case_dir),
            "--repo",
            str(worktree),
            "--target-sha",
            source_head,
            "--mode",
            "nightly",
            "--scope",
            args.scope.strip(),
            "--data-classification",
            args.data_classification,
            "--actor",
            "residual-lab",
            "--session",
            run_dir.name,
            "--harness",
            "residual-lab-readonly",
        ]
        if args.model:
            init_case.extend(["--model", args.model])
        run_command(init_case)
        casefile_agent = write_casefile_agent_wrapper(
            run_dir=run_dir, casefile_snapshot=casefile_snapshot,
        )

        if imported_coverage is not None:
            coverage_path = snapshot_imported_coverage(
                source=imported_coverage, harness=harness, manifest=manifest,
            )
        else:
            committed_coverage = worktree / coverage_relative
            if committed_coverage.is_file():
                coverage_path = committed_coverage
                manifest.update(
                    {
                        "coverage_mode": "committed-worktree",
                        "coverage_snapshot": str(committed_coverage),
                        "coverage_snapshot_sha256": sha256_file(committed_coverage),
                        "coverage_target_correlation": "same committed worktree as target",
                    }
                )
            else:
                coverage_path = None
                manifest.update(
                    {
                        "coverage_mode": "missing",
                        "coverage_snapshot": None,
                        "coverage_target_correlation": "no coverage artifact supplied",
                    }
                )
        bullseye_report = run_bullseye(
            worktree=worktree,
            artifacts=artifacts,
            coverage_path=coverage_path,
            include_tests=args.include_tests,
            excludes=args.exclude,
        )
        archaeology_json, archaeology_text = build_archaeology(
            worktree=worktree,
            artifacts=artifacts,
            bullseye_report=bullseye_report,
            target_limit=args.archaeology_targets,
        )
        prompt_path = harness / "PROMPT.txt"
        prompt_path.write_text(
            build_prompt(manifest=manifest, run_dir=run_dir, casefile_agent=casefile_agent),
            encoding="utf-8",
        )
        launcher = write_readonly_launcher(
            run_dir=run_dir,
            worktree=worktree,
            prompt_path=prompt_path,
            skill_snapshot=skill_snapshot,
            casefile_agent=casefile_agent,
            residual_lab_snapshot=residual_lab_snapshot,
            max_turns=args.max_turns,
            model=args.model,
        )
        manifest.update(
            {
                "status": "ready",
                "prepared_at": timestamp_text(utc_now()),
                "casefile_agent": str(casefile_agent),
                "casefile_agent_sha256": sha256_file(casefile_agent),
                "case_context": str(case_dir / "context.json"),
                "case_snapshot": str(case_dir / "snapshot.json"),
                "report": str(outputs / "report.txt"),
                "bullseye_json_sha256": sha256_file(artifacts / "bullseye.json"),
                "archaeology_json": str(archaeology_json),
                "archaeology_json_sha256": sha256_file(archaeology_json),
                "archaeology_text": str(archaeology_text),
                "prompt": str(prompt_path),
                "prompt_sha256": sha256_file(prompt_path),
                "launcher": str(launcher),
                "launcher_sha256": sha256_file(launcher),
            }
        )
        write_manifest(run_dir, manifest)
    except BaseException as exc:
        manifest["status"] = "failed"
        manifest["failed_at"] = timestamp_text(utc_now())
        manifest["failure"] = f"{type(exc).__name__}: {exc}"
        try:
            write_manifest(run_dir, manifest)
        except BaseException:
            pass
        if worktree.exists():
            subprocess.run(
                ["git", "-C", str(repo), "worktree", "remove", "--force", str(worktree)],
                capture_output=True, text=True, check=False,
            )
        raise

    print(f"RUN_DIR={run_dir}")
    print(f"WORKTREE={worktree}")
    print(f"BULLSEYE={artifacts / 'bullseye.txt'}")
    print(f"ARCHAEOLOGY={artifacts / 'archaeology.txt'}")
    print(f"CASE_DIR={case_dir}")
    print(f"CASEFILE_AGENT={casefile_agent}")
    print(f"CONTEXT={case_dir / 'context.json'}")
    print(f"REPORT={outputs / 'report.txt'}")
    print(f"PROMPT={prompt_path}")
    print(f"LAUNCH={launcher}")
    print(f"DATA_CLASSIFICATION={args.data_classification}")
    if source_status:
        print("SOURCE_DIRTY=YES (dirty and untracked source-checkout files are excluded from the lab snapshot)")
    else:
        print("SOURCE_DIRTY=NO")
    if args.model:
        print(f"MODEL={args.model}")
    else:
        print("MODEL=UNPINNED (surveillance only; do not treat this run as benchmark evidence)")
    return 0



def complete_run(args: argparse.Namespace) -> int:
    """Validate Casefile artifacts and convert process completion into investigation status."""

    run_dir = args.run_dir.expanduser().resolve()
    manifest = load_manifest(run_dir)
    manifest["claude_exit_status"] = args.claude_exit
    manifest["completed_at"] = timestamp_text(utc_now())
    if args.claude_exit != 0:
        manifest.update(
            {
                "status": "failed",
                "artifact_status": "not-validated",
                "investigation_status": "process-failed",
            }
        )
        write_manifest(run_dir, manifest)
        print("RUN_STATUS=PROCESS_FAILED")
        return 4

    casefile = Path(manifest["casefile_snapshot"])
    case_dir = Path(manifest["case_dir"])
    validate = subprocess.run(
        [sys.executable, str(casefile), "validate", str(case_dir)],
        text=True, capture_output=True, check=False,
    )
    if validate.returncode != 0:
        manifest.update(
            {
                "status": "invalid",
                "artifact_status": "invalid",
                "investigation_status": "invalid",
                "casefile_validation_error": validate.stderr.strip() or validate.stdout.strip(),
            }
        )
        write_manifest(run_dir, manifest)
        print("RUN_STATUS=INVALID")
        if validate.stderr:
            print(validate.stderr, file=sys.stderr, end="")
        return 5

    status_process = subprocess.run(
        [sys.executable, str(casefile), "status", str(case_dir), "--json"],
        text=True, capture_output=True, check=False,
    )
    if status_process.returncode != 0:
        manifest.update(
            {
                "status": "invalid",
                "artifact_status": "invalid",
                "investigation_status": "invalid",
                "casefile_status_error": status_process.stderr.strip() or status_process.stdout.strip(),
            }
        )
        write_manifest(run_dir, manifest)
        print("RUN_STATUS=INVALID")
        return 5
    try:
        case_status = json.loads(status_process.stdout)
    except json.JSONDecodeError as exc:
        raise LabError(f"casefile status emitted invalid JSON: {exc}") from exc
    finalization = case_status.get("finalization")
    if not isinstance(finalization, dict):
        manifest.update(
            {
                "status": "incomplete",
                "artifact_status": "valid",
                "investigation_status": "not-finalized",
                "casefile_status": case_status,
            }
        )
        write_manifest(run_dir, manifest)
        print("RUN_STATUS=INCOMPLETE")
        return 6

    materialize = subprocess.run(
        [sys.executable, str(casefile), "materialize", str(case_dir)],
        text=True, capture_output=True, check=False,
    )
    report = Path(manifest["report"])
    if materialize.returncode != 0 or not report.is_file() or not report.read_text(encoding="utf-8").strip():
        manifest.update(
            {
                "status": "invalid",
                "artifact_status": "invalid",
                "investigation_status": "invalid",
                "materialization_error": materialize.stderr.strip() or materialize.stdout.strip(),
            }
        )
        write_manifest(run_dir, manifest)
        print("RUN_STATUS=INVALID")
        return 5

    manifest.update(
        {
            "status": "completed",
            "artifact_status": "valid",
            "investigation_status": finalization.get("verdict"),
            "casefile_status": case_status,
            "report_sha256": sha256_file(report),
        }
    )
    write_manifest(run_dir, manifest)
    print("RUN_STATUS=COMPLETED")
    print(f"INVESTIGATION_STATUS={str(finalization.get('verdict')).upper()}")
    print(f"REPORT={report}")
    return 0



def status(args: argparse.Namespace) -> int:
    run_dir = args.run_dir.expanduser().resolve()
    manifest = load_manifest(run_dir)
    worktree = Path(manifest["worktree"])
    payload = dict(manifest)
    if worktree.exists():
        payload["worktree_status_current"] = porcelain(worktree).splitlines()
        payload["worktree_head_current"] = git(worktree, "rev-parse", "HEAD").strip()
        payload["target_head_matches"] = payload["worktree_head_current"] == manifest["source_head"]
    else:
        payload["worktree_status_current"] = None
        payload["worktree_head_current"] = None
        payload["target_head_matches"] = None

    casefile = Path(manifest.get("casefile_snapshot", Path(manifest["harness"]) / "casefile.py"))
    case_dir = Path(manifest["case_dir"])
    if casefile.is_file() and (case_dir / "manifest.json").is_file():
        command = [sys.executable, str(casefile), "status", str(case_dir), "--json"]
        if not worktree.exists():
            command.append("--no-target-check")
        case_status = subprocess.run(command, text=True, capture_output=True, check=False)
        try:
            payload["casefile"] = json.loads(case_status.stdout) if case_status.stdout.strip() else None
        except json.JSONDecodeError:
            payload["casefile"] = None
        payload["casefile_status_exit"] = case_status.returncode
        payload["casefile_status_error"] = case_status.stderr.strip() or None
    else:
        payload["casefile"] = None
        payload["casefile_status_exit"] = None
        payload["casefile_status_error"] = "casefile snapshot or manifest missing"
    print(json.dumps(payload, indent=2, sort_keys=True))
    return 0


def archive_untracked(*, worktree: Path, output_path: Path) -> None:
    raw_paths = git_bytes(worktree, "ls-files", "--others", "--exclude-standard", "-z")
    paths = [Path(os.fsdecode(part)) for part in raw_paths.split(b"\0") if part]
    if not paths:
        return
    with tarfile.open(output_path, "w:gz", dereference=False) as archive:
        for relative in sorted(paths, key=lambda item: item.as_posix()):
            safe = validated_relative_path(relative, label="untracked lab path")
            absolute = worktree / safe
            if absolute.exists() or absolute.is_symlink():
                archive.add(absolute, arcname=safe.as_posix(), recursive=False)


def close(args: argparse.Namespace) -> int:
    run_dir = args.run_dir.expanduser().resolve()
    manifest = load_manifest(run_dir)
    if manifest.get("status") == "closed":
        print(f"ALREADY_CLOSED={run_dir}")
        return 0

    repo = resolve_repo(Path(manifest["source_repo"]))
    if repo != Path(manifest["source_repo"]).resolve():
        raise LabError(f"source repository root changed: {manifest['source_repo']} -> {repo}")
    worktree = Path(manifest["worktree"])
    if worktree.exists():
        current_head = git(worktree, "rev-parse", "HEAD").strip()
        if current_head != manifest["source_head"]:
            raise LabError(
                f"lab worktree HEAD changed; refusing removal: expected {manifest['source_head']}, found {current_head}"
            )
        worktree_status = porcelain(worktree)
        if worktree_status and not args.discard_lab_changes:
            raise LabError(
                "lab worktree has changes; inspect them or rerun with --discard-lab-changes:\n"
                + worktree_status
            )
        if worktree_status:
            artifacts = Path(manifest["artifacts"])
            (artifacts / "discarded-worktree-status.txt").write_text(worktree_status, encoding="utf-8")
            tracked_diff = git(worktree, "diff", "--binary", "--no-ext-diff", "--no-textconv", "HEAD", "--")
            (artifacts / "discarded-tracked.patch").write_text(tracked_diff, encoding="utf-8")
            archive_untracked(worktree=worktree, output_path=artifacts / "discarded-untracked.tar.gz")
        run_command(["git", "-C", str(repo), "worktree", "remove", "--force", str(worktree)])

    manifest["preclose_status"] = manifest.get("status")
    manifest["status"] = "closed"
    manifest["closed_at"] = timestamp_text(utc_now())
    write_manifest(run_dir, manifest)
    print(f"CLOSED={run_dir}")
    return 0


def positive_int(value: str) -> int:
    try:
        parsed = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be an integer") from exc
    if parsed < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return parsed


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="residual-lab",
        description="Create and manage detached, evidence-preserving worktrees for Residual Investigator runs.",
    )
    parser.add_argument("--version", action="version", version=f"residual-lab {VERSION}")
    subparsers = parser.add_subparsers(dest="command", required=True)

    prepare_parser = subparsers.add_parser("prepare", help="create a detached lab worktree and static surveillance artifacts")
    prepare_parser.add_argument("--repo", type=Path, default=Path.cwd(), help="source Git repository")
    prepare_parser.add_argument("--ref", default="HEAD", help="committed ref to audit (default: HEAD)")
    prepare_parser.add_argument("--scope", required=True, help="exact bounded subsystem or boundary to audit")
    prepare_parser.add_argument(
        "--data-classification",
        choices=sorted(DATA_CLASSIFICATIONS),
        required=True,
        help="operator-declared source-data classification; PHI_PRESENT_PROHIBITED is refused",
    )
    prepare_parser.add_argument("--state-root", type=Path, help="state root; must be outside the repository")
    prepare_parser.add_argument(
        "--coverage",
        type=Path,
        default=Path("coverage.json"),
        help="coverage JSON path relative to the detached worktree (default: coverage.json)",
    )
    prepare_parser.add_argument(
        "--import-coverage",
        type=Path,
        help=(
            "snapshot an existing coverage JSON file into the run; relative paths resolve from the source "
            "repository, and target-SHA correlation remains caller-asserted"
        ),
    )
    prepare_parser.add_argument("--include-tests", action="store_true", help="include test paths in Bullseye")
    prepare_parser.add_argument("--exclude", action="append", default=[], metavar="GLOB")
    prepare_parser.add_argument(
        "--archaeology-targets",
        type=positive_int,
        default=DEFAULT_ARCHAEOLOGY_TARGETS,
        help=f"number of Bullseye targets to precompute Git evidence for (default: {DEFAULT_ARCHAEOLOGY_TARGETS})",
    )
    prepare_parser.add_argument(
        "--max-turns",
        type=positive_int,
        default=DEFAULT_MAX_TURNS,
        help=f"Claude print-mode runaway guard, not a finding quota (default: {DEFAULT_MAX_TURNS})",
    )
    prepare_parser.add_argument(
        "--model",
        help="exact Claude model ID to pin; omit only for operational surveillance, never benchmark evidence",
    )
    prepare_parser.set_defaults(handler=prepare)

    complete_parser = subparsers.add_parser(
        "complete-run",
        help="validate Casefile and derive completed, incomplete, invalid, or failed run status",
    )
    complete_parser.add_argument("run_dir", type=Path)
    complete_parser.add_argument("--claude-exit", type=int, required=True)
    complete_parser.set_defaults(handler=complete_run)

    status_parser = subparsers.add_parser("status", help="show manifest and current lab worktree state")
    status_parser.add_argument("run_dir", type=Path)
    status_parser.set_defaults(handler=status)

    close_parser = subparsers.add_parser("close", help="remove the detached worktree and close the run")
    close_parser.add_argument("run_dir", type=Path)
    close_parser.add_argument(
        "--discard-lab-changes",
        action="store_true",
        help="archive tracked patch, untracked files, and status before force-removing a dirty lab worktree",
    )
    close_parser.set_defaults(handler=close)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(sys.argv[1:] if argv is None else argv)
    return args.handler(args)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except LabError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(2)
