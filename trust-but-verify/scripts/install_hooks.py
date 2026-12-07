#!/usr/bin/env python3
"""Install personal Trust but Verify registrations without replacing other hooks."""

import argparse
import json
import os
import shlex
import stat
import tempfile
from pathlib import Path


SKILL = Path(__file__).resolve().parents[1]
EDIT = "apply_patch|Edit|MultiEdit|Write|NotebookEdit|Bash"
EVENTS = {
    "codex": {
        "UserPromptSubmit": None,
        "PreToolUse": None,
        "PostToolUse": f"^({EDIT}|update_plan)$",
        "Stop": None,
    },
    "claude": {
        "UserPromptSubmit": None,
        "PreToolUse": None,
        "PostToolUse": f"^({EDIT}|ExitPlanMode)$",
        "PostToolUseFailure": f"^({EDIT}|ExitPlanMode)$",
        "Stop": None,
    },
}


def registration(host):
    command = f"python3 {shlex.quote(str(SKILL / 'scripts' / 'hook.py'))} {host}"
    hook = {"type": "command", "command": command, "timeout": 10}
    return {
        event: {"hooks": [hook], **({"matcher": matcher} if matcher else {})}
        for event, matcher in EVENTS[host].items()
    }


def install(host, target):
    target = target.resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    original = target.read_bytes() if target.exists() else None
    settings = json.loads(original) if original is not None else {}
    if not isinstance(settings, dict) or not isinstance(settings.setdefault("hooks", {}), dict):
        raise ValueError(f"Expected a settings object with a hooks object in {target}")
    changed = False
    for event, group in registration(host).items():
        groups = settings["hooks"].setdefault(event, [])
        if not isinstance(groups, list):
            raise ValueError(f"Expected an array for {event} in {target}")
        if host == "claude" and event == "PreToolUse":
            hook = group["hooks"][0]
            for old in groups[:]:
                if old.get("matcher") == "^ExitPlanMode$" and hook in old.get("hooks", []):
                    old["hooks"].remove(hook)
                    if not old["hooks"]:
                        groups.remove(old)
                    changed = True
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
