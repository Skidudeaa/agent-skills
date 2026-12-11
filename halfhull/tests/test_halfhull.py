#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["pillow", "numpy"]
# ///
"""Proves the drift measure and the edit guard on drawn pages. No browser needed.

    uv run tests/test_halfhull.py
"""
import contextlib
import importlib.util
import io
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


def run_guard(root, tool_input, session="s1", tool="Edit", env_extra=None):
    event = {"hook_event_name": "PreToolUse", "session_id": session, "cwd": str(root), "tool_name": tool, "tool_input": tool_input}
    env = {k: v for k, v in os.environ.items() if not k.startswith("HALFHULL_")}
    if env_extra:
        env.update(env_extra)
    done = subprocess.run([sys.executable, str(SCRIPT), "guard"], input=json.dumps(event), capture_output=True, text=True, env=env)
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

        # Codex exec_command, apply_patch Move to:, curl/wget output flags, dotted dir cp, and Begin Patch guard
        assert run_guard(root, {"cmd": "sed -i '' 's/a/b/' src/App.tsx"}, tool="exec_command")["permissionDecision"] == "deny"
        move_patch = {"command": "*** Begin Patch\n*** Update File: src/mockups/inbox/a.tsx\n*** Move to: src/App.tsx\n@@\n-a\n+b\n*** End Patch"}
        assert run_guard(root, move_patch, tool="apply_patch")["permissionDecision"] == "deny"
        for writes in ('echo "*** Begin Patch" > /dev/null && cp src/mockups/inbox/a.tsx src/App.tsx',
                       "curl -s -o src/styles.css http://example.com/a.css",
                       "wget -q -O src/styles.css http://example.com/a.css",
                       "git -C apps/web checkout -- src/App.tsx",
                       "cp src/mockups/inbox/a.tsx src/v2.0/"):
            assert run_guard(root, {"command": writes}, tool="Bash")["permissionDecision"] == "deny", writes
        for harmless in ("curl -s http://localhost:5173/index.html",
                         "wget -q -O - http://localhost:5173/index.html",
                         "wget --spider http://localhost:5173/index.html",
                         "git -C apps/web diff src/App.tsx",
                         "cat > src/mockups/inbox/a.html <<\\EOF\n<td>index.html</td> > styles.css\nEOF",
                         "cd src/mockups/inbox && cat > a.tsx <<'EOF'\nexport default 1\nEOF"):
            assert run_guard(root, {"command": harmless}, tool="Bash") is None, harmless

        # HALFHULL_UI folder globs narrow UI extensions; explicit-extension globs opt extensions in; empty HALFHULL_DIR falls back
        assert run_guard(root, {"command": "cd apps/web && sed -i '' 's/a/b/' src/App.tsx"}, tool="Bash",
                         env_extra={"HALFHULL_UI": "apps/web/*"})["permissionDecision"] == "deny"
        assert run_guard(root, {"file_path": str(root / "apps" / "web" / "api.py")},
                         env_extra={"HALFHULL_UI": "apps/web/*"}) is None
        assert run_guard(root, {"file_path": str(root / "src" / "theme" / "tokens.ts")},
                         env_extra={"HALFHULL_UI": "src/theme/*.ts"})["permissionDecision"] == "deny"
        assert run_guard(root, prod, env_extra={"HALFHULL_DIR": ""})["permissionDecision"] == "deny"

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
        codex_hooks = json.loads((root / ".codex" / "hooks.json").read_text(encoding="utf-8"))
        assert "exec_command" in codex_hooks["hooks"]["PreToolUse"][0]["matcher"], codex_hooks
        (root / ".halfhull" / "auth.json").write_text("{}")
        (root / ".gitignore").unlink()  # even with the repo's own ignore rule gone
        seen = subprocess.run(["git", "status", "--short", "--untracked-files=all"], cwd=root, capture_output=True, text=True).stdout
        assert "auth.json" not in seen, seen


def test_write_proof_handles_regions_past_mock_and_build_ends():
    with tempfile.TemporaryDirectory() as folder:
        td = pathlib.Path(folder)
        short = Image.new("RGB", (1440, 900), DARK["bg"])
        tall = Image.new("RGB", (1440, 1400), DARK["bg"])
        draw = ImageDraw.Draw(tall)
        draw.rectangle([100, 1050, 1340, 1250], fill=DARK["panel"])
        draw.text((130, 1080), "Section well past the 900px mark", fill=DARK["ink"], font=ImageFont.load_default(18))
        sp, tp = td / "short.png", td / "tall.png"
        short.save(sp)
        tall.save(tp)
        # Tall build past short mock (region starts > halo past mock.height)
        res_tall = hh.drift(hh._load(sp), hh._load(tp))
        ov1, shown1 = hh.write_proof(sp, tp, res_tall, td, "tall")
        assert ov1.is_file() and shown1 and all(Image.open(r["crop"]).height > 0 for r in shown1), shown1
        # Short build missing content from tall mock
        res_short = hh.drift(hh._load(tp), hh._load(sp))
        ov2, shown2 = hh.write_proof(tp, sp, res_short, td, "short")
        assert ov2.is_file() and shown2 and all(Image.open(r["crop"]).height > 0 for r in shown2), shown2


