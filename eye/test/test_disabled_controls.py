#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["pillow", "numpy", "scipy", "playwright==1.58.0"]
# ///
"""Regression tests for Gate C (DISABLED_LOOKALIKE) absorbed from no-mud into eye.py."""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
EYE = str(HERE.parent / "eye.py")

PAGE = """<!doctype html>
<html><head><style>
  body { margin: 0; padding: 24px; background: rgb(24, 24, 28); color: #fff; font: 16px sans-serif; }
  #bar { display: flex; gap: 16px; padding: 16px; background: rgb(64, 64, 72); }
  button, [role=button] {
    display: inline-flex; align-items: center; justify-content: center;
    width: 120px; height: 36px; border: 0; font: 15px sans-serif;
    transition: background-color 5s, color 5s;
  }
  .good { background: rgb(30, 90, 200); color: #fff; }
  .good:disabled { background: rgb(70, 70, 76); color: rgb(150, 150, 156); }
  .lookalike { background: rgb(30, 90, 200); color: #fff; }
  .lookalike:disabled { background: rgb(34, 94, 204); }
  .aria-bad { background: rgb(30, 90, 200); color: #fff; }
  .aria-bad[aria-disabled=true] { background: rgb(36, 96, 206); }
  .aria-good { background: rgb(30, 90, 200); color: #fff; }
  .aria-good[aria-disabled=true] { color: rgb(110, 110, 118); background: rgb(70, 70, 76); }
  .plain { background: rgb(30, 90, 200); color: #fff; }
</style></head>
<body><div id="bar">%s</div></body></html>"""


def run_check(html_body, out_dir):
    out_dir.mkdir(parents=True, exist_ok=True)
    html_path = out_dir / "page.html"
    html_path.write_text(PAGE % html_body, encoding="utf-8")
    env_out = out_dir / "out"
    run = subprocess.run(
        [sys.executable, EYE, "check", str(html_path), "--focus", "#bar", "--json", "--out", str(env_out)],
        capture_output=True, text=True,
        env={**dict(__import__("os").environ), "EYE_FEED": str(out_dir / "feed")},
    )
    report = json.loads(run.stdout) if run.stdout.strip().startswith("{") else None
    return run, report


def fail_codes(report):
    return [(f["sel"], i["code"]) for f in report["all_flags"] for i in f["issues"] if i["level"] == "FAIL"]


def main():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)

        # 1. Distinct :disabled and [aria-disabled=true] + unstyled plain button all pass.
        run, rep = run_check(
            '<button id="g" class="good">Save</button>'
            '<div id="ag" role="button" class="aria-good">Share</div>'
            '<button id="p" class="plain">Help</button>',
            root / "pass_case",
        )
        assert run.returncode == 0, (run.returncode, fail_codes(rep), run.stderr)
        assert all(code != "DISABLED_LOOKALIKE" for _, code in fail_codes(rep)), fail_codes(rep)
        # Verify the screenshot shows the restored blue fill on #g, not the forced-disabled grey.
        arr = np.asarray(Image.open(rep["clean_crop"]).convert("RGB"))
        blue_px = int(((arr[:, :, 0] < 60) & (arr[:, :, 1] >= 70) & (arr[:, :, 1] <= 110) & (arr[:, :, 2] > 170)).sum())
        assert blue_px > 500, f"expected restored blue button pixels in clean_crop, got {blue_px}"

        # 2. Faint :disabled and faint [aria-disabled=true] both fail DISABLED_LOOKALIKE.
        run, rep = run_check(
            '<button id="g" class="good">Save</button>'
            '<button id="bad" class="lookalike">Submit</button>'
            '<div id="abad" role="button" class="aria-bad">Export</div>',
            root / "fail_case",
        )
        assert run.returncode == 1, (run.returncode, rep)
        fails = fail_codes(rep)
        assert ("#bad", "DISABLED_LOOKALIKE") in fails, fails
        assert ("#abad", "DISABLED_LOOKALIKE") in fails, fails
        assert ("#g", "DISABLED_LOOKALIKE") not in fails, fails

    print("ok  eye Gate C (DISABLED_LOOKALIKE) tests passed")


if __name__ == "__main__":
    main()
