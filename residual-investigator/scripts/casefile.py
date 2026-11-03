#!/usr/bin/env python3
"""Append-only evidence compiler for Residual Investigator cases."""

from __future__ import annotations

import argparse
from contextlib import contextmanager
import datetime as dt
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shlex
import subprocess
import sys
import time
from typing import Any, Iterable, Sequence


VERSION = "1.0.0"
SCHEMA_VERSION = 1
MANIFEST_SCHEMA_VERSION = 1
SHA_RE = re.compile(r"^[0-9a-f]{40,64}$")
ARTIFACT_ID_RE = re.compile(r"^A-[0-9a-f]{64}$")
EVENT_ID_RE = re.compile(r"^EV-\d{6,}$")
OBJECT_ID_RE = re.compile(r"^(?:SYM|XC|X|H|P|O|CL|CF|EX|G)-\d{3,}$")
SENSITIVE_PATH_RE = re.compile(
    r"(?:^|/)(?:\.env(?:\..*)?|id_(?:rsa|dsa|ecdsa|ed25519)(?:\.pub)?|"
    r"credentials?(?:\.[^/]*)?|secrets?(?:\.[^/]*)?|[^/]+\.(?:pem|key|p12|pfx))$",
    re.IGNORECASE,
)

DATA_CLASSIFICATIONS = {
    "PUBLIC_CODE",
    "PRIVATE_CODE_NO_PHI",
    "PHI_ADJACENT_NO_PATIENT_DATA",
    "PHI_PRESENT_PROHIBITED",
}
MODES = {"incident", "audit", "nightly"}
EVENT_TYPES = {
    "case_initialized",
    "scope_declared",
    "symptom_recorded",
    "artifact_captured",
    "expectation_asserted",
    "expectation_checked",
    "hypothesis_opened",
    "probe_planned",
    "probe_executed",
    "observation_recorded",
    "claim_supported",
    "claim_falsified",
    "exclusion_asserted",
    "gap_opened",
    "gap_closed",
    "claim_retracted",
    "finalization_requested",
}
RECORDABLE_EVENT_TYPES = {
    "symptom_recorded",
    "expectation_asserted",
    "expectation_checked",
    "hypothesis_opened",
    "probe_planned",
    "observation_recorded",
    "claim_supported",
    "claim_falsified",
    "exclusion_asserted",
    "gap_opened",
}
OBJECT_FIELDS = {
    "symptom_recorded": ("symptom_id", "SYM"),
    "expectation_asserted": ("expectation_id", "X"),
    "expectation_checked": ("check_id", "XC"),
    "hypothesis_opened": ("hypothesis_id", "H"),
    "probe_planned": ("probe_id", "P"),
    "observation_recorded": ("observation_id", "O"),
    "claim_supported": ("claim_id", "CL"),
    "claim_falsified": ("falsification_id", "CF"),
    "exclusion_asserted": ("exclusion_id", "EX"),
    "gap_opened": ("gap_id", "G"),
}
ARTIFACT_KINDS = {"source", "query", "command-output", "command-receipt", "runtime", "log", "other"}
OUTPUT_POLICIES = {"capture", "hash-only"}
PROBE_PHASES = {"baseline", "intervention", "restoration", "control"}
OBSERVED_STATES = {"failure", "success", "other"}
FINAL_VERDICTS = {"confirmed", "abstained", "clear-bounded"}


class CaseError(RuntimeError):
    """Raised for invalid case state or user-correctable input."""


class CaseValidationError(CaseError):
    """Raised when a case violates its deterministic contract."""

    def __init__(self, errors: Sequence[str]) -> None:
        self.errors = list(errors)
        super().__init__("case validation failed:\n" + "\n".join(f"- {item}" for item in errors))


def utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def canonical_json_bytes(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def atomic_write_bytes(path: Path, data: bytes) -> None:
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


def atomic_write_json(path: Path, value: Any) -> None:
    atomic_write_bytes(path, json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True).encode("utf-8") + b"\n")


def resolve_repo(raw: str | Path) -> Path:
    path = Path(raw).expanduser().resolve()
    process = subprocess.run(
        ["git", "-C", str(path), "rev-parse", "--show-toplevel"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        check=False,
    )
    if process.returncode != 0:
        raise CaseError(f"not a Git repository: {path}\n{process.stderr.strip()}")
    return Path(process.stdout.strip()).resolve()


def resolve_commit(repo: Path, ref: str) -> str:
    process = subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "--verify", f"{ref}^{{commit}}"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        check=False,
    )
    if process.returncode != 0:
        raise CaseError(f"cannot resolve commit {ref!r}: {process.stderr.strip()}")
    value = process.stdout.strip()
    if not SHA_RE.fullmatch(value):
        raise CaseError(f"invalid resolved commit: {value!r}")
    return value


