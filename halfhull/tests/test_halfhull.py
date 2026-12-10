#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["pillow", "numpy"]
# ///
"""Proves the drift measure and the edit guard on drawn pages. No browser needed.

    uv run tests/test_halfhull.py
"""
import importlib.util
import json
import os
import pathlib
import subprocess
import sys
import tempfile

import numpy as np
from PIL import Image, ImageDraw, ImageFont

SCRIPT = pathlib.Path(__file__).resolve().parents[1] / "halfhull.py"
spec = importlib.util.spec_from_file_location("halfhull", SCRIPT)
hh = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hh)

DARK = {"bg": (15, 17, 21), "panel": (38, 43, 51), "ink": (236, 238, 241)}
LIGHT = {"bg": (244, 245, 247), "panel": (255, 255, 255), "ink": (20, 22, 26)}
NAMES = ["Acme", "Globex", "Initech", "Umbrella", "Hooli", "Stark", "Wayne", "Wonka"]


def page(theme=DARK, header=64, cards=(0, 1, 2, 3), suffix="", split=False, height=900, gap=0, extra=False,
         figure_ink=None, figure_size=28):
    """A dashboard: header, four number cards, a table. split puts the table left and the cards in a rail.
    gap adds space above the table, extra appends a panel below the page, figure_* restyle the big numbers."""
    image = Image.new("RGB", (1440, height + (220 if extra else 0)), theme["bg"])
    draw, font, big = ImageDraw.Draw(image), ImageFont.load_default(15), ImageFont.load_default(figure_size)
    draw.rectangle([0, 0, 1440, header], fill=theme["panel"])
    draw.text((32, header // 2 - 9), "Operations", fill=theme["ink"], font=font)
    top = header + 32
    for i in cards:
        box = [1000, top + i * 128, 1312, top + i * 128 + 112] if split else [128 + i * 304, top, 400 + i * 304, top + 112]
        draw.rounded_rectangle(box, 8, fill=theme["panel"])
        draw.text((box[0] + 20, box[1] + 20), ["Revenue", "Users", "Churn", "Tickets"][i] + suffix, fill=theme["ink"], font=font)
        draw.text((box[0] + 20, box[1] + 50), ["$48,210", "1,284", "2.1%", "37"][i], fill=figure_ink or theme["ink"], font=big)
    table = [128, top, 976, top + 416] if split else [128, top + 144 + gap, 1312, top + 560 + gap]
    if extra:
        draw.rounded_rectangle([128, height + 20, 1312, height + 200], 8, fill=theme["panel"])
        draw.text((148, height + 40), "A panel the mock never had", fill=theme["ink"], font=font)
    draw.rounded_rectangle(table, 8, fill=theme["panel"])
    for row, name in enumerate(NAMES):
        y = table[1] + 20 + row * 48
        draw.text((table[0] + 20, y), name + suffix, fill=theme["ink"], font=font)
        draw.text((table[0] + 420, y), "Paid" if row % 2 else "Due" + suffix, fill=theme["ink"], font=font)
    return np.asarray(image).astype(np.float32)


def test_same_page_is_quiet():
    result = hh.drift(page(), page())
    assert result["regions"] == [] and result["shifts"] == [], result


def test_new_copy_in_the_same_layout_is_quiet():
    result = hh.drift(page(), page(suffix=" Ltd"))
    assert result["share"] < 0.005 and result["shifts"] == [], result


def test_taller_header_is_one_shift_not_a_page_of_drift():
    result = hh.drift(page(), page(header=112))
    assert [s["by"] for s in result["shifts"]] == [48], result["shifts"]
    assert result["share"] < 0.02, result["share"]


def test_missing_card_is_found_where_it_was():
    result = hh.drift(page(), page(cards=(0, 1, 3)))
    assert result["shifts"] == [], result["shifts"]
    assert len(result["regions"]) == 1, result["regions"]
    region = result["regions"][0]
    assert 700 <= region["x"] <= 760 and region["y"] <= 112 and region["w"] >= 256, region


def test_wrong_surface_colour_is_found():
    warm = dict(DARK, panel=(59, 48, 36))
    assert hh.drift(page(), page(theme=warm))["share"] > 0.2


def test_more_space_above_the_table_is_drift():
    result = hh.drift(page(), page(gap=24))
    assert [s["by"] for s in result["shifts"]] == [24], result["shifts"]
    assert any(r["why"].startswith("spacing") for r in result["regions"]), "a shift alone must count as drift"


def test_content_past_the_end_of_the_mock_is_compared():
    result = hh.drift(page(), page(extra=True))
    assert result["tail"] == 220 and any(r["y"] >= 880 for r in result["regions"]), result


def test_recoloured_text_is_found():
    assert hh.drift(page(), page(figure_ink=(255, 107, 107)))["regions"], "ink colour is a token too"


def test_smaller_type_is_found():
    assert hh.drift(page(), page(figure_size=20))["regions"], "28px figures built at 20px"


def test_recolour_is_the_same_shape_and_a_new_layout_is_not():
    assert hh.shape_distance(page(), page(theme=LIGHT, suffix=" Ltd")) < hh.SAME_SHAPE
    assert hh.shape_distance(page(), page(split=True)) > hh.SAME_SHAPE


def test_fix_passes_count_changed_builds_after_drift_only():
    entry = {"runs": 0}
    for digest, drift, want_run, want_fixes in (
            ("one", True, 1, 0),     # first look: drift
            ("one", True, 1, 0),     # same build read again: free
            ("two", True, 2, 1),     # changed after drift: fix pass 1
            ("three", False, 3, 2),  # changed after drift: fix pass 2, now clean
            ("three", False, 3, 2),  # read again: free
            ("four", False, 4, 2)):  # changed after a clean run: not a fix pass
        run, _ = hh.next_run(entry, digest)
        entry["last"] = {"digest": digest, "drift": drift}
        assert (run, entry.get("fixes", 0)) == (want_run, want_fixes), (digest, run, entry)


def run_guard(root, tool_input, session="s1", tool="Edit"):
    event = {"hook_event_name": "PreToolUse", "session_id": session, "cwd": str(root), "tool_name": tool, "tool_input": tool_input}
    done = subprocess.run([sys.executable, str(SCRIPT), "guard"], input=json.dumps(event), capture_output=True, text=True,
                          env={k: v for k, v in os.environ.items() if not k.startswith("HALFHULL_")})
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)["hookSpecificOutput"] if done.stdout.strip() else None


def test_guard():
    with tempfile.TemporaryDirectory() as folder:
        root = pathlib.Path(folder).resolve()
        (root / ".git").mkdir()
        prod, mock = {"file_path": str(root / "src" / "App.tsx")}, {"file_path": str(root / "src" / "mockups" / "inbox" / "a.tsx")}

        nudge = run_guard(root, prod)
        assert "additionalContext" in nudge and "permissionDecision" not in nudge, nudge
        assert run_guard(root, prod) is None, "one reminder per session"
        assert run_guard(root, {"file_path": str(root / "api.py")}, session="s2") is None, "not a UI file"

        hh.save_state(root, {"screens": {"inbox": {"status": "pending", "board": ".halfhull/inbox/board.html"}}})
        assert run_guard(root, prod)["permissionDecision"] == "deny"
        assert run_guard(root, mock) is None, "mocks stay editable while the pick is pending"
        patch = {"command": "*** Begin Patch\n*** Update File: src/styles.css\n@@\n-a\n+b\n*** End Patch"}
        assert run_guard(root, patch, tool="apply_patch")["permissionDecision"] == "deny", "Codex patches are read"

        mock_body = {"command": "cat > src/mockups/inbox/a.html <<EOF\n<td>index.html</td> > styles.css\nEOF"}
        assert run_guard(root, mock_body, tool="Bash") is None, "a heredoc body is content, not a command"
        for writes in ("cat > src/styles.css <<'CSS'\nbody{margin:0}\nCSS", "sed -i '' 's/a/b/' src/App.tsx",
                       "sed --in-place 's/a/b/' src/App.tsx", "cp src/mockups/inbox/a.html index.html",
                       "mv /tmp/new.css src/styles.css", "git checkout feature -- src/styles.css",
                       "python3 -c \"open('src/styles.css','w').write(x)\"", "npm test && cp a.html index.html"):
            assert run_guard(root, {"command": writes}, tool="Bash")["permissionDecision"] == "deny", writes
        for harmless in ("cat src/styles.css | grep -n body", "npm test 2>&1 | tail -5", "ls > /dev/null",
                         "git diff -- src/App.tsx && git add src/App.tsx", "sed -n '1,20p' src/styles.css",
                         "echo \"see a > styles.css for details\"", "cp src/App.tsx src/mockups/inbox/a.tsx",
                         "halfhull.py shot http://127.0.0.1:8000/index.html look", "npm run build"):
            assert run_guard(root, {"command": harmless}, tool="Bash") is None, harmless
        assert run_guard(root, {"file_path": str(root / ".halfhull" / "preview" / "a.html")}) is None, "the scratch folder is the agent's"
        assert run_guard(root, {"file_path": "/tmp/somewhere-else/notes.html"}) is None, "outside the repository"
        assert run_guard(root, {"file_path": str(root / "src" / "mockup-banner.tsx")})["permissionDecision"] == "deny", \
            "a mock lives in a mockups folder; a file that merely has the word in its name is production"

        hh.save_state(root, {"screens": {"inbox": {"status": "approved", "variant": "b", "runs": 0}}})
        assert run_guard(root, prod, session="s3") is None, "silent while building the approved variant"

    done = subprocess.run([sys.executable, str(SCRIPT), "guard"], input="not json", capture_output=True, text=True)
    assert done.returncode == 0 and not done.stdout.strip(), "a guard that cannot run lets the edit through"


def test_setup_from_a_subfolder_still_protects_the_saved_login():
    with tempfile.TemporaryDirectory() as folder:
        root = pathlib.Path(folder).resolve()
        subprocess.run(["git", "init", "-q", str(root)], check=True)
        (root / "apps" / "web").mkdir(parents=True)
        subprocess.run([sys.executable, str(SCRIPT), "init"], cwd=root / "apps" / "web", check=True, capture_output=True)
        assert (root / "DESIGN.md").exists() and not (root / "apps" / "web" / "DESIGN.md").exists(), "setup lands at the git root"
        (root / ".halfhull" / "auth.json").write_text("{}")
        (root / ".gitignore").unlink()  # even with the repo's own ignore rule gone
        seen = subprocess.run(["git", "status", "--short", "--untracked-files=all"], cwd=root, capture_output=True, text=True).stdout
        assert "auth.json" not in seen, seen


if __name__ == "__main__":
    failed = 0
    for name, test in sorted(globals().items()):
        if name.startswith("test_") and callable(test):
            try:
                test()
                print("ok    " + name)
            except AssertionError as exc:
                failed += 1
                print("FAIL  %s: %s" % (name, exc))
    sys.exit(1 if failed else 0)
