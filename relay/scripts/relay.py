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
import fnmatch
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


def matches(path: str, globs: list[str]) -> bool:
    """fnmatch-based glob match. `*` crosses directory separators (documented)."""
    for glob in globs:
        if fnmatch.fnmatchcase(path, glob):
            return True
        if glob.startswith("**/") and fnmatch.fnmatchcase(path, glob[3:]):
            return True
    return False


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
        verifier_entries = [e for e in self.handoffs() if e["from"] == "verifier"]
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

    def open_gate(self) -> dict[str, str] | None:
        table = self.gate_table()
        current = self.last_from("designer")
        current_rev = current["revision"] if current else None
        for gate in self.gates("verifier"):
            row = table[gate["id"]]
            if row["state"] != "pass" or row["revision"] != current_rev:
                return gate
        return None

    # -------------------------------------------------------------- revision

    def compute_revision(self, extra_files: list[str]) -> tuple[str, Path]:
        tracked = sorted(set(self.designer_files()) | {norm(f) for f in extra_files})
        tracked = [t for t in tracked if t != "."]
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
        viewports = self.mission["viewports"]
        if sender == "verifier" and viewports and len(screenshots) < len(viewports):
            reasons.append(
                f"verifier must supply a screenshot per established viewport: {len(viewports)} viewports, {len(screenshots)} screenshots"
            )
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
            if all_pass and recipient != "final":
                reasons.append("every measurement gate passed: the handoff must go to final with a release recommendation")
            if not all_pass and recipient == "final":
                failing = [g for g in measurement if gates[g] != "pass"]
                reasons.append(f"release recommendation requires every measurement gate to pass; not passing: {', '.join(failing)}")
        else:
            for gate in self.gate_ids("orchestrator"):
                if gates[gate] != "untested":
                    reasons.append(f"gate {gate} is the orchestrator's independent inspection; the designer leaves it untested")
                    gates[gate] = "untested"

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

        revision = payload.get("revision")
        manifest_path: Path | None = None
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
            previous = self.last_from("designer")
            if previous and observed and previous["revision"] == observed:
                reasons.append(
                    f"no implementation change: revision {observed} is unchanged since cycle {previous['cycle']}"
                )
        else:
            assigned = self.assigned_revision()
            if assigned is None:
                reasons.append("no designer revision has been assigned to the verifier yet")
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
            "kind": "handoff",
            "cycle": self.cycle() + 1,
            "at": utc_now(),
            "revision": revision,
            "from": sender,
            "to": recipient,
            "changed_files": changed,
            "artifacts": artifacts,
            "commands": commands,
            "screenshots": screenshots,
            "gates": gates,
            "cause": cause,
            "next_action": next_action.strip(),
            "expected_artifact": expected.strip(),
            "blockers": blockers,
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
            lines.append(f"## {entry['kind']} {entry['cycle']}: {entry.get('from', 'orchestrator')} -> {entry.get('to', entry.get('event', 'ledger'))}")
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
            "cause": "<required only when a strike notice is present>",
            "next_action": "<one executable action for the recipient>",
            "expected_artifact": "<the one artifact the recipient must return>",
            "blockers": [],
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
            out.append(f"Measure revision {current['revision']} exactly. Manifest: {self.dir / current['manifest']}" if current.get("manifest") else f"Measure revision {current['revision']} exactly.")
            out.append(f"Changed files: {', '.join(current['changed_files'])}")
            out.append("Designer self-check:")
            for cmd in current["commands"]:
                out.append(f"  - `{cmd['cmd']}` exit {cmd['exit']}")
            if current["artifacts"]:
                out.append("Designer artifacts: " + ", ".join(i["path"] for i in current["artifacts"]))
            out.append(f"Designer's verification request: {current['next_action']}")
            out.append(f"Expected artifact from you: {current['expected_artifact']}")
            out.append("")
            out.append("Measurement gates (report every one as pass, fail, or untested):")
            for gate in self.gates("verifier"):
                out.append(f"  - {gate['id']}: {gate['text']}")
            if mission["viewports"]:
                out.append(f"Established viewports (one screenshot each): {', '.join(mission['viewports'])}")
            if mission.get("verify_command"):
                out.append(f"Repeatable verification command: `{mission['verify_command']}`")
            out.append("")
            out.append("Rules: measure this exact revision on the live target with real data. Record actual commands,")
            out.append("exit codes, and console results. Leave the orchestrator's inspection gate untested. If any gate")
            out.append("fails, send one prioritized correction to the designer (to: designer). If every gate passes, send a")
            out.append("release recommendation (to: final). Do not edit implementation files.")
        else:
            verdict = self.last_from("verifier")
            if current is None:
                out.append("No revision is in the ledger yet. If a usable draft exists, submit it as your first handoff.")
                out.append("Otherwise produce one inspectable increment that targets the first open gate.")
            else:
                out.append(f"Current revision: {current['revision']}")
            gate = self.open_gate()
            if gate:
                out.append(f"Open gate: {gate['id']}: {gate['text']}")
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
            out.append("Rules: make one increment that targets the open gate only. Run your self-check and report the")
            out.append("exact commands with exit codes. Request verification against specific gates. Do not touch")
            out.append("verification artifacts or the test page.")
        blockers = self.open_blockers()
        if blockers:
            out.append("")
            out.append("Open external blockers: " + "; ".join(blockers))
        out.append("")
        out.append("Reply with exactly one fenced ```json block in this shape and nothing else after it:")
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
        discover = self.mission.get("discover", [])
        if discover:
            lines.append(f"undiscovered: {', '.join(discover)}  (run `relay own` after startup discovery)")
        lines.append("gates:")
        for gate in self.gates():
            row = self.gate_table()[gate["id"]]
            lines.append(f"  {gate['id']:<24} {row['state']:<9} {row['revision']:<22} {row['by']}  ({gate['owner']})")
        gate = self.open_gate()
        lines.append(f"open gate: {gate['id'] if gate else 'none'}")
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
                f"Revision: {latest.get('revision', 'none')}",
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
    if args.dry_run:
        print(f"VALID (dry run): cycle {entry['cycle']} {entry['from']} -> {entry['to']} revision {entry['revision']}")
        return 0
    relay.append(entry)
    print(f"ACCEPTED: cycle {entry['cycle']} {entry['from']} -> {entry['to']} revision {entry['revision']}")
    print(f"ledger: {relay.md_path}")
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

    p = sub.add_parser("inspect", help="record the orchestrator's independent inspection")
    common(p)
    p.add_argument("--input", "-i", required=True, help="JSON: {revision, gates, artifacts, commands, notes}")
    p.set_defaults(func=cmd_inspect)

    p = sub.add_parser("event", help="record a mission change, blocker, or unblock")
    common(p)
    p.add_argument("--kind", choices=EVENT_KINDS, required=True)
    p.add_argument("--text", required=True)
    p.set_defaults(func=cmd_event)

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
