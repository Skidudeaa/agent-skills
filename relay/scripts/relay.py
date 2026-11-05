#!/usr/bin/env python3
"""relay: the artifact-relay ledger behind the relay skill.

The orchestrating agent is the only caller. Every accepted handoff is appended
to `<workspace>/.orchestration/<mission>/relay.jsonl` and rendered to
`relay.md`. A handoff that breaks the relay contract is rejected with exit 2
and nothing is written, so the ledger can only contain valid, evidence-bearing
handoffs.

Subcommands:
  init      create the mission state (mission.json, empty ledger)
  own       set ownership globs, exclusions, viewports, verification command
  revision  print the current implementation revision id
  handoff   validate a collaborator handoff (JSON) and append it
  file      build a verifier handoff from a harness results file and append it
  inspect   append the orchestrator's independent-inspection entry
  event     record a mission change, external blocker, or unblock
  packet    print the message to send to the next recipient
  status    print relay state: baton, revision, gates, strikes, blockers
  report    print the four-line progress report for the latest entry
  deliver   check every gate passed on one revision; print the delivery block
  render    rewrite relay.md from relay.jsonl

Exit codes: 0 ok, 1 usage or state error, 2 contract rejection, 3 delivery blocked.
"""
from __future__ import annotations

import argparse
import functools
import hashlib
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROLES = ("designer", "verifier")
RECIPIENTS = ("designer", "verifier", "final")
GATE_STATES = ("pass", "fail", "untested")
EVENT_KINDS = ("mission-change", "blocker", "unblock")
GATE_EVENTS = ("gate-promoted", "gate-rejected", "gate-instrument")
DISCOVERY_ID = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
MIN_REQUIREMENT_WORDS = 6
# Build products and VCS state inside an owned path are not implementation; pytest alone would
# otherwise change the revision on every run.
CACHE_DIRS = {".git", "__pycache__", ".pytest_cache", "node_modules", ".orchestration"}
CACHE_FILES = {".DS_Store"}
MIN_NEXT_WORDS = 4
MIN_CAUSE_WORDS = 5
OUTPUT_TAIL = 1500
GENERIC_NEXT = re.compile(
    r"^(please\s+)?(continue|proceed|keep going|carry on|go ahead|status( update)?"
    r"|update me|good (job|work)|great work|nice work|thank you|thanks|ok|okay)[.!]?$",
    re.IGNORECASE,
)
SKILL_DIR = Path(__file__).resolve().parent.parent


class RelayError(Exception):
    """A usage or state error. Printed to stderr; exit 1."""


class Rejected(Exception):
    """A contract rejection. Reasons printed to stderr; exit 2; nothing written."""

    def __init__(self, reasons: list[str]) -> None:
        super().__init__("; ".join(reasons))
        self.reasons = reasons


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def norm(path: str) -> str:
    """Normalize a user-supplied path to a posix string without a leading ./"""
    text = str(path).strip().replace("\\", "/")
    while text.startswith("./"):
        text = text[2:]
    return text.rstrip("/") or "."


def resolve(workspace: Path, path: str) -> Path:
    candidate = Path(path)
    return candidate if candidate.is_absolute() else workspace / candidate


@functools.lru_cache(maxsize=None)
def glob_re(glob: str) -> re.Pattern[str]:
    """`*` and `?` stay inside one path segment; `**` crosses directories; `**/x` also matches `x` at the root."""
    out: list[str] = []
    i = 0
    while i < len(glob):
        if glob.startswith("**/", i):
            out.append("(?:.*/)?")
            i += 3
        elif glob.startswith("**", i):
            out.append(".*")
            i += 2
        elif glob[i] == "*":
            out.append("[^/]*")
            i += 1
        elif glob[i] == "?":
            out.append("[^/]")
            i += 1
        elif glob[i] == "[" and "]" in glob[i + 1:]:
            j = glob.index("]", i + 1)
            out.append(glob[i:j + 1])
            i = j + 1
        else:
            out.append(re.escape(glob[i]))
            i += 1
    return re.compile("^" + "".join(out) + "$")


def matches(path: str, globs: list[str]) -> bool:
    return any(glob_re(norm(g)).match(path) for g in globs)


def words(text: str) -> int:
    return len(re.findall(r"[\w'’-]+", text))


def git(workspace: Path, *args: str) -> tuple[int, str]:
    try:
        proc = subprocess.run(
            ["git", "-C", str(workspace), *args],
            capture_output=True,
            text=True,
            check=False,
        )
    except FileNotFoundError:
        return 127, ""
    return proc.returncode, proc.stdout


def tail(text: str, limit: int = OUTPUT_TAIL) -> str:
    text = text or ""
    return text if len(text) <= limit else "…" + text[-limit:]


