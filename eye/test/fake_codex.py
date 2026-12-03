#!/usr/bin/env python3
"""Test double installed as 'codex' in a temporary PATH. It makes no network calls."""
import hashlib
import json
import os
from pathlib import Path
import sys


root = Path(__file__).parent
args = sys.argv[1:]
state = json.loads((root / "scenario.json").read_text())
record = {"args": args, "canaries": [key for key, value in os.environ.items() if value == "eye-test-canary"]}
if "exec" in args:
    record["prompt"] = sys.stdin.read()
    record["images"] = [hashlib.sha256(Path(arg).read_bytes()).hexdigest()
                        for arg in args if arg.endswith(".png")]
    record["schema"] = json.loads(Path(args[args.index("--output-schema") + 1]).read_text())

with (root / "calls.jsonl").open("a") as stream:
    stream.write(json.dumps(record) + "\n")

if args[-2:] == ["login", "status"]:
    print(state.get("login", "Logged in using ChatGPT"), file=sys.stderr)
    sys.exit(state.get("login_exit", 0))
if "exec" not in args:
    sys.exit(99)

if "winner" in record["schema"].get("properties", {}):
    # A content-based preference survives reversal. Always choosing the first image does not.
    position = 1 if state.get("pick_first") or record["images"][0] < record["images"][1] else 2
    answer = {"winner": position, "why": "The layout reads more clearly."}
else:
    answer = {"verdict": "Improve the disabled field.",
              "findings": [{"region": "#3", "category": "contrast", "severity": "med",
                            "what": "The field is hard to read.", "fix": "Increase its text contrast."}]}
path = Path(args[args.index("--output-last-message") + 1])
path.write_text(state.get("response", json.dumps(answer)))
sys.exit(state.get("exec_exit", 0))