def test_bold_copy_change_is_quiet_and_recoloured_bold_is_found():
    def bold_cards(figures, ink=DARK["ink"]):
        im = Image.new("RGB", (1440, 300), DARK["bg"])
        draw, font = ImageDraw.Draw(im), ImageFont.load_default(30)
        for i, text in enumerate(figures):
            x = 128 + i * 304
            draw.rounded_rectangle([x, 64, x + 272, 180], 8, fill=DARK["panel"])
            draw.text((x + 20, 104), text, fill=ink, font=font, stroke_width=2, stroke_fill=ink)
        return np.asarray(im).astype(np.float32)

    quiet = hh.drift(bold_cards(["$48,210", "1,284", "2.1%", "37"]), bold_cards(["$91,405", "3,012", "4.8%", "62"]))
    assert quiet["regions"] == [], quiet
    recoloured = hh.drift(bold_cards(["$48,210", "1,284", "2.1%", "37"]),
                          bold_cards(["$48,210", "1,284", "2.1%", "37"], ink=(255, 107, 107)))
    assert len(recoloured["regions"]) == 4, recoloured


def test_resized_ignores_single_glyph_boundary_sliver_and_intra_glyph_gap():
    # Reproduces a final digit ('0' vs '5') spilling 6px across x0=160 (10*CELL), where '5' has a 3px opening.
    shape = (10, 20)
    mock = np.zeros((160, 320), dtype=bool)
    build = np.zeros((160, 320), dtype=bool)
    mock[70:88, 160:166] = True
    build[70:73, 160:166] = True
    build[76:89, 160:166] = True
    assert not hh._resized(mock, build, shape).any()
    assert not hh._resized(build, mock, shape).any()
    # A full word (>=16px wide) that truly shrinks (24px -> 14px) is still flagged.
    mock2 = np.zeros((160, 320), dtype=bool)
    build2 = np.zeros((160, 320), dtype=bool)
    mock2[64:88, 164:220] = True
    build2[68:82, 164:220] = True
    assert hh._resized(mock2, build2, shape).any()


def test_wrong_surface_does_not_hallucinate_shift():
    warm = dict(DARK, panel=(74, 55, 40))
    result = hh.drift(page(), page(theme=warm))
    assert result["shifts"] == [] and not any(r["why"].startswith("spacing") for r in result["regions"]), result


def test_blank_pages_and_isoluminant_recolour_are_same_shape():
    blank = np.full((900, 1440, 3), 255.0, dtype=np.float32)
    assert hh.shape_distance(blank, blank.copy()) == 0.0

    def bordered(panel):
        im = Image.new("RGB", (1440, 900), (15, 17, 21))
        draw = ImageDraw.Draw(im)
        draw.rectangle([128, 128, 1312, 700], fill=panel)
        for row in range(1, 8):
            y = 128 + row * 64
            draw.line([(148, y), (1292, y)], fill=(53, 59, 69), width=1)
        return np.asarray(im).astype(np.float32)

    # (45, 55, 72) is ~3.6 lum from (53, 59, 69) but 8 R-channel apart: same layout, just recoloured.
    assert hh.shape_distance(bordered((38, 43, 51)), bordered((45, 55, 72))) < hh.SAME_SHAPE


def test_cli_validation_status_and_verify_missing_approved_exits_2():
    for bad in ("desktop:0x900", "desktop:1440x900 desktop:1280x800"):
        err = io.StringIO()
        try:
            with contextlib.redirect_stderr(err):
                hh.parse_viewports(bad)
            raise AssertionError("expected SystemExit for " + bad)
        except SystemExit as exc:
            assert exc.code == 2 and err.getvalue().strip(), (bad, exc.code, err.getvalue())

    with tempfile.TemporaryDirectory() as folder:
        root = pathlib.Path(folder).resolve()
        subprocess.run(["git", "init", "-q", str(root)], check=True)
        sd = root / "docs" / "halfhull" / "broken"
        sd.mkdir(parents=True)
        (sd / "spec.json").write_text("{bad json", encoding="utf-8")
        st = subprocess.run([sys.executable, str(SCRIPT), "status"], cwd=root, capture_output=True, text=True)
        assert st.returncode == 0 and "BROKEN SPEC" in st.stdout, (st.returncode, st.stdout, st.stderr)

        (sd / "spec.json").write_text(json.dumps({
            "screen": "broken", "variant": "a", "url": "http://127.0.0.1:1/a",
            "capture": {"viewports": [["desktop", 800, 600]], "settle_ms": 1000, "wait_for": None, "state": False},
        }), encoding="utf-8")
        orig_need, orig_cwd = hh.need_environment, os.getcwd()
        err = io.StringIO()
        try:
            hh.need_environment = lambda: None
            os.chdir(root)
            args = type("A", (), {"screen": "broken", "url": "http://127.0.0.1:1/", "state": None})()
            try:
                with contextlib.redirect_stderr(err):
                    hh.cmd_verify(args)
                raise AssertionError("expected exit 2 on missing approved PNG")
            except SystemExit as exc:
                assert exc.code == 2 and "approved capture missing" in err.getvalue(), (exc.code, err.getvalue())
        finally:
            hh.need_environment = orig_need
            os.chdir(orig_cwd)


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
