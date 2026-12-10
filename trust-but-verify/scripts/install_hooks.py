#!/usr/bin/env python3
"""Install personal Trust but Verify registrations without replacing other hooks."""

import argparse
import json
import os
import stat
import tempfile
from pathlib import Path


HUB_HOOK = '$HOME/.agents/skills/trust-but-verify/scripts/hook.py'
LEGACY_MARKER = "trust-but-verify/scripts/hook.py"
EDIT = "apply_patch|Edit|MultiEdit|Write|NotebookEdit|Bash"
EVENTS = {
    "codex": {
        "UserPromptSubmit": None,
        "PostToolUse": f"^({EDIT}|update_plan)$",
        "Stop": None,
    },
    "claude": {
        "UserPromptSubmit": None,
        "PostToolUse": f"^({EDIT}|ExitPlanMode)$",
        "PostToolUseFailure": f"^({EDIT}|ExitPlanMode)$",
        "Stop": None,
    },
}


def registration(host):
    command = f'f="{HUB_HOOK}"; [ ! -f "$f" ] || python3 "$f" {host}'
    hook = {"type": "command", "command": command, "timeout": 10}
    return {
        event: {"hooks": [hook], **({"matcher": matcher} if matcher else {})}
        for event, matcher in EVENTS[host].items()
    }


def _is_ours(entry, host):
    if not isinstance(entry, dict) or entry.get("type") != "command":
        return False
    cmd = entry.get("command") or ""
    return LEGACY_MARKER in cmd and cmd.rstrip().endswith(f" {host}")


def install(host, target):
    target = target.resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    original = target.read_bytes() if target.exists() else None
    settings = json.loads(original) if original is not None else {}
    if not isinstance(settings, dict) or not isinstance(settings.setdefault("hooks", {}), dict):
        raise ValueError(f"Expected a settings object with a hooks object in {target}")
    changed = False
    desired = registration(host)

    # Remove stale or moved trust-but-verify entries for this host (including legacy PreToolUse
    # and hardcoded checkout paths) before inserting the canonical guarded hub registration.
    for event, groups in list(settings["hooks"].items()):
        if not isinstance(groups, list):
            continue
        expected = desired.get(event)
        for group in groups[:]:
            if expected is not None and group == expected:
                continue
            hooks = group.get("hooks")
            if not isinstance(hooks, list):
                continue
            kept = [h for h in hooks if not _is_ours(h, host)]
            if len(kept) != len(hooks):
                changed = True
                if kept:
                    group["hooks"] = kept
                else:
                    groups.remove(group)
        if not groups and event not in desired:
            del settings["hooks"][event]

    for event, group in desired.items():
        groups = settings["hooks"].setdefault(event, [])
        if not isinstance(groups, list):
            raise ValueError(f"Expected an array for {event} in {target}")
        if group not in groups:
            groups.append(group)
            changed = True
    if not changed:
        print(f"Already registered in {target}")
        return

    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=target.parent, delete=False) as handle:
        temporary = Path(handle.name)
        try:
            if original is not None:
                temporary.chmod(stat.S_IMODE(target.stat().st_mode))
            json.dump(settings, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
            handle.flush()
            if (target.read_bytes() if target.exists() else None) != original:
                raise OSError(f"Settings changed during installation: {target}")
            temporary.replace(target)
        finally:
            temporary.unlink(missing_ok=True)
    print(f"Registered in {target}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("host", choices=EVENTS)
    parser.add_argument("--settings", type=Path, help="install into an explicit settings file")
    args = parser.parse_args()
    defaults = {
        "codex": Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex") / "hooks.json",
        "claude": Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "settings.json",
    }
    try:
        install(args.host, args.settings or defaults[args.host])
    except (OSError, ValueError) as exc:
        parser.exit(1, f"Hook registration failed: {exc}\n")


if __name__ == "__main__":
    main()