def yaml_scalar(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if value is None:
        return "null"
    if isinstance(value, (int, float)):
        return str(value)
    text = str(value)
    if text == "" or "\n" in text or ":" in text or text[0] in "-[]{}#&*!|>'\"%@`" or text != text.strip():
        return json.dumps(text, ensure_ascii=False)
    return text


def yaml_block(data: dict[str, Any], indent: int = 0) -> list[str]:
    pad = " " * indent
    lines: list[str] = []
    for key, value in data.items():
        if isinstance(value, dict):
            if not value:
                lines.append(f"{pad}{key}: {{}}")
                continue
            lines.append(f"{pad}{key}:")
            lines.extend(yaml_block(value, indent + 2))
        elif isinstance(value, list):
            if not value:
                lines.append(f"{pad}{key}: []")
                continue
            lines.append(f"{pad}{key}:")
            for item in value:
                if isinstance(item, dict):
                    inner = yaml_block(item, indent + 4)
                    lines.append(f"{pad}  - {inner[0].strip()}")
                    lines.extend(inner[1:])
                else:
                    lines.append(f"{pad}  - {yaml_scalar(item)}")
        else:
            lines.append(f"{pad}{key}: {yaml_scalar(value)}")
    return lines


class Relay:
    """State for one mission inside one workspace."""

    def __init__(self, workspace: Path, mission: str) -> None:
        self.workspace = workspace.resolve()
        self.name = mission
        self.dir = self.workspace / ".orchestration" / mission
        self.mission_path = self.dir / "mission.json"
        self.ledger_path = self.dir / "relay.jsonl"
        self.md_path = self.dir / "relay.md"
        self.manifest_dir = self.dir / "manifests"
        self.inbox_dir = self.dir / "inbox"
        self.mission: dict[str, Any] = {}
        self.entries: list[dict[str, Any]] = []

    # ----------------------------------------------------------------- state

    def exists(self) -> bool:
        return self.mission_path.is_file()

    def load(self) -> "Relay":
        if not self.exists():
            raise RelayError(
                f"no relay state at {self.dir}; run `relay init --workspace {self.workspace} --mission {self.name}`"
            )
        self.mission = json.loads(self.mission_path.read_text(encoding="utf-8"))
        validate_mission(self.mission)
        self.entries = []
        if self.ledger_path.is_file():
            for line in self.ledger_path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    self.entries.append(json.loads(line))
        return self

    def save_mission(self) -> None:
        validate_mission(self.mission)
        self.mission_path.write_text(json.dumps(self.mission, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    def append(self, entry: dict[str, Any]) -> None:
        with self.ledger_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, ensure_ascii=False, sort_keys=True) + "\n")
        self.entries.append(entry)
        self.render()

    # --------------------------------------------------------------- queries

    def handoffs(self) -> list[dict[str, Any]]:
        return [e for e in self.entries if e["kind"] == "handoff"]

    def inspections(self) -> list[dict[str, Any]]:
        return [e for e in self.entries if e["kind"] == "inspection"]

    def last_handoff(self) -> dict[str, Any] | None:
        hs = self.handoffs()
        return hs[-1] if hs else None

    def last_from(self, role: str) -> dict[str, Any] | None:
        for entry in reversed(self.handoffs()):
            if entry["from"] == role:
                return entry
        return None

    def designer_revisions(self) -> set[str]:
        return {e["revision"] for e in self.handoffs() if e["from"] == "designer"}

    def measurements(self) -> list[dict[str, Any]]:
        """Every verifier measurement in ledger order: routed handoffs and late measurements of superseded revisions."""
        return [e for e in self.entries if e["kind"] in ("handoff", "measurement") and e.get("from") == "verifier"]

    def gate_instrument(self, gate_id: str) -> str | None:
        gate = next((g for g in self.mission["gates"] if g["id"] == gate_id), None)
        return (gate or {}).get("instrument") or self.mission.get("verify_command") or None

    def instrument_fill(self, revision: str) -> dict[str, str]:
        """Placeholder values an instrument takes for one revision: {rev} path-safe id, {revision}, {manifest}, {out}."""
        rev = revision.replace(":", "-")
        return {"rev": rev, "revision": revision, "manifest": str(self.dir / "manifests" / f"{rev}.json"), "out": str(self.dir / "filed" / rev)}

    def expand(self, command: str, revision: str) -> str:
        """The instrument as it is actually fired for `revision`; a command with no placeholders is returned unchanged."""
        try:
            return command.format(**self.instrument_fill(revision))
        except (KeyError, IndexError, ValueError):
            # WHY: braces that are not placeholders (shell `${X}`, inline JSON) make format() raise; such a
            # command is compared as written.
            return command

    def discoveries(self) -> dict[str, dict[str, Any]]:
        """Every thrown discovery with its status and each role's latest run of its instrument, derived from the ledger."""
        found: dict[str, dict[str, Any]] = {}
        for entry in self.entries:
            if entry["kind"] in ("handoff", "measurement"):
                for d in entry.get("discoveries", []):
                    found[d["id"]] = {**d, "by": entry["from"], "cycle": entry["cycle"], "status": "pending", "reason": "", "runs": {}}
                for d in found.values():
                    if d["by"] != entry.get("from") and entry.get("from") in ROLES:
                        hit = next((c for c in reversed(entry.get("commands", [])) if d["instrument"]["cmd"] in c["cmd"]), None)
                        if hit:
                            d["runs"][entry["from"]] = hit["exit"]
            elif entry["kind"] == "event" and entry.get("discovery") in found:
                d = found[entry["discovery"]]
                if entry["event"] == "gate-promoted":
                    d["status"] = "promoted"
                elif entry["event"] == "gate-rejected":
                    d["status"], d["reason"] = "rejected", entry["text"]
        return found

    def pending_discoveries(self) -> list[dict[str, Any]]:
        return [d for d in self.discoveries().values() if d["status"] == "pending"]

    def locates(self, text: str) -> bool:
        """True when the text names a designer-owned file by path or basename."""
        files = set(self.owned_files()) | set(self.designer_files())
        return any(f in text or Path(f).name in text for f in files)

    def pending_cause(self) -> dict[str, Any] | None:
        """The newest verifier cause the designer has not answered yet."""
        for entry in reversed(self.entries):
            if entry["kind"] == "handoff" and entry["from"] == "designer":
                return None
            if entry["kind"] in ("handoff", "measurement") and entry.get("from") == "verifier" and (entry.get("cause") or "").strip():
                return entry
        return None

    def cause_chain(self, gate: str) -> list[str]:
        """Verifier causes for a failing gate and the designer verdicts that answered them, in ledger order."""
        lines: list[str] = []
        answering = False
        for entry in self.entries:
            if entry["kind"] in ("handoff", "measurement") and entry.get("from") == "verifier":
                cause = (entry.get("cause") or "").strip()
                if entry["gates"].get(gate) == "fail" and cause:
                    lines.append(f"cycle {entry['cycle']} verifier: {cause}")
                    answering = True
                else:
                    answering = False
            elif entry["kind"] == "handoff" and entry["from"] == "designer" and answering and entry.get("cause_verdict"):
                lines.append(f"cycle {entry['cycle']} designer: {entry['cause_verdict']}" + (f"; {entry['cause']}" if entry.get("cause") else ""))
                answering = False
        return lines

    def assigned_revision(self) -> str | None:
        """The revision the verifier was last asked to measure."""
        for entry in reversed(self.handoffs()):
            if entry["from"] == "designer" and entry["to"] == "verifier":
                return entry["revision"]
        return None

    def cycle(self) -> int:
        return len(self.handoffs())

    def gates(self, owner: str | None = None) -> list[dict[str, str]]:
        return [g for g in self.mission["gates"] if owner is None or g["owner"] == owner]

    def gate_ids(self, owner: str | None = None) -> list[str]:
        return [g["id"] for g in self.gates(owner)]

    def ordered_gates(self, gates: dict[str, str]) -> dict[str, str]:
        """Mission order, so reports and the ledger read top-down like the gate list."""
        return {g: gates[g] for g in self.gate_ids() if g in gates}

    def designer_files(self) -> list[str]:
        seen: set[str] = set()
        for entry in self.handoffs():
            if entry["from"] == "designer":
                seen.update(entry["changed_files"])
        return sorted(seen)

    def known_hashes(self) -> dict[str, str]:
        """sha256 -> 'cycle N' for every artifact and screenshot already recorded."""
        known: dict[str, str] = {}
        for entry in self.entries:
            label = f"cycle {entry['cycle']} ({entry['kind']})"
            for item in entry.get("artifacts", []) + entry.get("screenshots", []):
                known.setdefault(item["sha256"], label)
        return known

    def strikes(self) -> dict[str, list[dict[str, Any]]]:
        """Measurement gates that failed on two or more consecutive distinct revisions."""
        result: dict[str, list[dict[str, Any]]] = {}
        verifier_entries = self.measurements()
        for gate in self.gate_ids("verifier"):
            fails: list[dict[str, Any]] = []
            for entry in reversed(verifier_entries):
                state = entry["gates"].get(gate, "untested")
                if state == "pass":
                    break
                if state == "fail" and (not fails or fails[-1]["revision"] != entry["revision"]):
                    fails.append(entry)
            if len(fails) >= 2:
                result[gate] = fails
        return result

    def open_blockers(self) -> list[str]:
        blockers: list[str] = []
        for entry in self.entries:
            if entry["kind"] == "event" and entry["event"] == "blocker":
                blockers.append(entry["text"])
            elif entry["kind"] == "event" and entry["event"] == "unblock":
                blockers = [b for b in blockers if b != entry["text"]]
            elif entry["kind"] == "handoff":
                for text in entry.get("blockers", []):
                    if text not in blockers:
                        blockers.append(text)
        return blockers

    def latest_instruction(self) -> dict[str, Any] | None:
        for entry in reversed(self.entries):
            if entry["kind"] == "event" and entry["event"] == "mission-change":
                return entry
        return None

    def gate_table(self) -> dict[str, dict[str, str]]:
        """Latest recorded state per gate, with the revision it was recorded on."""
        table = {g: {"state": "untested", "revision": "-", "by": "-"} for g in self.gate_ids()}
        for entry in self.entries:
            if entry["kind"] not in ("handoff", "inspection"):
                continue
            by = entry.get("from", "orchestrator")
            for gate, state in entry.get("gates", {}).items():
                if gate in table and state != "untested":
                    table[gate] = {"state": state, "revision": entry["revision"], "by": by}
        return table

    def open_gates(self) -> list[dict[str, str]]:
        """Measurement gates not yet passed on the current revision, in mission order."""
        table = self.gate_table()
        current = self.last_from("designer")
        current_rev = current["revision"] if current else None
        return [
            g for g in self.gates("verifier")
            if table[g["id"]]["state"] != "pass" or table[g["id"]]["revision"] != current_rev
        ]

    def open_gate(self) -> dict[str, str] | None:
        gates = self.open_gates()
        return gates[0] if gates else None

    def visual_gates(self) -> list[str]:
        return [g["id"] for g in self.gates("verifier") if g.get("screenshots")]

    # -------------------------------------------------------------- revision

    def owned_files(self) -> list[str]:
        """Every existing file under the designer's ownership globs, minus exclusions and caches.

        Prepared-but-undeclared work in an owned path therefore changes the revision, so the
        verifier cannot measure a process that loads code the ledger never saw.
        """
        exclude = self.mission["exclude"]
        found: set[str] = set()
        for glob in self.mission["designer"]["owns"]:
            glob = norm(glob)
            wild = min((glob.find(ch) for ch in "*?[" if ch in glob), default=-1)
            if wild < 0:
                if (self.workspace / glob).is_file() and not matches(glob, exclude):
                    found.add(glob)
                continue
            head = glob[:wild]
            base = self.workspace / head.rsplit("/", 1)[0] if "/" in head else self.workspace
            if not base.is_dir():
                continue
            for dirpath, dirnames, filenames in os.walk(base):
                dirnames[:] = [d for d in dirnames if d not in CACHE_DIRS]
                for name in filenames:
                    if name in CACHE_FILES or name.endswith(".pyc"):
                        continue
                    rel = Path(dirpath, name).relative_to(self.workspace).as_posix()
                    if matches(rel, [glob]) and not matches(rel, exclude):
                        found.add(rel)
        return sorted(found)

    def wasted_selfchecks(self, commands: list[dict[str, Any]], manifest_path: Path | None) -> list[str]:
        """Designer self-check commands already recorded at exit 0 whose named directories hold no file changed since.

        The command's own path tokens (workspace-relative) are the only dependency signal; a command naming
        no implementation directory is left alone.
        """
        if manifest_path is None or not manifest_path.is_file():
            return []
        current = {f["path"]: f["sha256"] for f in json.loads(manifest_path.read_text(encoding="utf-8"))["files"]}
        prefix = str(self.workspace) + "/"
        reasons: list[str] = []
        for cmd in commands:
            if cmd["exit"] != 0:
                continue
            prior = next((e for e in reversed(self.handoffs()) if e["from"] == "designer"
                          and any(pc["cmd"] == cmd["cmd"] and pc["exit"] == 0 for pc in e["commands"])), None)
            if prior is None or not prior.get("manifest") or not (self.dir / prior["manifest"]).is_file():
                continue
            before = {f["path"]: f["sha256"] for f in json.loads((self.dir / prior["manifest"]).read_text(encoding="utf-8"))["files"]}
            changed = {p for p in set(before) | set(current) if before.get(p) != current.get(p)}
            if not changed:
                continue
            tokens: set[str] = set()
            for raw in re.findall(r"[\w./@-]*/[\w./@-]*", cmd["cmd"]):
                real = os.path.realpath(raw) if raw.startswith("/") else raw
                if real.startswith(prefix):
                    tokens.add(real[len(prefix):].strip("/"))
                elif raw and not raw.startswith(("/", ".", "~")):
                    tokens.add(raw.strip("/"))
            dirs = {t for t in tokens if any(f == t or f.startswith(t + "/") for f in set(before) | set(current))}
            if dirs and not any(f == d or f.startswith(d + "/") for f in changed for d in dirs):
                reasons.append(
                    f"self-check `{cmd['cmd']}` already passed at cycle {prior['cycle']} and nothing under {', '.join(sorted(dirs))} changed since; "
                    f"drop it, the cheapest command that proves this increment is enough"
                )
        return reasons

    def compute_revision(self, extra_files: list[str]) -> tuple[str, Path]:
        declared = set(self.designer_files()) | {norm(f) for f in extra_files}
        # Missions created before manifest_scope existed keep the declared-files manifest so
        # their recorded revisions stay reproducible mid-relay.
        owned = set(self.owned_files()) if self.mission.get("manifest_scope") == "owned" else set()
        tracked = sorted((declared | owned) - {"."})
        if not tracked:
            raise RelayError("no implementation files to identify a revision; pass changed files")
        files = []
        for rel in tracked:
            path = resolve(self.workspace, rel)
            files.append({"path": rel, "sha256": sha256_file(path) if path.is_file() else "missing"})
        kind = "manifest"
        commit = None
        code, _ = git(self.workspace, "rev-parse", "--is-inside-work-tree")
        if code == 0:
            code2, porcelain = git(self.workspace, "status", "--porcelain", "--untracked-files=all", "--", *tracked)
            code3, sha = git(self.workspace, "rev-parse", "HEAD")
            if code2 == 0 and code3 == 0 and not porcelain.strip():
                kind, commit = "commit", sha.strip()
        if kind == "commit" and commit:
            revision = f"git:{commit[:12]}"
        else:
            canon = json.dumps(files, sort_keys=True, separators=(",", ":")).encode("utf-8")
            revision = f"manifest:{hashlib.sha256(canon).hexdigest()[:12]}"
        self.manifest_dir.mkdir(parents=True, exist_ok=True)
        manifest_path = self.manifest_dir / f"{revision.replace(':', '-')}.json"
        manifest = {"revision": revision, "kind": kind, "commit": commit, "files": files, "created": utc_now()}
        if not manifest_path.exists():
            manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        return revision, manifest_path

    # -------------------------------------------------------------- validate

    def validate_handoff(self, payload: Any) -> dict[str, Any]:
        reasons: list[str] = []
        if not isinstance(payload, dict):
            raise Rejected(["handoff must be a JSON object"])
        sender = payload.get("from")
        recipient = payload.get("to")
        if sender not in ROLES:
            reasons.append(f"from must be one of {ROLES}, got {sender!r}")
        if recipient not in RECIPIENTS:
            reasons.append(f"to must be one of {RECIPIENTS}, got {recipient!r}")
        if sender == recipient:
            reasons.append("from and to must differ: one handoff has one recipient")
        if sender == "designer" and recipient == "final":
            reasons.append("designer cannot hand off to final; only verified evidence reaches final review")
        if reasons:
            raise Rejected(reasons)
        # A verifier throw against an earlier designer revision is a late measurement: bound to that
        # revision and recorded, never routed. Decided here because the routing and drift rules depend on it.
        assigned = self.assigned_revision() if sender == "verifier" else None
        claimed = payload.get("revision")
        superseded = bool(
            sender == "verifier" and assigned and isinstance(claimed, str)
            and claimed != assigned and claimed in self.designer_revisions()
        )

        own = self.mission[sender]["owns"]
        other_role = "verifier" if sender == "designer" else "designer"
        other = self.mission[other_role]["owns"]
        exclude = self.mission["exclude"]
        if not self.mission["designer"]["owns"] or not self.mission["verifier"]["owns"]:
            reasons.append("ownership not set for both roles; run `relay own --designer-owns ... --verifier-owns ...` first")

        changed = payload.get("changed_files", [])
        if not isinstance(changed, list) or not all(isinstance(c, str) for c in changed):
            reasons.append("changed_files must be a list of paths")
            changed = []
        changed = [norm(c) for c in changed]
        if sender == "designer" and not changed:
            reasons.append("designer handoff needs at least one changed implementation file (one inspectable increment)")
        for rel in changed:
            if matches(rel, exclude):
                reasons.append(f"changed file is excluded from the relay: {rel}")
            if own and not matches(rel, own):
                reasons.append(f"ownership conflict: {sender} does not own {rel}")
            if matches(rel, other):
                reasons.append(f"ownership conflict: {rel} belongs to the {other_role}")
        if sender == "designer" and changed and not any(resolve(self.workspace, c).is_file() for c in changed):
            reasons.append("none of the changed files exist on disk; the revision must be inspectable")

        def collect(key: str, required: bool) -> list[dict[str, str]]:
            items = payload.get(key, [])
            if not isinstance(items, list) or not all(isinstance(i, str) for i in items):
                reasons.append(f"{key} must be a list of paths")
                return []
            out: list[dict[str, str]] = []
            for raw in items:
                path = resolve(self.workspace, raw)
                if not path.exists():
                    reasons.append(f"{key[:-1]} path does not exist: {raw}")
                elif path.is_dir():
                    reasons.append(f"{key[:-1]} must be a file, not a directory: {raw}")
                else:
                    out.append({"path": norm(raw), "sha256": sha256_file(path)})
            if required and not items:
                reasons.append(f"{key} must name at least one existing file")
            return out

        artifacts = collect("artifacts", required=True)
        screenshots = collect("screenshots", required=False)
        known = self.known_hashes()
        fresh = [i for i in artifacts + screenshots if i["sha256"] not in known]
        if (artifacts or screenshots) and not fresh:
            seen = ", ".join(f"{i['path']} = {known[i['sha256']]}" for i in artifacts + screenshots)
            reasons.append(f"no new artifact: every artifact and screenshot was already recorded ({seen})")

        commands_raw = payload.get("commands", [])
        commands: list[dict[str, Any]] = []
        if not isinstance(commands_raw, list):
            reasons.append("commands must be a list of {cmd, exit, output}")
        else:
            for index, item in enumerate(commands_raw):
                if not isinstance(item, dict) or not isinstance(item.get("cmd"), str) or not item["cmd"].strip():
                    reasons.append(f"commands[{index}] needs a non-empty cmd string")
                    continue
                if not isinstance(item.get("exit"), int) or isinstance(item.get("exit"), bool):
                    reasons.append(f"commands[{index}] needs an integer exit code")
                    continue
                commands.append({"cmd": item["cmd"], "exit": item["exit"], "output": tail(str(item.get("output", "")))})
        if not commands:
            label = "self-check" if sender == "designer" else "measurement"
            reasons.append(f"{sender} handoff needs at least one {label} command with its exit code")

        # Discoveries: a requirement no gate states, thrown with a working instrument the sender fired,
        # living under the sender's own files so the other role can fire it too.
        discoveries: list[dict[str, Any]] = []
        raw_discoveries = payload.get("discoveries", [])
        known_discoveries = self.discoveries()
        gate_texts = {g["text"].strip().lower() for g in self.mission["gates"]}
        if not isinstance(raw_discoveries, list):
            reasons.append("discoveries must be a list of {id, requirement, instrument: {cmd, exit, output}, artifact, gate?}")
            raw_discoveries = []
        for index, d in enumerate(raw_discoveries):
            if not isinstance(d, dict):
                reasons.append(f"discoveries[{index}] must be an object")
                continue
            did = d.get("id")
            if not isinstance(did, str) or not DISCOVERY_ID.match(did):
                reasons.append(f"discoveries[{index}].id must be kebab-case, got {did!r}")
                continue
            if did in self.gate_ids() or did in known_discoveries or any(x["id"] == did for x in discoveries):
                reasons.append(f"discovery id {did} already exists (gate or discovery)")
            requirement = d.get("requirement")
            if not isinstance(requirement, str) or words(requirement) < MIN_REQUIREMENT_WORDS or requirement.strip().lower() in gate_texts:
                reasons.append(f"discovery {did} needs a requirement sentence ({MIN_REQUIREMENT_WORDS}+ words) that no gate already states")
                requirement = str(requirement or "")
            inst = d.get("instrument")
            if not isinstance(inst, dict) or not isinstance(inst.get("cmd"), str) or not inst["cmd"].strip() or not isinstance(inst.get("exit"), int) or isinstance(inst.get("exit"), bool):
                reasons.append(f"discovery {did}: instrument must be {{cmd, exit, output}} with the exact command and its integer exit")
                inst = {"cmd": "", "exit": -1, "output": ""}
            elif not any(c["cmd"] == inst["cmd"] and c["exit"] == inst["exit"] for c in commands):
                reasons.append(f"discovery {did}: run its instrument and list that command with its exit in commands; an instrument you have not fired is a wish")
            artifact = d.get("artifact")
            rel = norm(str(artifact or ""))
            path = resolve(self.workspace, rel) if rel else None
            if not isinstance(artifact, str) or not rel or path is None or not path.is_file():
                reasons.append(f"discovery {did}: artifact must be an existing file holding the instrument")
            elif (own and not matches(rel, own)) or matches(rel, other) or matches(rel, exclude):
                reasons.append(f"discovery {did}: the instrument must live under your own files ({', '.join(own) or 'unset'}), not a scratchpad; the other role has to fire it")
            elif not any(a["path"] == rel for a in artifacts):
                artifacts.append({"path": rel, "sha256": sha256_file(path)})
            gate = d.get("gate")
            if gate is not None and gate not in self.gate_ids():
                reasons.append(f"discovery {did}: gate must name an existing gate it sharpens, got {gate!r}")
            discoveries.append({
                "id": did, "requirement": requirement.strip(), "artifact": rel, "gate": gate,
                "instrument": {"cmd": inst["cmd"], "exit": inst["exit"], "output": tail(str(inst.get("output", "")))},
            })
        verdicts_raw = payload.get("discovery_verdicts", {})
        verdicts: dict[str, str] = {}
        if not isinstance(verdicts_raw, dict):
            reasons.append("discovery_verdicts must be a map of discovery id -> text")
        else:
            for did, text in verdicts_raw.items():
                if did not in known_discoveries or known_discoveries[did]["status"] != "pending":
                    reasons.append(f"discovery_verdicts names {did}, which is not a pending discovery")
                else:
                    verdicts[did] = str(text)

        gates_raw = payload.get("gates", {})
        gates: dict[str, str] = {g: "untested" for g in self.gate_ids()}
        if not isinstance(gates_raw, dict):
            reasons.append("gates must be a map of gate id -> pass|fail|untested")
        else:
            for gate, state in gates_raw.items():
                if gate not in gates:
                    reasons.append(f"unknown gate: {gate} (known: {', '.join(self.gate_ids())})")
                elif state not in GATE_STATES:
                    reasons.append(f"gate {gate} must be one of {GATE_STATES}, got {state!r}")
                else:
                    gates[gate] = state
        measurement = self.gate_ids("verifier")
        if sender == "verifier":
            missing = [g for g in measurement if g not in gates_raw] if isinstance(gates_raw, dict) else measurement
            if missing:
                reasons.append(f"verifier must report every measurement gate; missing: {', '.join(missing)}")
            for gate in self.gate_ids("orchestrator"):
                if gates[gate] != "untested":
                    reasons.append(f"gate {gate} is the orchestrator's independent inspection; the verifier leaves it untested")
                    gates[gate] = "untested"
            all_pass = all(gates[g] == "pass" for g in measurement)
            if all_pass and recipient != "final" and not superseded:
                reasons.append("every measurement gate passed: the handoff must go to final with a release recommendation")
            if not all_pass and recipient == "final" and not superseded:
                failing = [g for g in measurement if gates[g] == "fail"]
                untested = [g for g in measurement if gates[g] == "untested"]
                if failing:
                    reasons.append(f"release recommendation requires every measurement gate to pass; not passing: {', '.join(failing)}")
                # WHY untested may reach final under a blocker: a gate nobody can measure (no simulator, no live
                # data) must not strand a revision every other gate passed on; deliver reports it as BLOCKED.
                declared = [b for b in payload.get("blockers", []) if isinstance(b, str) and b.strip()]
                if untested and not failing and not (self.open_blockers() or declared):
                    reasons.append(f"release recommendation leaves {', '.join(untested)} untested with no open blocker; measure it or record the blocker")
            # Screenshots prove visual gates and the release; a backend gate measured mid-relay needs none.
            viewports = self.mission["viewports"]
            measured_visual = [g for g in self.visual_gates() if gates[g] != "untested"]
            if viewports and (recipient == "final" or measured_visual) and len(screenshots) < len(viewports):
                why = "release handoff" if recipient == "final" else f"gate {', '.join(measured_visual)} measured"
                reasons.append(
                    f"{why}: one screenshot per established viewport is required ({len(viewports)} viewports, {len(screenshots)} screenshots)"
                )
        else:
            for gate in self.gate_ids("orchestrator"):
                if gates[gate] != "untested":
                    reasons.append(f"gate {gate} is the orchestrator's independent inspection; the designer leaves it untested")
                    gates[gate] = "untested"
        # A reported gate is bound to the measurement that produced it: its instrument (or the mission's
        # verification command) must appear in this handoff's commands, as written or as expanded for this
        # revision ({rev}, {manifest}, {out}). A release needs every one at exit 0.
        for gate_id in measurement:
            state = gates[gate_id]
            inst = self.gate_instrument(gate_id)
            if inst is None or state == "untested":
                continue
            if sender == "designer" and state != "pass":
                continue
            forms = {inst, self.expand(inst, claimed)} if isinstance(claimed, str) else {inst}
            fired = next((c for c in reversed(commands) if any(form in c["cmd"] for form in forms)), None)
            if fired is None:
                reasons.append(f"gate {gate_id} has instrument `{inst}`; fire it to report the gate")
            elif sender == "designer" and fired["exit"] != 0:
                reasons.append(f"gate {gate_id} is claimed pass but its instrument exited {fired['exit']}")
            elif sender == "verifier" and recipient == "final" and fired["exit"] != 0:
                reasons.append(f"release recommendation requires `{inst}` at exit 0 (got {fired['exit']})")

        next_action = payload.get("next_action")
        if not isinstance(next_action, str) or words(next_action) < MIN_NEXT_WORDS or GENERIC_NEXT.match(next_action.strip()):
            reasons.append(
                f"next_action must be one executable action of at least {MIN_NEXT_WORDS} words, not status or encouragement"
            )
        expected = payload.get("expected_artifact")
        if not isinstance(expected, str) or not expected.strip():
            reasons.append("expected_artifact must name the one artifact the recipient returns")

        blockers = payload.get("blockers", [])
        if not isinstance(blockers, list) or not all(isinstance(b, str) for b in blockers):
            reasons.append("blockers must be a list of strings")
            blockers = []

        cause = payload.get("cause", "")
        if cause is not None and not isinstance(cause, str):
            reasons.append("cause must be a string")
            cause = ""
        cause = (cause or "").strip()
        strikes = self.strikes()
        if sender == "designer" and strikes:
            previous = self.last_from("designer")
            prior_cause = (previous or {}).get("cause", "")
            if words(cause) < MIN_CAUSE_WORDS:
                gate_list = ", ".join(f"{g} (revisions {', '.join(e['revision'] for e in es)})" for g, es in strikes.items())
                reasons.append(
                    f"two consecutive failures stand on {gate_list}: name the cause in `cause` ({MIN_CAUSE_WORDS}+ words) before editing"
                )
            elif cause == prior_cause:
                reasons.append("cause repeats the previous hypothesis; a different implementation hypothesis is required")
        # The cause chain: a failing measurement throws a located theory; the next designer handoff catches it.
        cause_verdict = ""
        if sender == "verifier":
            failing_now = [g for g in measurement if gates[g] == "fail"]
            if failing_now:
                if words(cause) < MIN_CAUSE_WORDS:
                    reasons.append(
                        f"a failing measurement names its cause: {MIN_CAUSE_WORDS}+ words naming the failing gate ({', '.join(failing_now)}) and the designer-owned file"
                    )
                else:
                    if not any(g in cause for g in failing_now):
                        reasons.append(f"cause must name the failing gate it explains (one of: {', '.join(failing_now)})")
                    if not self.locates(cause):
                        reasons.append("cause must name a designer-owned file; a hypothesis without a location is not actionable")
                    prev = self.measurements()[-1] if self.measurements() else None
                    if (
                        prev and prev["revision"] != claimed and (prev.get("cause") or "").strip() == cause
                        and any(prev["gates"].get(g) == "fail" for g in failing_now)
                    ):
                        reasons.append(
                            f"cause repeats cycle {prev['cycle']}'s hypothesis; the implementation changed and the gate still fails, so name a different cause"
                        )
        else:
            pending = self.pending_cause()
            raw_verdict = payload.get("cause_verdict", "")
            if pending:
                if raw_verdict not in ("confirmed", "refuted"):
                    reasons.append(
                        f"the verifier's cause from cycle {pending['cycle']} awaits a verdict: set cause_verdict to confirmed or refuted"
                    )
                else:
                    cause_verdict = raw_verdict
                    if raw_verdict == "refuted":
                        if words(cause) < MIN_CAUSE_WORDS:
                            reasons.append(
                                f"a refuted cause needs a replacement hypothesis in cause ({MIN_CAUSE_WORDS}+ words naming the gate and a designer-owned file)"
                            )
                        elif cause == (pending.get("cause") or "").strip():
                            reasons.append("replacement cause repeats the refuted hypothesis")

        revision = payload.get("revision")
        manifest_path: Path | None = None
        kind = "handoff"
        superseded_by: str | None = None
        if reasons and (sender == "designer" and not changed):
            raise Rejected(reasons)
        if sender == "designer":
            try:
                observed, manifest_path = self.compute_revision(changed)
            except RelayError as error:
                reasons.append(str(error))
                observed = None
            if observed and isinstance(revision, str) and revision and revision != observed:
                reasons.append(f"revision mismatch: claimed {revision}, observed {observed}")
            revision = observed
            reasons.extend(self.wasted_selfchecks(commands, manifest_path))
            previous = self.last_from("designer")
            if previous and observed and previous["revision"] == observed:
                reasons.append(
                    f"no implementation change: revision {observed} is unchanged since cycle {previous['cycle']}"
                )
        else:
            if assigned is None:
                reasons.append("no designer revision has been assigned to the verifier yet")
            elif superseded:
                kind, superseded_by, revision = "measurement", assigned, claimed
                candidate = self.manifest_dir / f"{claimed.replace(':', '-')}.json"
                manifest_path = candidate if candidate.is_file() else None
                previous = next((e for e in reversed(self.measurements()) if e["revision"] == claimed), None)
                if previous and previous["gates"] == gates:
                    reasons.append(
                        f"stall: same revision and same gate results as cycle {previous['cycle']}; supply the missing input or the exact correction"
                    )
            else:
                if not isinstance(revision, str) or revision != assigned:
                    reasons.append(f"revision must be the assigned revision {assigned}, got {revision!r}")
                try:
                    current, manifest_path = self.compute_revision([])
                except RelayError as error:
                    current = None
                    reasons.append(str(error))
                if current and current != assigned:
                    reasons.append(
                        f"implementation drifted during measurement: assigned {assigned}, now {current} (simultaneous writes?)"
                    )
                revision = assigned
                previous = self.last_from("verifier")
                if previous and previous["revision"] == assigned and previous["gates"] == gates:
                    reasons.append(
                        f"stall: same revision and same gate results as cycle {previous['cycle']}; supply the missing input or the exact correction"
                    )
        if reasons:
            raise Rejected(reasons)
        return {
            "kind": kind,
            "cycle": self.cycle() + 1 if kind == "handoff" else self.cycle(),
            "at": utc_now(),
            "revision": revision,
            "superseded_by": superseded_by,
            "from": sender,
            "to": recipient,
            "changed_files": changed,
            "artifacts": artifacts,
            "commands": commands,
            "screenshots": screenshots,
            "gates": gates,
            "cause": cause,
            "cause_verdict": cause_verdict,
            "next_action": next_action.strip(),
            "expected_artifact": expected.strip(),
            "blockers": blockers,
            "discoveries": discoveries,
            "discovery_verdicts": verdicts,
            "manifest": str(manifest_path.relative_to(self.dir)) if manifest_path else None,
        }

    def validate_inspection(self, payload: Any) -> dict[str, Any]:
        reasons: list[str] = []
        if not isinstance(payload, dict):
            raise Rejected(["inspection must be a JSON object"])
        current = self.last_from("designer")
        if current is None:
            raise Rejected(["nothing to inspect: no designer revision in the ledger"])
        revision = payload.get("revision")
        if revision != current["revision"]:
            reasons.append(f"inspection must target the current revision {current['revision']}, got {revision!r}")
        try:
            observed, _ = self.compute_revision([])
        except RelayError as error:
            observed = None
            reasons.append(str(error))
        if observed and observed != current["revision"]:
            reasons.append(f"implementation drifted: ledger revision {current['revision']}, on disk {observed}")
        gates_raw = payload.get("gates", {})
        gates = {g: "untested" for g in self.gate_ids()}
        inspection_ids = self.gate_ids("orchestrator")
        if not isinstance(gates_raw, dict):
            reasons.append("gates must be a map of gate id -> pass|fail")
        else:
            for gate, state in gates_raw.items():
                if gate not in inspection_ids:
                    reasons.append(f"inspection may only record orchestrator gates ({', '.join(inspection_ids)}), got {gate}")
                elif state not in ("pass", "fail"):
                    reasons.append(f"inspection gate {gate} must be pass or fail, got {state!r}")
                else:
                    gates[gate] = state
            for gate in inspection_ids:
                if gate not in gates_raw:
                    reasons.append(f"inspection must record gate {gate}")
        artifacts: list[dict[str, str]] = []
        for raw in payload.get("artifacts", []) if isinstance(payload.get("artifacts", []), list) else []:
            path = resolve(self.workspace, str(raw))
            if not path.is_file():
                reasons.append(f"inspected artifact does not exist: {raw}")
            else:
                artifacts.append({"path": norm(str(raw)), "sha256": sha256_file(path)})
        if not artifacts:
            reasons.append("inspection must name the decisive output or screenshots you inspected")
        commands: list[dict[str, Any]] = []
        for item in payload.get("commands", []) if isinstance(payload.get("commands", []), list) else []:
            if isinstance(item, dict) and isinstance(item.get("cmd"), str) and isinstance(item.get("exit"), int):
                commands.append({"cmd": item["cmd"], "exit": item["exit"], "output": tail(str(item.get("output", "")))})
        if not commands:
            reasons.append("inspection must record the verification command you ran yourself, with its exit code")
        if reasons:
            raise Rejected(reasons)
        return {
            "kind": "inspection",
            "cycle": self.cycle(),
            "at": utc_now(),
            "revision": current["revision"],
            "gates": gates,
            "artifacts": artifacts,
            "screenshots": [],
            "commands": commands,
            "notes": str(payload.get("notes", "")).strip(),
        }

    # ---------------------------------------------------------------- render

    def render(self) -> None:
        last = self.last_handoff()
        current = self.last_from("designer")
        lines = [
            f"# Relay ledger: {self.name}",
            "",
            f"Goal: {self.mission['goal']}",
            f"Workspace: {self.workspace}",
            f"Cycles: {self.cycle()}",
            f"Baton: {last['to'] if last else 'designer'}",
            f"Revision: {current['revision'] if current else 'none'}",
            "",
            "Only the orchestrator writes this file, through `relay.py`. Entries are the accepted handoffs.",
            "",
        ]
        for entry in self.entries:
            header = f"## {entry['kind']} {entry['cycle']}: {entry.get('from', 'orchestrator')} -> {entry.get('to', entry.get('event', 'ledger'))}"
            if entry.get("superseded_by"):
                header += f" (superseded by {entry['superseded_by']})"
            lines.append(header)
            lines.append("")
            lines.append("```yaml")
            view = dict(entry)
            if isinstance(view.get("gates"), dict):
                view["gates"] = self.ordered_gates(view["gates"])
            for key in ("artifacts", "screenshots"):
                if key in view:
                    view[key] = [f"{i['path']} ({i['sha256'][:12]})" for i in view[key]]
            lines.extend(yaml_block(view))
            lines.append("```")
            lines.append("")
        self.md_path.write_text("\n".join(lines), encoding="utf-8")

    # ---------------------------------------------------------------- packet

    def return_schema(self, sender: str) -> str:
        gates = {g: "pass|fail|untested" for g in self.gate_ids("verifier")}
        for gate in self.gate_ids("orchestrator"):
            gates[gate] = "untested"
        schema = {
            "from": sender,
            "to": "verifier" if sender == "designer" else "designer|final",
            "revision": "<revision you worked on>" if sender == "verifier" else "<omit; the ledger computes it>",
            "changed_files": ["<paths you changed>"],
            "artifacts": ["<existing file paths; at least one must be new>"],
            "commands": [{"cmd": "<exact command>", "exit": 0, "output": "<relevant output>"}],
            "screenshots": ["<paths>"],
            "gates": gates,
            "cause": ("<required when any gate fails: the failing gate id, the hypothesis, and the designer-owned file>" if sender == "verifier"
                      else "<required after a strike notice or when refuting the verifier's cause>"),
            "next_action": "<one executable action for the recipient>",
            "expected_artifact": "<the one artifact the recipient must return>",
            "blockers": [],
            **({"cause_verdict": "<confirmed|refuted when the packet shows a verifier cause; omit otherwise>"} if sender == "designer" else {}),
            "discoveries": [{"id": "<kebab-case>", "requirement": "<one sentence stating a requirement no gate states>", "instrument": {"cmd": "<exact command you ran; also listed in commands>", "exit": 0, "output": "<what it showed>"}, "artifact": "<file under your own globs holding the instrument>", "gate": "<existing gate id this sharpens, else omit>"}],
            "discovery_verdicts": {},
        }
        return json.dumps(schema, indent=2)

    def packet(self, recipient: str | None) -> str:
        last = self.last_handoff()
        if recipient is None:
            recipient = last["to"] if last else "designer"
        if recipient == "final":
            return "Every measurement gate passed. Run your own inspection: `relay inspect`, then `relay deliver`."
        if recipient not in ROLES:
            raise RelayError(f"packet recipient must be designer, verifier, or final; got {recipient}")
        mission = self.mission
        own = mission[recipient]["owns"]
        other_role = "verifier" if recipient == "designer" else "designer"
        other = mission[other_role]["owns"]
        current = self.last_from("designer")
        out: list[str] = []
        out.append(f"RELAY HANDOFF | mission {self.name} | cycle {self.cycle() + 1} | to: {recipient}")
        out.append(f"Goal: {mission['goal']}")
        if mission.get("summary"):
            out.append(f"Context: {mission['summary']}")
        instruction = self.latest_instruction()
        if instruction:
            out.append(f"Newest user instruction (overrides everything below): {instruction['text']}")
        out.append("")
        out.append(f"You own only: {', '.join(own)}")
        out.append(f"Do not write: {', '.join(other) or '(none set)'}")
        if mission["exclude"]:
            out.append(f"Excluded from the relay (never use, never revive): {', '.join(mission['exclude'])}")
        out.append("")
        if recipient == "verifier":
            if current is None:
                raise RelayError("no designer revision to verify yet")
            filed = self.inbox_dir / f"{self.cycle() + 1}-verifier.json"
            if filed.is_file():
                try:
                    self.validate_handoff(json.loads(filed.read_text(encoding="utf-8")))
                    why = ["(it validates now; submit it as is)"]
                except (Rejected, RelayError, json.JSONDecodeError) as error:
                    why = getattr(error, "reasons", [str(error)])
                out.append(f"A harness result is already filed at {filed}. It was not accepted because:")
                out.extend(f"  - {reason}" for reason in why)
                out.append("Fill those fields in that file and submit it. Do not rerun the harness unless its evidence is stale.")
                out.append("")
            out.append(f"Measure revision {current['revision']} exactly. Manifest: {self.dir / current['manifest']}" if current.get("manifest") else f"Measure revision {current['revision']} exactly.")
            out.append(f"Changed files: {', '.join(current['changed_files'])}")
            out.append("Designer self-check:")
            for cmd in current["commands"]:
                out.append(f"  - `{cmd['cmd']}` exit {cmd['exit']}")
            if current["artifacts"]:
                out.append("Designer artifacts: " + ", ".join(i["path"] for i in current["artifacts"]))
            claimed = [g for g in self.gate_ids("verifier") if current["gates"].get(g, "untested") != "untested"]
            out.append("Designer claims (self-reported, unmeasured): " + (", ".join(claimed) or "none"))
            if current.get("cause_verdict"):
                before = self.entries[: self.entries.index(current)]
                answered = next((e for e in reversed(before) if e["kind"] in ("handoff", "measurement") and e.get("from") == "verifier" and (e.get("cause") or "").strip()), None)
                label = f"cycle-{answered['cycle']}" if answered else "earlier"
                out.append(f"Designer's verdict on your {label} cause: {current['cause_verdict']}" + (f" — {current['cause']}" if current.get("cause") else ""))
            out.append(f"Designer's verification request: {current['next_action']}")
            out.append(f"Expected artifact from you: {current['expected_artifact']}")
            out.append("")
            out.append("Measurement gates (report every one as pass, fail, or untested; fire its instrument to report it):")
            for gate in self.gates("verifier"):
                inst = self.gate_instrument(gate["id"])
                out.append(f"  - {gate['id']}: {gate['text']}" + (f"  [instrument: `{inst}`]" if inst else ""))
            if mission["viewports"]:
                visual = self.visual_gates()
                when = "on the release handoff" + (f" and whenever you report {', '.join(visual)}" if visual else "")
                out.append(f"Established viewports (one screenshot each {when}): {', '.join(mission['viewports'])}")
            if mission.get("verify_command"):
                out.append(f"Repeatable verification command: `{mission['verify_command']}`")
            out.append("")
            out.append("Rules: measure this exact revision on the live target with real data. Measure the gates the")
            out.append("designer claims and any gate its changed files could break; report the rest untested. A release")
            out.append("recommendation needs every gate measured on this one revision. Record actual commands, exit codes,")
            out.append("and console results. Leave the orchestrator's inspection gate untested. If any measured gate fails,")
            out.append("send one prioritized correction to the designer (to: designer). If every gate passes, send a")
            out.append("release recommendation (to: final). Do not edit implementation files. Run the instrument in the")
            out.append("foreground and file in the turn it exits; never end a turn with a measurement in flight.")
        else:
            verdict = self.last_from("verifier")
            if current is None:
                out.append("No revision is in the ledger yet. If a usable draft exists, submit it as your first handoff.")
                out.append("Otherwise produce one inspectable increment; claim every open gate it reaches.")
            else:
                out.append(f"Current revision: {current['revision']}")
            open_gates = self.open_gates()
            if open_gates:
                out.append("Open gates (claim every one your increment reaches; a claim needs its instrument fired at exit 0):")
                for gate in open_gates:
                    inst = self.gate_instrument(gate["id"])
                    out.append(f"  - {gate['id']}: {gate['text']}" + (f"  [instrument: `{inst}`]" if inst else ""))
            if verdict and verdict["to"] == "designer":
                out.append(f"Prioritized correction from the verifier: {verdict['next_action']}")
                out.append(f"Expected artifact from you: {verdict['expected_artifact']}")
                out.append("Raw evidence:")
                for cmd in verdict["commands"]:
                    out.append(f"  - `{cmd['cmd']}` exit {cmd['exit']}")
                    if cmd["output"]:
                        out.append("    " + cmd["output"].replace("\n", "\n    "))
                for item in verdict["artifacts"]:
                    out.append(f"  - artifact {item['path']}")
                for item in verdict["screenshots"]:
                    out.append(f"  - screenshot {item['path']}")
                out.append("Gate results on that revision:")
                for gid in self.gate_ids("verifier"):
                    out.append(f"  - {gid}: {verdict['gates'].get(gid, 'untested')}")
            pending_cause = self.pending_cause()
            if pending_cause:
                out.append("")
                out.append(f"Verifier's cause (cycle {pending_cause['cycle']}, throw): {pending_cause['cause']}")
                out.append("Answer it in cause_verdict: confirmed or refuted; a refuted cause needs your replacement in cause.")
            for gid in self.gate_ids("verifier"):
                chain = self.cause_chain(gid)
                if len(chain) >= 2:
                    out.append(f"Hypothesis chain for {gid}:")
                    out.extend(f"  - {line}" for line in chain)
            last_routed = max((i for i, e in enumerate(self.entries) if e["kind"] == "handoff" and e["from"] == "verifier"), default=-1)
            for entry in (e for e in self.entries[last_routed + 1:] if e["kind"] == "measurement"):
                out.append("")
                out.append(f"Measurement of superseded revision {entry['revision']} (verifier, recorded at cycle {entry['cycle']}, superseded by {entry['superseded_by']}):")
                out.append("  Gate results on that revision: " + ", ".join(f"{g}: {entry['gates'].get(g, 'untested')}" for g in self.gate_ids("verifier")))
                if entry.get("cause"):
                    out.append(f"  Cause: {entry['cause']}")
                out.append(f"  Correction it carried: {entry['next_action']}")
                out.append("  Raw evidence:")
                for cmd in entry["commands"]:
                    out.append(f"    - `{cmd['cmd']}` exit {cmd['exit']}")
                    if cmd["output"]:
                        out.append("      " + cmd["output"].replace("\n", "\n      "))
                for item in entry["artifacts"]:
                    out.append(f"    - artifact {item['path']}")
                for item in entry["screenshots"]:
                    out.append(f"    - screenshot {item['path']}")
            strikes = self.strikes()
            if strikes:
                out.append("")
                out.append("STRIKE NOTICE: the same gate failed on two consecutive revisions. Name the cause in `cause`")
                out.append("before editing and change the implementation hypothesis. Raw evidence from both failures:")
                for gid, entries in strikes.items():
                    for entry in entries:
                        evidence = ", ".join(i["path"] for i in entry["artifacts"] + entry["screenshots"]) or "(no files)"
                        out.append(f"  - {gid} on {entry['revision']} (cycle {entry['cycle']}): {evidence}")
            out.append("")
            out.append("Rules: one increment, as large as the open gates allow. A new revision re-opens every gate, so")
            out.append("when the gates are independent finish the whole feature before asking for measurement; ask early")
            out.append("only for a gate you cannot check yourself. Self-check is the cheapest command that proves each")
            out.append("claimed gate (a targeted test, a curl, a script): not the full suite, and no new tests beyond the")
            out.append("gate's stated behavior. Report exact commands with exit codes. Do not touch verification artifacts.")
        blockers = self.open_blockers()
        if blockers:
            out.append("")
            out.append("Open external blockers: " + "; ".join(blockers))
        thrown = [d for d in self.pending_discoveries() if d["by"] != recipient]
        if thrown:
            out.append("")
            out.append("Discoveries thrown to you (requirements no gate states, each with a working instrument):")
            for d in thrown:
                out.append(f"  - {d['id']} ({d['by']}, cycle {d['cycle']}): {d['requirement']}")
                out.append(f"    instrument: `{d['instrument']['cmd']}` exited {d['instrument']['exit']} for the {d['by']}; artifact {d['artifact']}")
                if d.get("gate"):
                    out.append(f"    sharpens gate {d['gate']}")
                out.append("    Fire it on this revision and record the exit in your commands. The orchestrator promotes it to a gate or rejects it.")
        mine = [d["id"] for d in self.pending_discoveries() if d["by"] == recipient]
        if mine:
            out.append("")
            out.append("Your discoveries awaiting the orchestrator's decision: " + ", ".join(mine))
        out.append("")
        out.append("If you found a requirement no gate states, throw it in `discoveries` with the instrument you fired;")
        out.append("the instrument file must live under your own files so the other role can fire it.")
        out.append("")
        inbox = self.inbox_dir / f"{self.cycle() + 1}-{recipient}.json"
        out.append(f"Write your handoff as JSON in this shape to {inbox} and reply with that path plus one line.")
        out.append("If you cannot write there, reply with the JSON in exactly one fenced ```json block instead:")
        out.append(self.return_schema(recipient))
        return "\n".join(out)

    # ---------------------------------------------------------------- status

    def status(self) -> str:
        last = self.last_handoff()
        current = self.last_from("designer")
        lines = [
            f"mission: {self.name}",
            f"goal: {self.mission['goal']}",
            f"workspace: {self.workspace}",
            f"cycles: {self.cycle()}",
            f"baton: {last['to'] if last else 'designer'}",
            f"revision: {current['revision'] if current else 'none'}",
        ]
        late = [e for e in self.measurements() if e.get("superseded_by")]
        if late:
            lines.append("late measurements: " + "; ".join(f"{e['revision']} (recorded at cycle {e['cycle']}, superseded by {e['superseded_by']})" for e in late))
        discover = self.mission.get("discover", [])
        if discover:
            lines.append(f"undiscovered: {', '.join(discover)}  (run `relay own` after startup discovery)")
        lines.append("gates:")
        for gate in self.gates():
            row = self.gate_table()[gate["id"]]
            lines.append(f"  {gate['id']:<24} {row['state']:<9} {row['revision']:<22} {row['by']}  ({gate['owner']})")
        lines.append("open gates: " + (", ".join(g["id"] for g in self.open_gates()) or "none"))
        found = self.discoveries()
        if found:
            lines.append("discoveries:")
            for d in found.values():
                runs = ", ".join(f"{r} exit {x}" for r, x in d["runs"].items()) or "not yet fired by the other role"
                lines.append(f"  {d['id']:<24} {d['status']:<9} by {d['by']} cycle {d['cycle']}  {runs}")
                lines.append(f"    {d['requirement']}  [`{d['instrument']['cmd']}` exit {d['instrument']['exit']}]")
        strikes = self.strikes()
        if strikes:
            lines.append("strikes: " + "; ".join(f"{g} x{len(es)}" for g, es in strikes.items()))
        blockers = self.open_blockers()
        if blockers:
            lines.append("blockers: " + "; ".join(blockers))
        if last:
            lines.append(f"next action ({last['to']}): {last['next_action']}")
            lines.append(f"expected artifact: {last['expected_artifact']}")
        return "\n".join(lines)

    def report(self) -> str:
        if not self.entries:
            raise RelayError("no entries yet; nothing to report")
        latest = self.entries[-1]
        prior = self.entries[-2] if len(self.entries) > 1 else None
        if latest["kind"] == "event":
            evidence = f"{latest['event']}: {latest['text']}"
        else:
            files = [i["path"] for i in latest.get("artifacts", []) + latest.get("screenshots", [])]
            cmds = [f"`{c['cmd']}` exit {c['exit']}" for c in latest.get("commands", [])]
            evidence = "; ".join(files + cmds) or "none"
        changes: list[str] = []
        prior_gates = (prior or {}).get("gates", {}) if prior and prior["kind"] != "event" else {}
        for gate, state in self.ordered_gates(latest.get("gates", {})).items():
            before = prior_gates.get(gate, "untested")
            if before != state:
                changes.append(f"{gate} {before}->{state}")
        last = self.last_handoff()
        next_action = last["next_action"] if last else "route the first handoff"
        return "\n".join(
            [
                f"Revision: {latest.get('revision', 'none')}" + (f" (superseded by {latest['superseded_by']})" if latest.get("superseded_by") else ""),
                f"New evidence: {evidence}",
                f"Gate changes: {', '.join(changes) or 'none'}",
                f"Next action: {next_action}",
            ]
        )

    def deliver(self) -> tuple[int, str]:
        current = self.last_from("designer")
        if current is None:
            return 2, "NOT DELIVERABLE: no designer revision in the ledger"
        revision = current["revision"]
        problems: list[str] = []
        verdict = self.last_from("verifier")
        if verdict is None or verdict["revision"] != revision:
            problems.append(f"no verifier measurement of revision {revision}")
        else:
            for gate in self.gate_ids("verifier"):
                if verdict["gates"].get(gate) != "pass":
                    problems.append(f"measurement gate {gate}: {verdict['gates'].get(gate, 'untested')}")
        inspection = next((e for e in reversed(self.inspections()) if e["revision"] == revision), None)
        if inspection is None:
            problems.append(f"no orchestrator inspection of revision {revision}")
        else:
            for gate in self.gate_ids("orchestrator"):
                if inspection["gates"].get(gate) != "pass":
                    problems.append(f"inspection gate {gate}: {inspection['gates'].get(gate, 'untested')}")
        try:
            observed, _ = self.compute_revision([])
        except RelayError as error:
            observed = None
            problems.append(str(error))
        if observed and observed != revision:
            problems.append(f"implementation on disk is {observed}, ledger revision is {revision}")
        for d in self.pending_discoveries():
            problems.append(f"undecided discovery {d['id']} (by {d['by']}, cycle {d['cycle']}): {d['requirement']} -> relay gate --promote or --reject")
        blockers = self.open_blockers()
        completed = [g for g, row in self.gate_table().items() if row["state"] == "pass" and row["revision"] == revision]
        if problems:
            head = "BLOCKED" if blockers else "NOT DELIVERABLE"
            lines = [f"{head}: revision {revision}"]
            lines += [f"  - {p}" for p in problems]
            lines.append(f"  completed gates on this revision: {', '.join(completed) or 'none'}")
            if blockers:
                lines.append("  external blockers: " + "; ".join(blockers))
            return (3 if blockers else 2), "\n".join(lines)
        manifest_path = self.dir / current["manifest"] if current.get("manifest") else None
        files = json.loads(manifest_path.read_text(encoding="utf-8"))["files"] if manifest_path and manifest_path.is_file() else []
        lines = [
            f"DELIVERED: revision {revision}",
            "Changed files:",
        ]
        lines += [f"  - {f['path']} ({f['sha256'][:12]})" for f in files] or ["  - " + ", ".join(self.designer_files())]
        lines.append("Verification command (run by the orchestrator):")
        lines += [f"  - `{c['cmd']}` exit {c['exit']}" for c in (inspection or {}).get("commands", [])]
        if self.mission.get("verify_command"):
            lines.append(f"  - mission verify_command: `{self.mission['verify_command']}`")
        lines.append("Screenshots:")
        lines += [f"  - {s['path']}" for s in (verdict or {}).get("screenshots", [])] or ["  - none recorded"]
        lines.append("Gates: all pass on this revision")
        lines += [f"  - {g}" for g in self.gate_ids()]
        lines.append("External blockers: none")
        if blockers:
            lines[-1] = "External blockers: " + "; ".join(blockers)
            lines[0] = f"BLOCKED (all gates pass): revision {revision}"
            return 3, "\n".join(lines)
        return 0, "\n".join(lines)


# ------------------------------------------------------------------ mission

def validate_mission(mission: dict[str, Any]) -> None:
    required = ("mission", "goal", "gates", "designer", "verifier", "exclude", "viewports")
    for key in required:
        if key not in mission:
            raise RelayError(f"mission.json missing key: {key}")
    if not isinstance(mission["gates"], list) or not mission["gates"]:
        raise RelayError("mission.json needs a non-empty gates list")
    ids: set[str] = set()
    for gate in mission["gates"]:
        for key in ("id", "text", "owner"):
            if not isinstance(gate.get(key), str) or not gate[key]:
                raise RelayError(f"gate missing {key}: {gate}")
        if gate["owner"] not in ("verifier", "orchestrator"):
            raise RelayError(f"gate owner must be verifier or orchestrator: {gate['id']}")
        if "screenshots" in gate and not isinstance(gate["screenshots"], bool):
            raise RelayError(f"gate screenshots must be true or false: {gate['id']}")
        if "instrument" in gate and (not isinstance(gate["instrument"], str) or not gate["instrument"].strip()):
            raise RelayError(f"gate instrument must be a non-empty command: {gate['id']}")
        if "origin" in gate and not isinstance(gate["origin"], dict):
            raise RelayError(f"gate origin must be an object: {gate['id']}")
        if gate["id"] in ids:
            raise RelayError(f"duplicate gate id: {gate['id']}")
        ids.add(gate["id"])
    if not any(g["owner"] == "verifier" for g in mission["gates"]):
        raise RelayError("mission needs at least one verifier-owned measurement gate")
    for role in ROLES:
        owns = mission[role].get("owns")
        if not isinstance(owns, list) or not all(isinstance(o, str) for o in owns):
            raise RelayError(f"{role}.owns must be a list of globs")
    overlap = set(mission["designer"]["owns"]) & set(mission["verifier"]["owns"])
    if overlap:
        raise RelayError(f"ownership globs must be disjoint; shared: {', '.join(sorted(overlap))}")
    for key in ("exclude", "viewports"):
        if not isinstance(mission[key], list):
            raise RelayError(f"{key} must be a list")
    mission.setdefault("verify_command", None)
    mission.setdefault("discover", [])
    mission.setdefault("summary", "")


def parse_gate(spec: str) -> dict[str, str]:
    """`id=text` or `id=text@orchestrator`."""
    if "=" not in spec:
        raise RelayError(f"gate must be id=text[@owner]: {spec}")
    gate_id, rest = spec.split("=", 1)
    owner = "verifier"
    if "@" in rest:
        rest, owner = rest.rsplit("@", 1)
    return {"id": gate_id.strip(), "text": rest.strip(), "owner": owner.strip()}


def load_preset(spec: str) -> dict[str, Any]:
    path = Path(spec)
    if not path.is_file():
        path = SKILL_DIR / "missions" / f"{spec}.json"
    if not path.is_file():
        raise RelayError(f"preset not found: {spec} (looked in {SKILL_DIR / 'missions'})")
    return json.loads(path.read_text(encoding="utf-8"))


def find_mission(workspace: Path, name: str | None) -> str:
    if name:
        return name
    root = workspace / ".orchestration"
    candidates = [p.name for p in root.iterdir() if (p / "mission.json").is_file()] if root.is_dir() else []
    if len(candidates) == 1:
        return candidates[0]
    if not candidates:
        raise RelayError(f"no missions under {root}; pass --mission or run `relay init`")
    raise RelayError(f"several missions under {root}: {', '.join(sorted(candidates))}; pass --mission")


def read_payload(spec: str) -> Any:
    text = sys.stdin.read() if spec == "-" else Path(spec).read_text(encoding="utf-8")
    text = text.strip()
    fenced = re.search(r"```(?:json)?\s*\n(.*?)```", text, re.DOTALL)
    if fenced and not text.startswith("{"):
        text = fenced.group(1)
    try:
        return json.loads(text)
    except json.JSONDecodeError as error:
        raise RelayError(f"payload is not valid JSON: {error}") from error


# --------------------------------------------------------------------- cli

def cmd_init(args: argparse.Namespace) -> int:
    workspace = Path(args.workspace).resolve()
    mission: dict[str, Any] = load_preset(args.preset) if args.preset else {}
    if args.mission:
        mission["mission"] = args.mission
    if args.goal:
        mission["goal"] = args.goal
    if args.gate:
        mission["gates"] = [parse_gate(g) for g in args.gate]
    mission.setdefault("designer", {"owns": []})
    mission.setdefault("verifier", {"owns": []})
    mission.setdefault("exclude", [])
    mission.setdefault("viewports", [])
    mission.setdefault("manifest_scope", "owned")
    apply_own(mission, args)
    if "mission" not in mission:
        raise RelayError("--mission is required unless the preset names one")
    validate_mission(mission)
    relay = Relay(workspace, mission["mission"])
    if relay.exists():
        raise RelayError(f"relay state already exists at {relay.dir}; resume with `relay status`")
    relay.dir.mkdir(parents=True, exist_ok=True)
    relay.manifest_dir.mkdir(exist_ok=True)
    relay.inbox_dir.mkdir(exist_ok=True)
    relay.mission = mission
    relay.save_mission()
    relay.ledger_path.touch()
    relay.render()
    print(f"initialized {relay.dir}")
    print(relay.status())
    return 0


def apply_own(mission: dict[str, Any], args: argparse.Namespace) -> None:
    discover = list(mission.get("discover", []))
    if getattr(args, "designer_owns", None):
        mission["designer"]["owns"] = list(args.designer_owns)
        discover = [d for d in discover if d != "designer.owns"]
    if getattr(args, "verifier_owns", None):
        mission["verifier"]["owns"] = list(args.verifier_owns)
        discover = [d for d in discover if d != "verifier.owns"]
    if getattr(args, "exclude", None):
        mission["exclude"] = sorted(set(mission["exclude"]) | set(args.exclude))
        discover = [d for d in discover if d != "exclude"]
    if getattr(args, "viewport", None):
        mission["viewports"] = list(args.viewport)
        discover = [d for d in discover if d != "viewports"]
    if getattr(args, "verify_command", None):
        mission["verify_command"] = args.verify_command
        discover = [d for d in discover if d != "verify_command"]
    if getattr(args, "unexclude", None):
        for glob in args.unexclude:
            if glob not in mission["exclude"]:
                raise RelayError(f"not excluded: {glob} (excluded: {', '.join(mission['exclude']) or 'nothing'})")
            mission["exclude"] = [e for e in mission["exclude"] if e != glob]
    if getattr(args, "no_exclude", False):
        discover = [d for d in discover if d != "exclude"]
    mission["discover"] = discover


def cmd_own(args: argparse.Namespace) -> int:
    relay = open_relay(args)
    apply_own(relay.mission, args)
    relay.save_mission()
    relay.render()
    print(relay.status())
    return 0


def cmd_revision(args: argparse.Namespace) -> int:
    relay = open_relay(args)
    revision, manifest = relay.compute_revision(args.files or [])
    print(revision)
    print(manifest)
    return 0


def cmd_handoff(args: argparse.Namespace) -> int:
    relay = open_relay(args)
    payload = read_payload(args.input)
    entry = relay.validate_handoff(payload)
    if args.input != "-" and not Path(args.input).resolve().is_relative_to(relay.inbox_dir):
        entry["input"] = str(Path(args.input).resolve())
    elif args.input != "-":
        entry["input"] = str(Path(args.input).resolve().relative_to(relay.dir))
    if entry["kind"] == "measurement":
        last = relay.last_handoff()
        line = (f"measurement of superseded revision {entry['revision']} (assigned now {entry['superseded_by']}); "
                f"baton unchanged: {last['to'] if last else 'designer'}")
    else:
        line = f"cycle {entry['cycle']} {entry['from']} -> {entry['to']} revision {entry['revision']}"
    if args.dry_run:
        print(f"VALID (dry run): {line}")
        return 0
    relay.append(entry)
    print(("RECORDED: " if entry["kind"] == "measurement" else "ACCEPTED: ") + line)
    print(f"ledger: {relay.md_path}")
    return 0


def results_to_handoff(relay: Relay, results: dict[str, Any], results_path: str, command: str, exit_code: int, output: str) -> dict[str, Any]:
    """Compose a verifier handoff from a harness results file.

    Accepts gates as {id: pass|fail|untested} or as a list of {gate|id, passed|ok|state, skipped?, evidence?: [paths]}.
    Evidence paths ending in .png become screenshots; everything else, plus the results file, becomes artifacts.
    A full pass routes to final with a release recommendation; anything else routes to the designer and leaves
    `cause` empty, which the validator rejects, so the verifier only has to supply the judgment the harness cannot.
    """
    gates: dict[str, str] = {}
    artifacts: list[str] = [norm(results_path)]
    screenshots: list[str] = []
    raw_gates = results.get("gates", {})
    items = raw_gates.items() if isinstance(raw_gates, dict) else [(g.get("gate") or g.get("id"), g) for g in raw_gates if isinstance(g, dict)]
    for gate_id, value in items:
        if not isinstance(gate_id, str):
            continue
        if isinstance(value, str):
            gates[gate_id] = value
            continue
        if value.get("skipped"):
            gates[gate_id] = "untested"
        else:
            verdict = value.get("passed", value.get("ok", value.get("state")))
            gates[gate_id] = "pass" if verdict in (True, "pass", "PASS") else "fail" if verdict in (False, "fail", "FAIL") else "untested"
        for path in value.get("evidence", []) or []:
            if not isinstance(path, str):
                continue
            target = screenshots if path.lower().endswith(".png") else artifacts
            if norm(path) not in target:
                target.append(norm(path))
    for gate_id in relay.gate_ids("verifier"):
        gates.setdefault(gate_id, "untested")
    for gate in relay.gates("verifier"):
        # the harness's own exit answers "one repeatable command reproduces the results"
        if gate["id"] not in {k for k, v in gates.items() if v != "untested"} and "repeatable" in gate["id"]:
            gates[gate["id"]] = "pass" if exit_code == 0 else "fail"
    measurement = relay.gate_ids("verifier")
    failing = [g for g in measurement if gates[g] == "fail"]
    untested = [g for g in measurement if gates[g] == "untested"]
    all_pass = not failing and not untested
    assigned = relay.assigned_revision()
    revision = results.get("revision") if isinstance(results.get("revision"), str) and str(results.get("revision")).startswith(("git:", "manifest:")) else assigned
    if all_pass:
        next_action = f"Recommend release of revision {revision}: every measurement gate passed with `{command}` at exit {exit_code}"
        expected = "orchestrator inspection of the decisive output and screenshots"
    else:
        what = ", ".join(failing) if failing else ", ".join(untested)
        next_action = f"Fix the gates the harness reports as {'failing' if failing else 'untested'} ({what}); evidence: {', '.join(artifacts[:4])}"
        expected = f"a new designer revision on which {what} passes"
    return {
        "from": "verifier",
        "to": "final" if all_pass else "designer",
        "revision": revision,
        "changed_files": [p for p in artifacts + screenshots if relay.mission["verifier"]["owns"] and matches(p, relay.mission["verifier"]["owns"])],
        "artifacts": artifacts,
        "screenshots": screenshots,
        "commands": [{"cmd": command, "exit": exit_code, "output": output}],
        "gates": gates,
        "cause": "",
        "next_action": next_action,
        "expected_artifact": expected,
        "blockers": [],
    }


def cmd_file(args: argparse.Namespace) -> int:
    relay = open_relay(args)
    command = args.command or relay.mission.get("verify_command")
    if not command:
        raise RelayError("no command: pass --command or set the mission verify_command")
    assigned = relay.assigned_revision()
    if assigned is None:
        raise RelayError("no designer revision has been assigned to the verifier yet")
    fill = relay.instrument_fill(assigned)
    command = relay.expand(command, assigned)
    args.results = relay.expand(args.results, assigned)
    if args.exec:
        env = {**os.environ, "RELAY_REVISION": assigned, "RELAY_MANIFEST": fill["manifest"], "RELAY_OUT": fill["out"], "RELAY_WORKSPACE": str(relay.workspace)}
        Path(fill["out"]).mkdir(parents=True, exist_ok=True)
        proc = subprocess.run(command, shell=True, cwd=relay.workspace, capture_output=True, text=True, check=False, env=env)
        exit_code, output = proc.returncode, tail((proc.stdout or "") + (proc.stderr or ""))
    elif args.exit is None:
        raise RelayError("pass --exit N (the harness's exit code) or --exec to run the command here")
    else:
        exit_code, output = args.exit, args.output or ""
    results_path = resolve(relay.workspace, args.results)
    if not results_path.is_file():
        raise RelayError(f"results file not found: {args.results}")
    try:
        results = json.loads(results_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise RelayError(f"results file is not JSON: {error}") from error
    payload = results_to_handoff(relay, results, args.results, command, exit_code, output)
    relay.inbox_dir.mkdir(parents=True, exist_ok=True)
    inbox = relay.inbox_dir / f"{relay.cycle() + 1}-verifier.json"
    inbox.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    measurement = relay.gate_ids("verifier")
    failing = [g for g in measurement if payload["gates"][g] == "fail"]
    untested = [g for g in measurement if payload["gates"][g] == "untested"]
    if not failing and untested:
        # The harness measured nothing it can act on for these gates; only the verifier can measure them or name the blocker.
        print(f"FILED, NOT ACCEPTED: {inbox}", file=sys.stderr)
        print(f"The harness left {', '.join(untested)} untested; the verifier measures them or records the blocker, then submits the file.", file=sys.stderr)
        return 2
    try:
        entry = relay.validate_handoff(payload)
    except Rejected as rejection:
        print(f"FILED, NOT ACCEPTED: {inbox}", file=sys.stderr)
        print("The harness result needs the verifier's judgment before it can enter the ledger:", file=sys.stderr)
        for reason in rejection.reasons:
            print(f"  - {reason}", file=sys.stderr)
        print(f"Fill the missing fields in that file, then: relay handoff -i {inbox}", file=sys.stderr)
        return 2
    entry["input"] = str(inbox.relative_to(relay.dir))
    relay.append(entry)
    if entry["kind"] == "measurement":
        print(f"RECORDED: measurement of superseded revision {entry['revision']} (assigned now {entry['superseded_by']}) filed from {args.results}")
    else:
        print(f"ACCEPTED: cycle {entry['cycle']} verifier -> {entry['to']} revision {entry['revision']} filed from {args.results}")
    if entry["to"] == "final":
        print("Every measurement gate passed. Next: `relay inspect`, then `relay deliver`.")
    return 0


def cmd_inspect(args: argparse.Namespace) -> int:
    relay = open_relay(args)
    entry = relay.validate_inspection(read_payload(args.input))
    relay.append(entry)
    print(f"RECORDED: inspection of revision {entry['revision']}: " + ", ".join(f"{g}={s}" for g, s in entry["gates"].items() if s != "untested"))
    return 0


def cmd_event(args: argparse.Namespace) -> int:
    relay = open_relay(args)
    text = args.text.strip()
    if not text:
        raise RelayError("--text must not be empty")
    if args.kind == "unblock" and text not in relay.open_blockers():
        # WHY: an unblock clears a blocker only by its exact text; a silent no-op left a lifted blocker open on the live ledger.
        listed = "\n".join(f"  - {b}" for b in relay.open_blockers()) or "  (none)"
        raise RelayError(f"no open blocker has that exact text; open blockers:\n{listed}")
    current = relay.last_from("designer")
    relay.append(
        {
            "kind": "event",
            "cycle": relay.cycle(),
            "at": utc_now(),
            "revision": current["revision"] if current else None,
            "event": args.kind,
            "text": text,
            "gates": {},
        }
    )
    print(f"RECORDED: {args.kind}: {text}")
    return 0


def cmd_gate(args: argparse.Namespace) -> int:
    relay = open_relay(args)
    current = relay.last_from("designer")
    base = {"kind": "event", "cycle": relay.cycle(), "at": utc_now(), "revision": current["revision"] if current else None, "gates": {}}
    if args.promote:
        found = relay.discoveries().get(args.promote)
        if found is None or found["status"] != "pending":
            raise RelayError(f"no pending discovery {args.promote} (pending: {', '.join(d['id'] for d in relay.pending_discoveries()) or 'none'})")
        origin = {"cycle": found["cycle"], "by": found["by"]}
        if found.get("gate"):
            gate = next(g for g in relay.mission["gates"] if g["id"] == found["gate"])
            gate["instrument"] = found["instrument"]["cmd"]
            gate["origin"] = origin
            what = f"gate {gate['id']} now has instrument `{gate['instrument']}`"
        else:
            relay.mission["gates"].append({"id": found["id"], "text": found["requirement"], "owner": args.owner, "instrument": found["instrument"]["cmd"], "origin": origin})
            what = f"gate {found['id']} added ({args.owner}): {found['requirement']}"
        relay.save_mission()
        relay.append({**base, "event": "gate-promoted", "discovery": found["id"], "text": what})
        print(f"PROMOTED: {what}")
        return 0
    if args.reject:
        found = relay.discoveries().get(args.reject)
        if found is None or found["status"] != "pending":
            raise RelayError(f"no pending discovery {args.reject}")
        if not (args.text or "").strip():
            raise RelayError("--reject needs --text with the reason")
        relay.append({**base, "event": "gate-rejected", "discovery": found["id"], "text": args.text.strip()})
        print(f"REJECTED DISCOVERY: {found['id']}: {args.text.strip()}")
        return 0
    if args.instrument:
        gate = next((g for g in relay.mission["gates"] if g["id"] == args.instrument), None)
        if gate is None:
            raise RelayError(f"no gate {args.instrument} (gates: {', '.join(relay.gate_ids())})")
        if not (args.cmd or "").strip():
            raise RelayError("--instrument needs --cmd")
        gate["instrument"] = args.cmd.strip()
        relay.save_mission()
        relay.append({**base, "event": "gate-instrument", "discovery": None, "text": f"{gate['id']}: {gate['instrument']}"})
        print(f"INSTRUMENT: gate {gate['id']} now has instrument `{gate['instrument']}`")
        return 0
    raise RelayError("relay gate needs --promote ID, --reject ID --text REASON, or --instrument GATE --cmd CMD")


def cmd_packet(args: argparse.Namespace) -> int:
    relay = open_relay(args)
    print(relay.packet(args.to))
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    print(open_relay(args).status())
    return 0


def cmd_report(args: argparse.Namespace) -> int:
    print(open_relay(args).report())
    return 0


def cmd_deliver(args: argparse.Namespace) -> int:
    code, text = open_relay(args).deliver()
    print(text)
    return code


def cmd_render(args: argparse.Namespace) -> int:
    relay = open_relay(args)
    relay.render()
    print(relay.md_path)
    return 0


def open_relay(args: argparse.Namespace) -> Relay:
    workspace = Path(args.workspace).resolve()
    return Relay(workspace, find_mission(workspace, args.mission)).load()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="relay", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)

    def common(p: argparse.ArgumentParser) -> None:
        p.add_argument("--workspace", "-w", default=".", help="target workspace (default: cwd)")
        p.add_argument("--mission", "-m", default=None, help="mission name (default: the only mission in .orchestration)")

    def own_args(p: argparse.ArgumentParser) -> None:
        p.add_argument("--designer-owns", nargs="+", metavar="GLOB", help="implementation files the designer owns")
        p.add_argument("--verifier-owns", nargs="+", metavar="GLOB", help="test page and verification artifacts the verifier owns")
        p.add_argument("--exclude", nargs="+", metavar="GLOB", help="paths excluded from the relay (stopped rival work)")
        p.add_argument("--unexclude", nargs="+", metavar="GLOB", help="remove an exclusion that was too broad")
        p.add_argument("--no-exclude", action="store_true", help="record that nothing needs excluding")
        p.add_argument("--viewport", nargs="+", metavar="WxH", help="established viewports; one screenshot each")
        p.add_argument("--verify-command", help="the one repeatable verification command")

    p = sub.add_parser("init", help="create mission state")
    common(p)
    p.add_argument("--preset", help="mission preset name (missions/<name>.json) or path")
    p.add_argument("--goal")
    p.add_argument("--gate", action="append", metavar="ID=TEXT[@owner]", help="repeatable; owner verifier (default) or orchestrator")
    own_args(p)
    p.set_defaults(func=cmd_init)

    p = sub.add_parser("own", help="set ownership, exclusions, viewports, verification command")
    common(p)
    own_args(p)
    p.set_defaults(func=cmd_own)

    p = sub.add_parser("revision", help="print the current implementation revision")
    common(p)
    p.add_argument("--files", nargs="*", help="additional changed files to include")
    p.set_defaults(func=cmd_revision)

    p = sub.add_parser("handoff", help="validate and append a collaborator handoff")
    common(p)
    p.add_argument("--input", "-i", required=True, help="JSON file (or - for stdin); a fenced json block is accepted")
    p.add_argument("--dry-run", action="store_true", help="validate without writing")
    p.set_defaults(func=cmd_handoff)

    p = sub.add_parser("file", help="build a verifier handoff from a harness results file and append it")
    common(p)
    p.add_argument("--results", required=True, help="harness results JSON (workspace-relative)")
    p.add_argument("--command", help="the harness command (default: the mission verify_command)")
    p.add_argument("--exit", type=int, default=None, help="the harness exit code, when it already ran")
    p.add_argument("--output", default="", help="relevant harness output, when it already ran")
    p.add_argument("--exec", action="store_true", help="run the command here first, then file its results")
    p.set_defaults(func=cmd_file)

    p = sub.add_parser("inspect", help="record the orchestrator's independent inspection")
    common(p)
    p.add_argument("--input", "-i", required=True, help="JSON: {revision, gates, artifacts, commands, notes}")
    p.set_defaults(func=cmd_inspect)

    p = sub.add_parser("event", help="record a mission change, blocker, or unblock")
    common(p)
    p.add_argument("--kind", choices=EVENT_KINDS, required=True)
    p.add_argument("--text", required=True)
    p.set_defaults(func=cmd_event)

    p = sub.add_parser("gate", help="promote or reject a discovery, or attach an instrument to a gate")
    common(p)
    p.add_argument("--promote", metavar="ID", help="pending discovery to turn into a gate (or to attach to the gate it sharpens)")
    p.add_argument("--owner", choices=("verifier", "orchestrator"), default="verifier", help="owner of a promoted gate")
    p.add_argument("--reject", metavar="ID", help="pending discovery to drop")
    p.add_argument("--instrument", metavar="GATE", help="existing gate to give an instrument")
    p.add_argument("--cmd", help="the instrument command for --instrument")
    p.add_argument("--text", help="reason for --reject")
    p.set_defaults(func=cmd_gate)

    p = sub.add_parser("packet", help="print the message for the next recipient")
    common(p)
    p.add_argument("--to", choices=RECIPIENTS, default=None, help="override the recipient (default: latest handoff's)")
    p.set_defaults(func=cmd_packet)

    for name, func in (("status", cmd_status), ("report", cmd_report), ("deliver", cmd_deliver), ("render", cmd_render)):
        p = sub.add_parser(name)
        common(p)
        p.set_defaults(func=func)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except Rejected as rejection:
        print("REJECTED:", file=sys.stderr)
        for reason in rejection.reasons:
            print(f"  - {reason}", file=sys.stderr)
        return 2
    except RelayError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