def repository_status(repo: Path) -> str:
    """Return non-ignored tracked and untracked worktree changes."""

    process = subprocess.run(
        ["git", "-C", str(repo), "status", "--porcelain=v1", "--untracked-files=all"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        check=False,
    )
    if process.returncode != 0:
        raise CaseError(f"cannot inspect repository status: {process.stderr.strip()}")
    return process.stdout


def git_source_bytes(repo: Path, target_sha: str, relative: str) -> bytes:
    """Read one file exactly from the frozen Git target."""

    candidate = Path(relative)
    if candidate.is_absolute() or not candidate.parts or any(part in {"", ".", ".."} for part in candidate.parts):
        raise CaseError(f"invalid repository-relative source path: {relative!r}")
    process = subprocess.run(
        ["git", "-C", str(repo), "show", f"{target_sha}:{candidate.as_posix()}"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    if process.returncode != 0:
        stderr = process.stderr.decode("utf-8", errors="replace").strip()
        raise CaseError(f"cannot read {candidate.as_posix()} at {target_sha[:12]}: {stderr}")
    return process.stdout


def ensure_outside(path: Path, parent: Path, *, label: str) -> None:
    try:
        path.resolve().relative_to(parent.resolve())
    except ValueError:
        return
    raise CaseError(f"{label} must live outside the target repository: {path}")


def ensure_within(path: Path, roots: Sequence[Path], *, label: str) -> None:
    resolved = path.resolve()
    for root in roots:
        try:
            resolved.relative_to(root.resolve())
            return
        except ValueError:
            continue
    raise CaseError(f"{label} is outside allowed roots: {resolved}")


def case_paths(case_dir: Path) -> dict[str, Path]:
    root = case_dir.expanduser().resolve()
    return {
        "case_dir": root,
        "manifest": root / "manifest.json",
        "events": root / "events.jsonl",
        "snapshot": root / "snapshot.json",
        "validation": root / "validation.json",
        "context": root / "context.json",
        "lock": root / ".casefile.lock",
    }


@contextmanager
def case_lock(case_dir: Path, *, exclusive: bool) -> Iterable[None]:
    paths = case_paths(case_dir)
    paths["case_dir"].mkdir(parents=True, exist_ok=True)
    descriptor = os.open(paths["lock"], os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(descriptor, fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH)
        yield
    finally:
        fcntl.flock(descriptor, fcntl.LOCK_UN)
        os.close(descriptor)


def load_json_object(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise CaseError(f"file does not exist: {path}") from exc
    except json.JSONDecodeError as exc:
        raise CaseError(f"invalid JSON at {path}:{exc.lineno}:{exc.colno}") from exc
    if not isinstance(value, dict):
        raise CaseError(f"JSON root must be an object: {path}")
    return value


def validate_manifest(manifest: dict[str, Any], *, case_dir: Path) -> list[str]:
    errors: list[str] = []
    paths = case_paths(case_dir)
    if manifest.get("schema_version") != MANIFEST_SCHEMA_VERSION:
        errors.append(f"manifest.schema_version must equal {MANIFEST_SCHEMA_VERSION}")
    for field in ("case_id", "repo_root", "target_sha", "mode", "scope", "data_classification", "evidence_root", "outputs_root", "scratch_root"):
        if not isinstance(manifest.get(field), str) or not manifest[field]:
            errors.append(f"manifest.{field} must be a non-empty string")
    if isinstance(manifest.get("target_sha"), str) and not SHA_RE.fullmatch(manifest["target_sha"]):
        errors.append("manifest.target_sha must be a full commit SHA")
    if manifest.get("mode") not in MODES:
        errors.append(f"manifest.mode must be one of {sorted(MODES)}")
    if manifest.get("data_classification") not in DATA_CLASSIFICATIONS:
        errors.append(f"manifest.data_classification must be one of {sorted(DATA_CLASSIFICATIONS)}")
    if manifest.get("data_classification") == "PHI_PRESENT_PROHIBITED":
        errors.append("PHI_PRESENT_PROHIBITED cases cannot be initialized or processed")
    if manifest.get("case_dir") != str(paths["case_dir"]):
        errors.append("manifest.case_dir does not match requested case directory")
    if isinstance(manifest.get("evidence_root"), str):
        expected = paths["case_dir"].parent / "evidence" / "sha256"
        if Path(manifest["evidence_root"]).expanduser().resolve() != expected.resolve():
            errors.append("manifest.evidence_root escapes the case run")
    if isinstance(manifest.get("outputs_root"), str):
        expected = paths["case_dir"].parent / "outputs"
        if Path(manifest["outputs_root"]).expanduser().resolve() != expected.resolve():
            errors.append("manifest.outputs_root escapes the case run")
    if isinstance(manifest.get("scratch_root"), str):
        expected = paths["case_dir"].parent / "scratch"
        if Path(manifest["scratch_root"]).expanduser().resolve() != expected.resolve():
            errors.append("manifest.scratch_root escapes the case run")
    return errors


def load_manifest(case_dir: Path) -> dict[str, Any]:
    paths = case_paths(case_dir)
    manifest = load_json_object(paths["manifest"])
    errors = validate_manifest(manifest, case_dir=paths["case_dir"])
    if errors:
        raise CaseValidationError(errors)
    return manifest


def actor_payload(args: argparse.Namespace, manifest: dict[str, Any]) -> dict[str, Any]:
    default = manifest.get("default_actor", {})
    if not isinstance(default, dict):
        default = {}
    return {
        "actor_id": getattr(args, "actor", None) or default.get("actor_id") or "unknown",
        "session_id": getattr(args, "session", None) or default.get("session_id") or "unknown",
        "model": getattr(args, "model", None) or default.get("model"),
        "harness": getattr(args, "harness", None) or default.get("harness") or "manual",
    }


def event_hash(event: dict[str, Any]) -> str:
    payload = {key: value for key, value in event.items() if key != "event_sha256"}
    return sha256_bytes(canonical_json_bytes(payload))


def load_events_unlocked(case_dir: Path) -> list[dict[str, Any]]:
    path = case_paths(case_dir)["events"]
    if not path.exists():
        return []
    events: list[dict[str, Any]] = []
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        raise CaseError(f"cannot read event log {path}: {exc}") from exc
    for line_number, raw in enumerate(lines, start=1):
        if not raw.strip():
            raise CaseError(f"blank line in event log at line {line_number}")
        try:
            value = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise CaseError(f"invalid event JSON at {path}:{line_number}:{exc.colno}") from exc
        if not isinstance(value, dict):
            raise CaseError(f"event line {line_number} is not an object")
        events.append(value)
    return events


def build_event(
    manifest: dict[str, Any],
    events: Sequence[dict[str, Any]],
    *,
    event_type: str,
    payload: dict[str, Any],
    artifact_refs: Sequence[str],
    actor: dict[str, Any],
) -> dict[str, Any]:
    """Build one hash-chained event without mutating storage."""

    if event_type not in EVENT_TYPES:
        raise CaseError(f"unsupported event type: {event_type}")
    sequence = len(events) + 1
    previous = events[-1]["event_sha256"] if events else None
    event: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "event_id": f"EV-{sequence:06d}",
        "sequence": sequence,
        "case_id": manifest["case_id"],
        "event_type": event_type,
        "target_sha": manifest["target_sha"],
        "actor": actor,
        "created_at": utc_now(),
        "previous_event_sha256": previous,
        "payload": payload,
        "artifact_refs": list(artifact_refs),
    }
    event["event_sha256"] = event_hash(event)
    return event


def append_event_unlocked(
    case_dir: Path,
    manifest: dict[str, Any],
    events: list[dict[str, Any]],
    *,
    event_type: str,
    payload: dict[str, Any],
    artifact_refs: Sequence[str],
    actor: dict[str, Any],
) -> dict[str, Any]:
    event = build_event(
        manifest, events, event_type=event_type, payload=payload,
        artifact_refs=artifact_refs, actor=actor,
    )
    path = case_paths(case_dir)["events"]
    path.parent.mkdir(parents=True, exist_ok=True)
    encoded = canonical_json_bytes(event) + b"\n"
    with path.open("ab") as handle:
        os.chmod(path, 0o600)
        handle.write(encoded)
        handle.flush()
        os.fsync(handle.fileno())
    events.append(event)
    return event


def event_objects(events: Sequence[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    for event in events:
        payload = event.get("payload")
        if not isinstance(payload, dict):
            continue
        event_type = str(event.get("event_type"))
        object_spec = OBJECT_FIELDS.get(event_type)
        if object_spec is not None:
            field, _prefix = object_spec
            identifier = payload.get(field)
            if isinstance(identifier, str):
                result[identifier] = event
        if event_type == "artifact_captured":
            identifier = payload.get("artifact_id")
            if isinstance(identifier, str):
                result[identifier] = event
    return result


def next_object_id(events: Sequence[dict[str, Any]], prefix: str) -> str:
    highest = 0
    pattern = re.compile(rf"^{re.escape(prefix)}-(\d+)$")
    for identifier in event_objects(events):
        match = pattern.fullmatch(identifier)
        if match:
            highest = max(highest, int(match.group(1)))
    return f"{prefix}-{highest + 1:03d}"


def artifact_events(events: Sequence[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    for event in events:
        if event.get("event_type") != "artifact_captured":
            continue
        payload = event.get("payload")
        if isinstance(payload, dict) and isinstance(payload.get("artifact_id"), str):
            result[payload["artifact_id"]] = event
    return result


def artifact_kinds(refs: Sequence[str], events: Sequence[dict[str, Any]]) -> dict[str, str]:
    """Return artifact kinds for known references."""

    known = artifact_events(events)
    result: dict[str, str] = {}
    for ref in refs:
        event = known.get(ref)
        payload = event.get("payload") if isinstance(event, dict) else None
        if isinstance(payload, dict) and isinstance(payload.get("kind"), str):
            result[ref] = payload["kind"]
    return result


def validate_artifact_refs(refs: Sequence[str], events: Sequence[dict[str, Any]], *, context: str) -> None:
    known = artifact_events(events)
    unknown = [ref for ref in refs if ref not in known]
    if unknown:
        raise CaseError(f"{context} references unknown artifacts: {', '.join(unknown)}")


def parse_payload(args: argparse.Namespace) -> dict[str, Any]:
    if getattr(args, "payload_json", None) is not None:
        try:
            value = json.loads(args.payload_json)
        except json.JSONDecodeError as exc:
            raise CaseError(f"invalid --payload-json: {exc}") from exc
    else:
        raw = args.payload
        try:
            if raw == "-":
                value = json.load(sys.stdin)
            else:
                value = json.loads(Path(raw).expanduser().read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise CaseError(f"cannot read payload {raw}: {exc}") from exc
    if not isinstance(value, dict):
        raise CaseError("payload must be one JSON object")
    return value


def require_text(payload: dict[str, Any], key: str, errors: list[str]) -> str | None:
    value = payload.get(key)
    if not isinstance(value, str) or not value.strip():
        errors.append(f"payload.{key} must be a non-empty string")
        return None
    return value


def require_string_list(payload: dict[str, Any], key: str, errors: list[str], *, nonempty: bool) -> list[str]:
    value = payload.get(key)
    if not isinstance(value, list) or not all(isinstance(item, str) and item for item in value):
        errors.append(f"payload.{key} must be a string array")
        return []
    if nonempty and not value:
        errors.append(f"payload.{key} must not be empty")
    return value


def active_retractions(events: Sequence[dict[str, Any]]) -> set[str]:
    result: set[str] = set()
    for event in events:
        if event.get("event_type") == "claim_retracted":
            payload = event.get("payload")
            if isinstance(payload, dict) and isinstance(payload.get("target_id"), str):
                result.add(payload["target_id"])
    return result


def active_closed_gaps(events: Sequence[dict[str, Any]]) -> set[str]:
    result: set[str] = set()
    for event in events:
        if event.get("event_type") == "gap_closed":
            payload = event.get("payload")
            if isinstance(payload, dict) and isinstance(payload.get("gap_id"), str):
                result.add(payload["gap_id"])
    return result


def falsified_targets(events: Sequence[dict[str, Any]]) -> set[str]:
    result: set[str] = set()
    retracted = active_retractions(events)
    for event in events:
        if event.get("event_id") in retracted or event.get("event_type") != "claim_falsified":
            continue
        payload = event.get("payload")
        if isinstance(payload, dict) and isinstance(payload.get("target_id"), str):
            result.add(payload["target_id"])
    return result


def active_semantic_events(events: Sequence[dict[str, Any]], event_type: str) -> list[dict[str, Any]]:
    retracted = active_retractions(events)
    result: list[dict[str, Any]] = []
    for event in events:
        payload = event.get("payload")
        identifiers = []
        if isinstance(payload, dict):
            identifiers = [value for key, value in payload.items() if key.endswith("_id") and isinstance(value, str)]
        if event.get("event_id") in retracted or any(identifier in retracted for identifier in identifiers):
            continue
        if event.get("event_type") == event_type:
            result.append(event)
    return result


def validate_record_payload(
    event_type: str,
    payload: dict[str, Any],
    artifact_refs: Sequence[str],
    events: Sequence[dict[str, Any]],
) -> list[str]:
    errors: list[str] = []
    objects = event_objects(events)
    hypotheses = {key for key in objects if key.startswith("H-")}
    expectations = {key for key in objects if key.startswith("X-")}
    probes = {key for key in objects if key.startswith("P-")}

    if event_type == "symptom_recorded":
        require_text(payload, "text", errors)
    elif event_type == "expectation_asserted":
        if payload.get("source_kind") not in {"contract", "sibling", "paired-op", "state-machine", "prose"}:
            errors.append("payload.source_kind is invalid")
        require_text(payload, "text", errors)
        require_text(payload, "target", errors)
        if not artifact_refs:
            errors.append("expectation_asserted requires artifact evidence")
        elif "source" not in set(artifact_kinds(artifact_refs, events).values()):
            errors.append("expectation_asserted requires a mechanically captured source artifact")
    elif event_type == "expectation_checked":
        expectation_id = payload.get("expectation_id")
        if expectation_id not in expectations:
            errors.append("payload.expectation_id must reference an existing expectation")
        if payload.get("result") not in {"matched", "mismatch", "unproven"}:
            errors.append("payload.result is invalid")
        require_text(payload, "text", errors)
        if not artifact_refs:
            errors.append("expectation_checked requires artifact evidence")
    elif event_type == "hypothesis_opened":
        require_text(payload, "text", errors)
        require_text(payload, "mechanism", errors)
    elif event_type == "probe_planned":
        require_text(payload, "question", errors)
        predictions = payload.get("predictions")
        if not isinstance(predictions, dict) or not predictions:
            errors.append("payload.predictions must be a non-empty object keyed by hypothesis ID")
        else:
            unknown = sorted(set(predictions) - hypotheses)
            if unknown:
                errors.append(f"payload.predictions references unknown hypotheses: {', '.join(unknown)}")
            for key, value in predictions.items():
                if not isinstance(value, str) or not value.strip():
                    errors.append(f"payload.predictions[{key!r}] must be non-empty text")
            if len(predictions) == 1:
                require_text(payload, "single_hypothesis_reason", errors)
    elif event_type == "observation_recorded":
        kind = payload.get("kind")
        if kind not in {"contradiction", "reachability", "behavior"}:
            errors.append("payload.kind is invalid")
        require_text(payload, "text", errors)
        hypothesis_ids = require_string_list(payload, "hypothesis_ids", errors, nonempty=kind in {"contradiction", "reachability"})
        unknown = sorted(set(hypothesis_ids) - hypotheses)
        if unknown:
            errors.append(f"payload.hypothesis_ids references unknown hypotheses: {', '.join(unknown)}")
        if kind == "contradiction":
            expectation_id = payload.get("expectation_id")
            if expectation_id not in expectations:
                errors.append("payload.expectation_id must reference an existing expectation")
        if not artifact_refs:
            errors.append("observation_recorded requires artifact evidence")
    elif event_type == "claim_supported":
        if payload.get("hypothesis_id") not in hypotheses:
            errors.append("payload.hypothesis_id must reference an existing hypothesis")
        if payload.get("claim_kind") not in {"localization", "mechanism", "impact"}:
            errors.append("payload.claim_kind is invalid")
        require_text(payload, "text", errors)
        if not artifact_refs:
            errors.append("claim_supported requires artifact evidence")
    elif event_type == "claim_falsified":
        target_id = payload.get("target_id")
        if not isinstance(target_id, str) or target_id not in objects:
            errors.append("payload.target_id must reference an existing object")
        require_text(payload, "reason", errors)
        if not artifact_refs:
            errors.append("claim_falsified requires artifact evidence")
    elif event_type == "exclusion_asserted":
        require_text(payload, "region", errors)
        if payload.get("strength") not in {"lexical", "static", "dynamic"}:
            errors.append("payload.strength is invalid")
        require_string_list(payload, "probes", errors, nonempty=True)
        require_string_list(payload, "caveats", errors, nonempty=False)
        if not artifact_refs:
            errors.append("exclusion_asserted requires artifact evidence")
    elif event_type == "gap_opened":
        for key in ("surface", "reason", "consequence", "next_probe"):
            require_text(payload, key, errors)
        if not isinstance(payload.get("blocking", True), bool):
            errors.append("payload.blocking must be boolean")
    else:
        errors.append(f"event type cannot be recorded through record: {event_type}")
    return errors


def validate_event_log(
    manifest: dict[str, Any],
    events: Sequence[dict[str, Any]],
    *,
    verify_artifacts: bool,
) -> list[str]:
    errors: list[str] = []
    previous: str | None = None
    known_objects: set[str] = set()
    known_artifacts: set[str] = set()
    closed_gaps: set[str] = set()
    retracted: set[str] = set()
    evidence_root = Path(manifest["evidence_root"]).resolve()

    for index, event in enumerate(events, start=1):
        path = f"events[{index - 1}]"
        if event.get("schema_version") != SCHEMA_VERSION:
            errors.append(f"{path}.schema_version must equal {SCHEMA_VERSION}")
        if event.get("event_id") != f"EV-{index:06d}":
            errors.append(f"{path}.event_id does not match sequence")
        if event.get("sequence") != index:
            errors.append(f"{path}.sequence must equal {index}")
        if event.get("case_id") != manifest["case_id"]:
            errors.append(f"{path}.case_id does not match manifest")
        if event.get("target_sha") != manifest["target_sha"]:
            errors.append(f"{path}.target_sha does not match manifest")
        if event.get("event_type") not in EVENT_TYPES:
            errors.append(f"{path}.event_type is unsupported")
        if event.get("previous_event_sha256") != previous:
            errors.append(f"{path}.previous_event_sha256 breaks the event chain")
        if event.get("event_sha256") != event_hash(event):
            errors.append(f"{path}.event_sha256 does not match event content")
        if not isinstance(event.get("actor"), dict):
            errors.append(f"{path}.actor must be an object")
        if not isinstance(event.get("payload"), dict):
            errors.append(f"{path}.payload must be an object")
            payload: dict[str, Any] = {}
        else:
            payload = event["payload"]
        refs = event.get("artifact_refs")
        if not isinstance(refs, list) or not all(isinstance(ref, str) for ref in refs):
            errors.append(f"{path}.artifact_refs must be a string array")
            refs = []
        unknown_refs = sorted(set(refs) - known_artifacts)
        if unknown_refs:
            errors.append(f"{path}.artifact_refs contains unknown or forward refs: {', '.join(unknown_refs)}")

        event_type = event.get("event_type")
        if event_type == "artifact_captured":
            artifact_id = payload.get("artifact_id")
            digest = payload.get("sha256")
            storage_path = payload.get("storage_path")
            if not isinstance(artifact_id, str) or not ARTIFACT_ID_RE.fullmatch(artifact_id):
                errors.append(f"{path}.payload.artifact_id is invalid")
            elif artifact_id in known_artifacts:
                errors.append(f"duplicate artifact ID: {artifact_id}")
            else:
                known_artifacts.add(artifact_id)
            if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
                errors.append(f"{path}.payload.sha256 is invalid")
            artifact_kind = payload.get("kind")
            if artifact_kind not in ARTIFACT_KINDS:
                errors.append(f"{path}.payload.kind is invalid")
            source_relative: str | None = None
            if artifact_kind == "source":
                metadata = payload.get("metadata")
                if not isinstance(metadata, dict):
                    errors.append(f"{path}.payload.metadata must be an object")
                else:
                    captured_path = metadata.get("captured_path")
                    repo_relative = metadata.get("repo_relative")
                    metadata_sha = metadata.get("target_sha")
                    if not isinstance(captured_path, str) or not captured_path:
                        errors.append(f"{path}.payload.metadata.captured_path is required for source artifacts")
                    if not isinstance(repo_relative, str) or not repo_relative:
                        errors.append(f"{path}.payload.metadata.repo_relative is required for source artifacts")
                    else:
                        relative_path = Path(repo_relative)
                        if relative_path.is_absolute() or any(part in {"", ".", ".."} for part in relative_path.parts):
                            errors.append(f"{path}.payload.metadata.repo_relative is unsafe")
                        else:
                            source_relative = relative_path.as_posix()
                            expected_path = (Path(manifest["repo_root"]).resolve() / relative_path).resolve()
                            if isinstance(captured_path, str) and Path(captured_path).expanduser().resolve() != expected_path:
                                errors.append(f"{path}.payload.metadata.captured_path does not match repo_relative")
                    if metadata_sha != manifest["target_sha"]:
                        errors.append(f"{path}.payload.metadata.target_sha does not match manifest")
            byte_count = payload.get("byte_count")
            if not isinstance(byte_count, int) or byte_count < 0:
                errors.append(f"{path}.payload.byte_count must be non-negative")
            if not isinstance(storage_path, str):
                errors.append(f"{path}.payload.storage_path must be a string")
            else:
                stored = Path(storage_path).expanduser().resolve()
                try:
                    stored.relative_to(evidence_root)
                except ValueError:
                    errors.append(f"{path}.payload.storage_path escapes evidence root")
                if verify_artifacts:
                    if not stored.is_file():
                        errors.append(f"{path}.artifact file is missing: {stored}")
                    else:
                        stored_bytes = stored.read_bytes()
                        actual = sha256_bytes(stored_bytes)
                        if actual != digest:
                            errors.append(f"{path}.artifact digest mismatch")
                        if isinstance(byte_count, int) and len(stored_bytes) != byte_count:
                            errors.append(f"{path}.artifact byte_count mismatch")
                        if artifact_kind == "source" and source_relative is not None:
                            try:
                                target_bytes = git_source_bytes(
                                    Path(manifest["repo_root"]).resolve(),
                                    manifest["target_sha"],
                                    source_relative,
                                )
                            except CaseError as exc:
                                errors.append(f"{path}.source target verification failed: {exc}")
                            else:
                                if target_bytes != stored_bytes:
                                    errors.append(
                                        f"{path}.source artifact does not match {manifest['target_sha'][:12]}:{source_relative}"
                                    )
        else:
            object_spec = OBJECT_FIELDS.get(str(event_type))
            if object_spec is not None:
                field, _prefix = object_spec
                identifier = payload.get(field)
                if not isinstance(identifier, str) or not OBJECT_ID_RE.fullmatch(identifier):
                    errors.append(f"{path}.payload.{field} is invalid")
                elif identifier in known_objects:
                    errors.append(f"duplicate object ID: {identifier}")
                else:
                    known_objects.add(identifier)

        if event_type in RECORDABLE_EVENT_TYPES:
            errors.extend(
                f"{path}: {item}"
                for item in validate_record_payload(event_type, payload, refs, events[: index - 1])
            )
        elif event_type == "case_initialized":
            if index != 1:
                errors.append("case_initialized must be the first event")
        elif event_type == "scope_declared":
            if index != 2:
                errors.append("scope_declared must be the second event")
            require_text(payload, "scope", errors)
        elif event_type == "probe_executed":
            probe_id = payload.get("probe_id")
            hypothesis_id = payload.get("hypothesis_id")
            if probe_id not in known_objects or not str(probe_id).startswith("P-"):
                errors.append(f"{path}.payload.probe_id must reference an existing probe")
            if hypothesis_id not in known_objects or not str(hypothesis_id).startswith("H-"):
                errors.append(f"{path}.payload.hypothesis_id must reference an existing hypothesis")
            if payload.get("phase") not in PROBE_PHASES:
                errors.append(f"{path}.payload.phase is invalid")
            if payload.get("observed_state") not in OBSERVED_STATES:
                errors.append(f"{path}.payload.observed_state is invalid")
            if not isinstance(payload.get("execution_ok"), bool):
                errors.append(f"{path}.payload.execution_ok must be boolean")
            require_text(payload, "oracle", errors)
            require_text(payload, "repetition_key", errors)
            if payload.get("phase") in {"intervention", "restoration"}:
                require_text(payload, "counterfactual_group", errors)
            if not refs:
                errors.append(f"{path}.probe_executed requires a command receipt artifact")
        elif event_type == "gap_closed":
            gap_id = payload.get("gap_id")
            if gap_id not in known_objects or not str(gap_id).startswith("G-"):
                errors.append(f"{path}.payload.gap_id must reference an existing gap")
            elif gap_id in closed_gaps:
                errors.append(f"gap already closed: {gap_id}")
            else:
                closed_gaps.add(str(gap_id))
            require_text(payload, "reason", errors)
            if not refs:
                errors.append(f"{path}.gap_closed requires artifact evidence")
        elif event_type == "claim_retracted":
            target_id = payload.get("target_id")
            valid_target = target_id in known_objects or target_id in known_artifacts or any(
                prior.get("event_id") == target_id for prior in events[: index - 1]
            )
            if not valid_target:
                errors.append(f"{path}.payload.target_id must reference an earlier object, artifact, or event")
            elif target_id in retracted:
                errors.append(f"target already retracted: {target_id}")
            else:
                retracted.add(str(target_id))
            require_text(payload, "reason", errors)
        elif event_type == "finalization_requested":
            if payload.get("verdict") not in FINAL_VERDICTS:
                errors.append(f"{path}.payload.verdict is invalid")
            require_text(payload, "summary", errors)

        previous = event.get("event_sha256") if isinstance(event.get("event_sha256"), str) else None

    active_finalizations = [
        event for event in events
        if event.get("event_type") == "finalization_requested"
        and event.get("event_id") not in retracted
    ]
    if len(active_finalizations) > 1:
        errors.append("case has more than one active finalization")
    if active_finalizations:
        final_event_id = active_finalizations[-1].get("event_id")
        final_index = next((i for i, item in enumerate(events) if item.get("event_id") == final_event_id), -1)
        later_active = [
            item for item in events[final_index + 1 :]
            if item.get("event_type") != "claim_retracted" and item.get("event_id") not in retracted
        ]
        if later_active:
            errors.append("active finalization must be the final active semantic event")

    if not events:
        errors.append("case has no events")
    elif events[0].get("event_type") != "case_initialized":
        errors.append("first event must be case_initialized")
    return errors


def object_payloads(events: Sequence[dict[str, Any]], event_type: str) -> list[dict[str, Any]]:
    retracted = active_retractions(events)
    result: list[dict[str, Any]] = []
    for event in events:
        if event.get("event_type") != event_type or event.get("event_id") in retracted:
            continue
        payload = event.get("payload")
        if not isinstance(payload, dict):
            continue
        identifiers = [value for key, value in payload.items() if key.endswith("_id") and isinstance(value, str)]
        if any(identifier in retracted for identifier in identifiers):
            continue
        result.append({**payload, "event_id": event["event_id"], "actor": event["actor"], "artifact_refs": event["artifact_refs"]})
    return result


def complete_counterfactual_groups(executions: Sequence[dict[str, Any]], hypothesis_id: str) -> dict[str, list[dict[str, Any]]]:
    groups: dict[str, list[dict[str, Any]]] = {}
    for execution in executions:
        if execution.get("hypothesis_id") != hypothesis_id or not execution.get("execution_ok"):
            continue
        group = execution.get("counterfactual_group")
        if isinstance(group, str) and group:
            groups.setdefault(group, []).append(execution)
    complete: dict[str, list[dict[str, Any]]] = {}
    for group, items in groups.items():
        baseline = any(item.get("phase") == "baseline" and item.get("observed_state") == "failure" for item in items)
        intervention = any(item.get("phase") == "intervention" and item.get("observed_state") == "success" for item in items)
        restoration = any(item.get("phase") == "restoration" and item.get("observed_state") == "failure" for item in items)
        if baseline and intervention and restoration:
            complete[group] = items
    return complete


def derive_warrants(events: Sequence[dict[str, Any]]) -> dict[str, str]:
    hypotheses = object_payloads(events, "hypothesis_opened")
    observations = object_payloads(events, "observation_recorded")
    executions = object_payloads(events, "probe_executed")
    falsified = falsified_targets(events)
    warrants: dict[str, str] = {}
    for hypothesis in hypotheses:
        hypothesis_id = hypothesis["hypothesis_id"]
        if hypothesis_id in falsified:
            warrants[hypothesis_id] = "FALSIFIED"
            continue
        level = 0
        contradiction = any(
            item.get("kind") == "contradiction" and hypothesis_id in item.get("hypothesis_ids", [])
            for item in observations
        )
        if contradiction:
            level = 1
        reachability = any(
            item.get("kind") == "reachability" and hypothesis_id in item.get("hypothesis_ids", [])
            for item in observations
        )
        if level >= 1 and reachability:
            level = 2
        repetitions: dict[str, int] = {}
        if level >= 2:
            for item in executions:
                if (
                    item.get("hypothesis_id") == hypothesis_id
                    and item.get("phase") in {"baseline", "control"}
                    and item.get("observed_state") == "failure"
                    and item.get("execution_ok")
                ):
                    key = str(item.get("repetition_key"))
                    repetitions[key] = repetitions.get(key, 0) + 1
            if any(count >= 2 for count in repetitions.values()):
                level = 3
        complete = complete_counterfactual_groups(executions, hypothesis_id)
        if level >= 3 and complete:
            level = 4
        warrants[hypothesis_id] = f"W{level}"
    return warrants


def materialize_snapshot(manifest: dict[str, Any], events: Sequence[dict[str, Any]]) -> dict[str, Any]:
    closed = active_closed_gaps(events)
    retracted = active_retractions(events)
    falsified = falsified_targets(events)
    artifacts = []
    for item in object_payloads(events, "artifact_captured"):
        artifacts.append(item)
    hypotheses = object_payloads(events, "hypothesis_opened")
    for item in hypotheses:
        item["status"] = "falsified" if item["hypothesis_id"] in falsified else "active"
    gaps = object_payloads(events, "gap_opened")
    for item in gaps:
        item["status"] = "closed" if item["gap_id"] in closed else "open"
    finalizations = object_payloads(events, "finalization_requested")
    snapshot = {
        "schema_version": SCHEMA_VERSION,
        "case_id": manifest["case_id"],
        "target": {
            "repo_root": manifest["repo_root"],
            "target_sha": manifest["target_sha"],
            "mode": manifest["mode"],
            "scope": manifest["scope"],
            "data_classification": manifest["data_classification"],
        },
        "event_count": len(events),
        "chain_head": events[-1]["event_sha256"] if events else None,
        "materialized_at_event": events[-1]["created_at"] if events else manifest["created_at"],
        "symptoms": object_payloads(events, "symptom_recorded"),
        "expectations": object_payloads(events, "expectation_asserted"),
        "expectation_checks": object_payloads(events, "expectation_checked"),
        "hypotheses": hypotheses,
        "probes": object_payloads(events, "probe_planned"),
        "probe_executions": object_payloads(events, "probe_executed"),
        "observations": object_payloads(events, "observation_recorded"),
        "claims": object_payloads(events, "claim_supported"),
        "falsifications": object_payloads(events, "claim_falsified"),
        "exclusions": object_payloads(events, "exclusion_asserted"),
        "gaps": gaps,
        "artifacts": artifacts,
        "retracted_ids": sorted(retracted),
        "derived_warrants": derive_warrants(events),
        "finalization": finalizations[-1] if finalizations else None,
    }
    return snapshot


def target_current_error(manifest: dict[str, Any]) -> str | None:
    try:
        repo = resolve_repo(manifest["repo_root"])
        current = resolve_commit(repo, "HEAD")
        status = repository_status(repo)
    except CaseError as exc:
        return str(exc)
    if current != manifest["target_sha"]:
        return f"target SHA changed: stored={manifest['target_sha']} current={current}"
    if status:
        preview = " | ".join(status.splitlines()[:8])
        suffix = " | ..." if len(status.splitlines()) > 8 else ""
        return f"target worktree is dirty; frozen evidence no longer matches {manifest['target_sha'][:12]}: {preview}{suffix}"
    return None


def require_target_current(manifest: dict[str, Any]) -> None:
    """Reject mutation when the case target is no longer exact and clean."""

    error = target_current_error(manifest)
    if error:
        raise CaseError(error)


def validate_finalization(snapshot: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    finalization = snapshot.get("finalization")
    if finalization is None:
        return errors
    verdict = finalization.get("verdict")
    active_hypotheses = [item for item in snapshot["hypotheses"] if item.get("status") == "active"]
    open_gaps = [item for item in snapshot["gaps"] if item.get("status") == "open" and item.get("blocking", True)]
    warrants = snapshot["derived_warrants"]
    if verdict == "confirmed":
        hypothesis_id = finalization.get("hypothesis_id")
        if hypothesis_id not in warrants:
            errors.append("confirmed finalization must name an existing hypothesis")
        elif warrants[hypothesis_id] != "W4":
            errors.append(f"confirmed finalization requires compiler-derived W4; {hypothesis_id} is {warrants[hypothesis_id]}")
        if hypothesis_id in warrants and finalization.get("derived_warrant") != warrants[hypothesis_id]:
            errors.append("finalization.derived_warrant does not match compiler-derived warrant")
    elif verdict == "clear-bounded":
        if open_gaps:
            errors.append("clear-bounded finalization cannot have blocking open gaps")
        if active_hypotheses:
            errors.append("clear-bounded finalization cannot have active hypotheses")
        expectations = snapshot.get("expectations", [])
        checks = snapshot.get("expectation_checks", [])
        if not expectations:
            errors.append("clear-bounded finalization requires at least one evidence-backed expectation")
        latest_checks: dict[str, dict[str, Any]] = {}
        for check in checks:
            expectation_id = check.get("expectation_id")
            if isinstance(expectation_id, str):
                latest_checks[expectation_id] = check
        artifact_by_id = {item.get("artifact_id"): item for item in snapshot.get("artifacts", [])}
        for expectation in expectations:
            expectation_id = expectation.get("expectation_id")
            check = latest_checks.get(str(expectation_id))
            if check is None:
                errors.append(f"clear-bounded finalization requires a check for {expectation_id}")
                continue
            if check.get("result") != "matched":
                errors.append(
                    f"clear-bounded finalization requires matched expectation checks; "
                    f"{expectation_id} is {check.get('result')}"
                )
                continue
            expectation_refs = set(expectation.get("artifact_refs", []))
            check_refs = set(check.get("artifact_refs", []))
            independent_refs = check_refs - expectation_refs
            independent_kinds = {
                artifact_by_id.get(ref, {}).get("kind")
                for ref in independent_refs
            }
            if not independent_refs or not independent_kinds.intersection({"source", "command-receipt", "runtime"}):
                errors.append(
                    f"clear-bounded finalization requires an independent check artifact for {expectation_id}"
                )
        falsified = {item.get("target_id") for item in snapshot["falsifications"]}
        unresolved_contradictions = [
            item for item in snapshot["observations"]
            if item.get("kind") == "contradiction"
            and item.get("observation_id") not in snapshot["retracted_ids"]
            and item.get("observation_id") not in falsified
        ]
        if unresolved_contradictions:
            errors.append("clear-bounded finalization cannot have unresolved contradictions")
    elif verdict == "abstained":
        if not open_gaps and not active_hypotheses:
            errors.append("abstained finalization requires an open gap or surviving hypothesis")
        if any(value == "W4" for value in warrants.values()):
            errors.append("abstained finalization cannot ignore a W4 hypothesis")
    return errors


def validate_case_unlocked(case_dir: Path, *, check_target: bool, verify_artifacts: bool) -> tuple[dict[str, Any], list[dict[str, Any]], list[str]]:
    manifest = load_manifest(case_dir)
    events = load_events_unlocked(case_dir)
    errors = validate_event_log(manifest, events, verify_artifacts=verify_artifacts)
    if check_target:
        target_error = target_current_error(manifest)
        if target_error:
            errors.append(target_error)
    if not errors:
        snapshot = materialize_snapshot(manifest, events)
        errors.extend(validate_finalization(snapshot))
    return manifest, events, errors


def write_materialized(case_dir: Path, manifest: dict[str, Any], events: Sequence[dict[str, Any]], errors: Sequence[str]) -> dict[str, Any]:
    paths = case_paths(case_dir)
    snapshot = materialize_snapshot(manifest, events)
    validation = {
        "schema_version": SCHEMA_VERSION,
        "case_id": manifest["case_id"],
        "valid": not errors,
        "errors": list(errors),
        "event_count": len(events),
        "chain_head": snapshot["chain_head"],
        "validated_at_event": snapshot["materialized_at_event"],
    }
    context = {
        "schema_version": SCHEMA_VERSION,
        "case_id": manifest["case_id"],
        "target": snapshot["target"],
        "symptoms": snapshot["symptoms"],
        "expectations": snapshot["expectations"],
        "expectation_checks": snapshot["expectation_checks"],
        "hypotheses": snapshot["hypotheses"],
        "probes": snapshot["probes"],
        "probe_executions": snapshot["probe_executions"],
        "observations": snapshot["observations"],
        "claims": snapshot["claims"],
        "exclusions": snapshot["exclusions"],
        "open_gaps": [item for item in snapshot["gaps"] if item.get("status") == "open"],
        "derived_warrants": snapshot["derived_warrants"],
        "artifacts": snapshot["artifacts"],
        "chain_head": snapshot["chain_head"],
    }
    atomic_write_json(paths["snapshot"], snapshot)
    atomic_write_json(paths["validation"], validation)
    atomic_write_json(paths["context"], context)
    return snapshot


def render_report(snapshot: dict[str, Any], case_dir: Path) -> str:
    finalization = snapshot.get("finalization")
    verdict = str(finalization.get("verdict")).upper() if isinstance(finalization, dict) else "INCOMPLETE"
    target = snapshot["target"]
    lines = [
        f"RESIDUAL INVESTIGATION: {verdict}",
        f"TARGET: {Path(target['repo_root']).name}@{target['target_sha'][:12]}",
        f"SCOPE: {target['scope']}",
    ]
    if isinstance(finalization, dict):
        lines.append(f"SUMMARY: {finalization['summary']}")
        hypothesis_id = finalization.get("hypothesis_id")
        if isinstance(hypothesis_id, str):
            hypothesis = next((item for item in snapshot["hypotheses"] if item.get("hypothesis_id") == hypothesis_id), None)
            if hypothesis:
                lines.append(f"FINDING: {hypothesis['text']}")
                lines.append(f"MECHANISM: {hypothesis['mechanism']}")
                lines.append(f"WARRANT: {snapshot['derived_warrants'].get(hypothesis_id, 'W0')}")
    open_gaps = [item for item in snapshot["gaps"] if item.get("status") == "open"]
    if open_gaps:
        lines.append("GAPS:")
        for item in open_gaps:
            lines.append(f"- {item['gap_id']} {item['surface']}: {item['reason']} | NEXT: {item['next_probe']}")
    active_hypotheses = [item for item in snapshot["hypotheses"] if item.get("status") == "active"]
    if verdict != "CONFIRMED" and active_hypotheses:
        lines.append("SURVIVING DIFFERENTIAL:")
        for item in active_hypotheses:
            lines.append(f"- {item['hypothesis_id']} {item['text']} [{snapshot['derived_warrants'].get(item['hypothesis_id'], 'W0')}]")
    lines.append(f"CASEFILE: {case_dir}")
    return "\n".join(lines).rstrip() + "\n"


def command_init(args: argparse.Namespace) -> int:
    case_dir = args.case_dir.expanduser().resolve()
    repo = resolve_repo(args.repo)
    ensure_outside(case_dir, repo, label="case directory")
    target_sha = resolve_commit(repo, args.target_sha)
    head_sha = resolve_commit(repo, "HEAD")
    if target_sha != head_sha:
        raise CaseError(
            "casefile requires the worktree at the exact target SHA; use residual-lab for a detached historical target"
        )
    status = repository_status(repo)
    if status:
        preview = " | ".join(status.splitlines()[:8])
        raise CaseError(
            f"casefile requires a clean worktree at target SHA; use residual-lab or clean the target first: {preview}"
        )
    if args.data_classification == "PHI_PRESENT_PROHIBITED":
        raise CaseError("refusing to initialize a case classified PHI_PRESENT_PROHIBITED")
    paths = case_paths(case_dir)
    with case_lock(case_dir, exclusive=True):
        if paths["manifest"].exists() or paths["events"].exists():
            raise CaseError(f"case already exists: {case_dir}")
        case_dir.mkdir(parents=True, exist_ok=True)
        case_dir.chmod(0o700)
        evidence_root = case_dir.parent / "evidence" / "sha256"
        outputs_root = case_dir.parent / "outputs"
        scratch_root = case_dir.parent / "scratch"
        for directory in (evidence_root, outputs_root, scratch_root):
            directory.mkdir(parents=True, exist_ok=True)
            directory.chmod(0o700)
        created_at = utc_now()
        manifest = {
            "schema_version": MANIFEST_SCHEMA_VERSION,
            "casefile_version": VERSION,
            "case_id": f"CASE-{created_at.replace(':', '').replace('-', '')}-{target_sha[:10]}-{secrets.token_hex(3)}",
            "case_dir": str(case_dir),
            "repo_root": str(repo),
            "target_sha": target_sha,
            "mode": args.mode,
            "scope": args.scope.strip(),
            "data_classification": args.data_classification,
            "created_at": created_at,
            "evidence_root": str(evidence_root),
            "outputs_root": str(outputs_root),
            "scratch_root": str(scratch_root),
            "allowed_capture_roots": [str(repo), str(scratch_root)],
            "default_actor": {
                "actor_id": args.actor,
                "session_id": args.session,
                "model": args.model,
                "harness": args.harness,
            },
        }
        errors = validate_manifest(manifest, case_dir=case_dir)
        if errors:
            raise CaseValidationError(errors)
        atomic_write_json(paths["manifest"], manifest)
        events: list[dict[str, Any]] = []
        actor = actor_payload(args, manifest)
        append_event_unlocked(
            case_dir, manifest, events,
            event_type="case_initialized",
            payload={"mode": args.mode, "data_classification": args.data_classification},
            artifact_refs=[], actor=actor,
        )
        append_event_unlocked(
            case_dir, manifest, events,
            event_type="scope_declared", payload={"scope": args.scope.strip()},
            artifact_refs=[], actor=actor,
        )
        write_materialized(case_dir, manifest, events, [])
    print(f"CASE_DIR={case_dir}")
    print(f"CASE_ID={manifest['case_id']}")
    print(f"TARGET_SHA={target_sha}")
    return 0


def store_artifact_unlocked(
    case_dir: Path,
    manifest: dict[str, Any],
    events: list[dict[str, Any]],
    *,
    data: bytes,
    kind: str,
    source: str,
    metadata: dict[str, Any],
    actor: dict[str, Any],
) -> str:
    digest = sha256_bytes(data)
    artifact_id = "A-" + sha256_bytes(canonical_json_bytes({"sha256": digest, "kind": kind, "source": source}))
    existing = artifact_events(events).get(artifact_id)
    if existing is not None:
        return artifact_id
    evidence_root = Path(manifest["evidence_root"])
    storage = evidence_root / digest
    if storage.exists():
        if sha256_bytes(storage.read_bytes()) != digest:
            raise CaseError(f"content-addressed artifact collision at {storage}")
    else:
        atomic_write_bytes(storage, data)
    append_event_unlocked(
        case_dir, manifest, events,
        event_type="artifact_captured",
        payload={
            "artifact_id": artifact_id,
            "sha256": digest,
            "kind": kind,
            "byte_count": len(data),
            "source": source,
            "storage_path": str(storage),
            "metadata": metadata,
        },
        artifact_refs=[], actor=actor,
    )
    return artifact_id


def command_capture_artifact(args: argparse.Namespace) -> int:
    case_dir = args.case_dir.expanduser().resolve()
    with case_lock(case_dir, exclusive=True):
        manifest = load_manifest(case_dir)
        require_target_current(manifest)
        events = load_events_unlocked(case_dir)
        errors = validate_event_log(manifest, events, verify_artifacts=True)
        if errors:
            raise CaseValidationError(errors)
        if args.kind in {"command-receipt", "command-output"}:
            raise CaseError(f"{args.kind} artifacts can only be created by run-probe")
        source_path: Path | None = None
        if args.text is not None:
            if args.kind == "source":
                raise CaseError("source artifacts require --from pointing at a file inside the frozen repository")
            data = args.text.encode("utf-8")
            source = args.source or "inline-text"
        else:
            source_path = Path(args.from_file).expanduser().resolve()
            allowed = [Path(item) for item in manifest["allowed_capture_roots"]]
            ensure_within(source_path, allowed, label="artifact source")
            relative_text = source_path.as_posix()
            if SENSITIVE_PATH_RE.search(relative_text):
                raise CaseError(f"refusing sensitive-looking artifact source: {source_path}")
            if not source_path.is_file():
                raise CaseError(f"artifact source is not a regular file: {source_path}")
            if args.kind == "source":
                repo_root = Path(manifest["repo_root"]).resolve()
                ensure_within(source_path, [repo_root], label="source artifact")
                relative = source_path.relative_to(repo_root).as_posix()
                source = f"repo:{relative}"
                data = git_source_bytes(repo_root, manifest["target_sha"], relative)
            else:
                source = args.source or str(source_path)
                data = source_path.read_bytes()
        try:
            metadata = json.loads(args.metadata_json) if args.metadata_json else {}
        except json.JSONDecodeError as exc:
            raise CaseError(f"invalid --metadata-json: {exc}") from exc
        if not isinstance(metadata, dict):
            raise CaseError("--metadata-json must be a JSON object")
        if args.kind == "source" and source_path is not None:
            repo_root = Path(manifest["repo_root"]).resolve()
            metadata = {
                **metadata,
                "captured_path": str(source_path),
                "repo_relative": source_path.relative_to(repo_root).as_posix(),
                "target_sha": manifest["target_sha"],
            }
        artifact_id = store_artifact_unlocked(
            case_dir, manifest, events,
            data=data, kind=args.kind, source=source, metadata=metadata,
            actor=actor_payload(args, manifest),
        )
        write_materialized(case_dir, manifest, events, [])
    print(artifact_id)
    return 0


def command_record(args: argparse.Namespace) -> int:
    case_dir = args.case_dir.expanduser().resolve()
    refs = list(args.artifact_ref or [])
    with case_lock(case_dir, exclusive=True):
        manifest = load_manifest(case_dir)
        require_target_current(manifest)
        if getattr(args, "payload", None) not in {None, "-"}:
            payload_path = Path(args.payload).expanduser().resolve()
            ensure_within(payload_path, [Path(manifest["scratch_root"])], label="payload file")
        payload = parse_payload(args)
        events = load_events_unlocked(case_dir)
        errors = validate_event_log(manifest, events, verify_artifacts=True)
        if errors:
            raise CaseValidationError(errors)
        retracted = active_retractions(events)
        if any(
            event.get("event_type") == "finalization_requested" and event.get("event_id") not in retracted
            for event in events
        ):
            raise CaseError("case is finalized; retract the finalization event before adding evidence")
        validate_artifact_refs(refs, events, context=args.type)
        field, prefix = OBJECT_FIELDS[args.type]
        payload.pop(field, None)
        payload[field] = next_object_id(events, prefix)
        errors = validate_record_payload(args.type, payload, refs, events)
        if errors:
            raise CaseValidationError(errors)
        event = append_event_unlocked(
            case_dir, manifest, events,
            event_type=args.type, payload=payload, artifact_refs=refs,
            actor=actor_payload(args, manifest),
        )
        write_materialized(case_dir, manifest, events, [])
    print(f"RECORDED {payload[field]} {event['event_id']}")
    return 0


def command_run_probe(args: argparse.Namespace) -> int:
    case_dir = args.case_dir.expanduser().resolve()
    argv = list(args.command)
    if argv and argv[0] == "--":
        argv = argv[1:]
    if not argv:
        raise CaseError("run-probe requires argv after --")
    with case_lock(case_dir, exclusive=True):
        manifest = load_manifest(case_dir)
        require_target_current(manifest)
        events = load_events_unlocked(case_dir)
        errors = validate_event_log(manifest, events, verify_artifacts=True)
        if errors:
            raise CaseValidationError(errors)
        objects = event_objects(events)
        if args.probe_id not in objects or not args.probe_id.startswith("P-"):
            raise CaseError(f"unknown probe: {args.probe_id}")
        if args.hypothesis_id not in objects or not args.hypothesis_id.startswith("H-"):
            raise CaseError(f"unknown hypothesis: {args.hypothesis_id}")
        plan = objects[args.probe_id].get("payload", {})
        if args.hypothesis_id not in plan.get("predictions", {}):
            raise CaseError(f"probe {args.probe_id} has no prediction for {args.hypothesis_id}")
        if args.phase in {"intervention", "restoration"} and not args.counterfactual_group:
            raise CaseError(f"--counterfactual-group is required for phase {args.phase}")
        cwd = Path(args.cwd).expanduser().resolve() if args.cwd else Path(manifest["repo_root"])
        ensure_within(cwd, [Path(manifest["repo_root"])], label="probe cwd")
        started = time.monotonic()
        timed_out = False
        try:
            process = subprocess.run(
                argv, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                timeout=args.timeout, check=False,
            )
            stdout, stderr, exit_code = process.stdout, process.stderr, process.returncode
        except subprocess.TimeoutExpired as exc:
            timed_out = True
            stdout, stderr, exit_code = exc.stdout or b"", exc.stderr or b"", 124
        except OSError as exc:
            raise CaseError(f"cannot execute {shlex.join(argv)}: {exc}") from exc
        duration = time.monotonic() - started
        expected = args.expect_exit
        execution_ok = exit_code == expected if expected is not None else exit_code == 0
        actor = actor_payload(args, manifest)
        output_artifact: str | None = None
        if args.output_policy == "capture":
            output_artifact = store_artifact_unlocked(
                case_dir, manifest, events,
                data=b"=== STDOUT ===\n" + stdout + b"\n=== STDERR ===\n" + stderr,
                kind="command-output", source=shlex.join(argv),
                metadata={"output_policy": "capture"}, actor=actor,
            )
        receipt = {
            "argv": argv,
            "cwd": str(cwd),
            "exit_code": exit_code,
            "expected_exit": expected,
            "execution_ok": execution_ok,
            "timed_out": timed_out,
            "duration_seconds": round(duration, 6),
            "stdout_sha256": sha256_bytes(stdout),
            "stderr_sha256": sha256_bytes(stderr),
            "stdout_bytes": len(stdout),
            "stderr_bytes": len(stderr),
            "output_policy": args.output_policy,
            "output_artifact": output_artifact,
            "target_sha": manifest["target_sha"],
        }
        receipt_artifact = store_artifact_unlocked(
            case_dir, manifest, events,
            data=canonical_json_bytes(receipt) + b"\n",
            kind="command-receipt", source=shlex.join(argv), metadata={}, actor=actor,
        )
        refs = [receipt_artifact] + ([output_artifact] if output_artifact else [])
        payload = {
            "probe_id": args.probe_id,
            "hypothesis_id": args.hypothesis_id,
            "phase": args.phase,
            "counterfactual_group": args.counterfactual_group,
            "repetition_key": args.repetition_key,
            "observed_state": args.observed_state,
            "oracle": args.oracle,
            "execution_ok": execution_ok,
            "exit_code": exit_code,
            "expected_exit": expected,
            "receipt_artifact": receipt_artifact,
        }
        event = append_event_unlocked(
            case_dir, manifest, events,
            event_type="probe_executed", payload=payload, artifact_refs=refs, actor=actor,
        )
        post_errors = validate_event_log(manifest, events, verify_artifacts=True)
        target_error = target_current_error(manifest)
        if target_error:
            post_errors.append(target_error)
        write_materialized(case_dir, manifest, events, post_errors)
        if post_errors:
            raise CaseValidationError(post_errors)
    if args.output_policy == "capture":
        if stdout:
            sys.stdout.buffer.write(stdout)
            if not stdout.endswith(b"\n"):
                sys.stdout.buffer.write(b"\n")
        if stderr:
            sys.stderr.buffer.write(stderr)
            if not stderr.endswith(b"\n"):
                sys.stderr.buffer.write(b"\n")
    print(f"RECORDED {event['event_id']} exit={exit_code} expected={expected!r}", file=sys.stderr)
    if expected is not None:
        return 0 if exit_code == expected else exit_code if exit_code != 0 else 4
    return exit_code


def command_close_gap(args: argparse.Namespace) -> int:
    case_dir = args.case_dir.expanduser().resolve()
    refs = list(args.artifact_ref or [])
    with case_lock(case_dir, exclusive=True):
        manifest = load_manifest(case_dir)
        require_target_current(manifest)
        events = load_events_unlocked(case_dir)
        validate_artifact_refs(refs, events, context="gap closure")
        objects = event_objects(events)
        if args.gap_id not in objects or not args.gap_id.startswith("G-"):
            raise CaseError(f"unknown gap: {args.gap_id}")
        if args.gap_id in active_closed_gaps(events):
            raise CaseError(f"gap already closed: {args.gap_id}")
        event = append_event_unlocked(
            case_dir, manifest, events,
            event_type="gap_closed",
            payload={"gap_id": args.gap_id, "reason": args.reason.strip()},
            artifact_refs=refs, actor=actor_payload(args, manifest),
        )
        errors = validate_event_log(manifest, events, verify_artifacts=True)
        if errors:
            raise CaseValidationError(errors)
        write_materialized(case_dir, manifest, events, [])
    print(f"CLOSED {args.gap_id} {event['event_id']}")
    return 0


def command_retract(args: argparse.Namespace) -> int:
    case_dir = args.case_dir.expanduser().resolve()
    with case_lock(case_dir, exclusive=True):
        manifest = load_manifest(case_dir)
        require_target_current(manifest)
        events = load_events_unlocked(case_dir)
        objects = event_objects(events)
        valid_ids = set(objects) | {event["event_id"] for event in events}
        if args.target_id not in valid_ids:
            raise CaseError(f"unknown retractable target: {args.target_id}")
        if args.target_id in active_retractions(events):
            raise CaseError(f"target already retracted: {args.target_id}")
        event = append_event_unlocked(
            case_dir, manifest, events,
            event_type="claim_retracted",
            payload={"target_id": args.target_id, "reason": args.reason.strip()},
            artifact_refs=[], actor=actor_payload(args, manifest),
        )
        errors = validate_event_log(manifest, events, verify_artifacts=True)
        if errors:
            raise CaseValidationError(errors)
        write_materialized(case_dir, manifest, events, [])
    print(f"RETRACTED {args.target_id} {event['event_id']}")
    return 0


def command_materialize(args: argparse.Namespace) -> int:
    case_dir = args.case_dir.expanduser().resolve()
    with case_lock(case_dir, exclusive=True):
        manifest, events, errors = validate_case_unlocked(
            case_dir, check_target=not args.no_target_check, verify_artifacts=True,
        )
        snapshot = write_materialized(case_dir, manifest, events, errors)
        if errors:
            raise CaseValidationError(errors)
        report = render_report(snapshot, case_dir)
        output_path = Path(manifest["outputs_root"]) / "report.txt"
        atomic_write_bytes(output_path, report.encode("utf-8"))
    print(case_paths(case_dir)["snapshot"])
    return 0


def command_validate(args: argparse.Namespace) -> int:
    case_dir = args.case_dir.expanduser().resolve()
    with case_lock(case_dir, exclusive=False):
        _manifest, _events, errors = validate_case_unlocked(
            case_dir, check_target=not args.no_target_check, verify_artifacts=True,
        )
    if errors:
        raise CaseValidationError(errors)
    print(f"VALID {case_dir}")
    return 0


def command_status(args: argparse.Namespace) -> int:
    case_dir = args.case_dir.expanduser().resolve()
    with case_lock(case_dir, exclusive=False):
        manifest, events, errors = validate_case_unlocked(
            case_dir, check_target=not args.no_target_check, verify_artifacts=True,
        )
        snapshot = materialize_snapshot(manifest, events)
    payload = {
        "case_id": manifest["case_id"],
        "valid": not errors,
        "errors": errors,
        "target_sha": manifest["target_sha"],
        "event_count": len(events),
        "chain_head": snapshot["chain_head"],
        "derived_warrants": snapshot["derived_warrants"],
        "active_hypotheses": [item["hypothesis_id"] for item in snapshot["hypotheses"] if item.get("status") == "active"],
        "open_gaps": [item["gap_id"] for item in snapshot["gaps"] if item.get("status") == "open"],
        "finalization": snapshot["finalization"],
    }
    if args.json:
        print(json.dumps(payload, indent=2, sort_keys=True))
    else:
        print(f"CASE: {payload['case_id']} {'VALID' if payload['valid'] else 'INVALID'}")
        print(f"TARGET: {payload['target_sha'][:12]} EVENTS={payload['event_count']} CHAIN={str(payload['chain_head'])[:12]}")
        print("WARRANTS: " + (", ".join(f"{key}={value}" for key, value in payload["derived_warrants"].items()) or "none"))
        print("HYPOTHESES: " + (", ".join(payload["active_hypotheses"]) or "none"))
        print("GAPS: " + (", ".join(payload["open_gaps"]) or "none"))
        verdict = payload["finalization"].get("verdict") if isinstance(payload["finalization"], dict) else "INCOMPLETE"
        print(f"FINALIZATION: {str(verdict).upper()}")
        for error in errors:
            print(f"ERROR: {error}")
    return 0 if not errors else 3


def command_finalize(args: argparse.Namespace) -> int:
    case_dir = args.case_dir.expanduser().resolve()
    with case_lock(case_dir, exclusive=True):
        manifest = load_manifest(case_dir)
        require_target_current(manifest)
        events = load_events_unlocked(case_dir)
        errors = validate_event_log(manifest, events, verify_artifacts=True)
        if errors:
            raise CaseValidationError(errors)
        retracted = active_retractions(events)
        if any(
            event.get("event_type") == "finalization_requested" and event.get("event_id") not in retracted
            for event in events
        ):
            raise CaseError("case already has an active finalization; retract its event before finalizing again")
        snapshot = materialize_snapshot(manifest, events)
        warrants = snapshot["derived_warrants"]
        hypothesis_id = args.hypothesis_id
        if args.verdict == "confirmed" and not hypothesis_id:
            raise CaseError("--hypothesis-id is required for confirmed finalization")
        payload = {
            "verdict": args.verdict,
            "summary": args.summary.strip(),
            "hypothesis_id": hypothesis_id,
            "derived_warrant": warrants.get(hypothesis_id) if hypothesis_id else None,
        }
        event = build_event(
            manifest, events, event_type="finalization_requested", payload=payload,
            artifact_refs=[], actor=actor_payload(args, manifest),
        )
        candidate_events = [*events, event]
        final_errors = validate_event_log(manifest, candidate_events, verify_artifacts=True)
        snapshot = materialize_snapshot(manifest, candidate_events)
        final_errors.extend(validate_finalization(snapshot))
        if final_errors:
            raise CaseValidationError(final_errors)
        event = append_event_unlocked(
            case_dir, manifest, events, event_type="finalization_requested", payload=payload,
            artifact_refs=[], actor=actor_payload(args, manifest),
        )
        snapshot = materialize_snapshot(manifest, events)
        write_materialized(case_dir, manifest, events, [])
        report = render_report(snapshot, case_dir)
        output_path = Path(manifest["outputs_root"]) / "report.txt"
        atomic_write_bytes(output_path, report.encode("utf-8"))
    print(f"FINALIZED {args.verdict.upper()} {event['event_id']}")
    print(output_path)
    return 0


def add_actor_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--actor")
    parser.add_argument("--session")
    parser.add_argument("--model")
    parser.add_argument("--harness")


def positive_float(value: str) -> float:
    parsed = float(value)
    if parsed <= 0:
        raise argparse.ArgumentTypeError("must be greater than zero")
    return parsed


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="casefile",
        description="Append-only evidence compiler for Residual Investigator cases.",
    )
    parser.add_argument("--version", action="version", version=f"casefile {VERSION}")
    sub = parser.add_subparsers(dest="command_name", required=True)

    init = sub.add_parser("init", help="initialize a target-bound case")
    init.add_argument("case_dir", type=Path)
    init.add_argument("--repo", type=Path, default=Path.cwd())
    init.add_argument("--target-sha", default="HEAD")
    init.add_argument("--mode", choices=sorted(MODES), required=True)
    init.add_argument("--scope", required=True)
    init.add_argument("--data-classification", choices=sorted(DATA_CLASSIFICATIONS), required=True)
    init.add_argument("--actor", default="lead-investigator")
    init.add_argument("--session", default="initial")
    init.add_argument("--model")
    init.add_argument("--harness", default="manual")
    init.set_defaults(handler=command_init)

    capture = sub.add_parser("capture-artifact", help="capture immutable evidence")
    capture.add_argument("case_dir", type=Path)
    capture.add_argument("--kind", choices=sorted(ARTIFACT_KINDS), required=True)
    source = capture.add_mutually_exclusive_group(required=True)
    source.add_argument("--from", dest="from_file")
    source.add_argument("--text")
    capture.add_argument("--source")
    capture.add_argument("--metadata-json")
    add_actor_options(capture)
    capture.set_defaults(handler=command_capture_artifact)

    record = sub.add_parser("record", help="append a typed semantic event")
    record.add_argument("case_dir", type=Path)
    record.add_argument("--type", choices=sorted(RECORDABLE_EVENT_TYPES), required=True)
    payload_group = record.add_mutually_exclusive_group(required=True)
    payload_group.add_argument("--payload")
    payload_group.add_argument("--payload-json")
    record.add_argument("--artifact-ref", action="append")
    add_actor_options(record)
    record.set_defaults(handler=command_record)

    probe = sub.add_parser("run-probe", help="execute and record a hermetic probe")
    probe.add_argument("case_dir", type=Path)
    probe.add_argument("--probe-id", required=True)
    probe.add_argument("--hypothesis-id", required=True)
    probe.add_argument("--phase", choices=sorted(PROBE_PHASES), required=True)
    probe.add_argument("--counterfactual-group")
    probe.add_argument("--repetition-key", required=True)
    probe.add_argument("--observed-state", choices=sorted(OBSERVED_STATES), required=True)
    probe.add_argument("--oracle", required=True)
    probe.add_argument("--expect-exit", type=int)
    probe.add_argument("--timeout", type=positive_float, default=300.0)
    probe.add_argument("--cwd")
    probe.add_argument("--output-policy", choices=sorted(OUTPUT_POLICIES), default="capture")
    add_actor_options(probe)
    probe.add_argument("command", nargs="+")
    probe.set_defaults(handler=command_run_probe)

    close_gap = sub.add_parser("close-gap", help="close a gap with evidence")
    close_gap.add_argument("case_dir", type=Path)
    close_gap.add_argument("gap_id")
    close_gap.add_argument("--reason", required=True)
    close_gap.add_argument("--artifact-ref", action="append", required=True)
    add_actor_options(close_gap)
    close_gap.set_defaults(handler=command_close_gap)

    retract = sub.add_parser("retract", help="append a retraction without erasing history")
    retract.add_argument("case_dir", type=Path)
    retract.add_argument("target_id")
    retract.add_argument("--reason", required=True)
    add_actor_options(retract)
    retract.set_defaults(handler=command_retract)

    materialize = sub.add_parser("materialize", help="validate and compile deterministic projections")
    materialize.add_argument("case_dir", type=Path)
    materialize.add_argument("--no-target-check", action="store_true")
    materialize.set_defaults(handler=command_materialize)

    validate = sub.add_parser("validate", help="validate event chain, artifacts, target, and finalization")
    validate.add_argument("case_dir", type=Path)
    validate.add_argument("--no-target-check", action="store_true")
    validate.set_defaults(handler=command_validate)

    status = sub.add_parser("status", help="show compact case state")
    status.add_argument("case_dir", type=Path)
    status.add_argument("--json", action="store_true")
    status.add_argument("--no-target-check", action="store_true")
    status.set_defaults(handler=command_status)

    finalize = sub.add_parser("finalize", help="append a compiler-checked finalization")
    finalize.add_argument("case_dir", type=Path)
    finalize.add_argument("--verdict", choices=sorted(FINAL_VERDICTS), required=True)
    finalize.add_argument("--summary", required=True)
    finalize.add_argument("--hypothesis-id")
    add_actor_options(finalize)
    finalize.set_defaults(handler=command_finalize)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(sys.argv[1:] if argv is None else argv)
    try:
        return int(args.handler(args))
    except CaseValidationError as exc:
        print("ERROR: case validation failed", file=sys.stderr)
        for item in exc.errors:
            print(f"- {item}", file=sys.stderr)
        return 2
    except CaseError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("ERROR: interrupted", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
