# /// script
# requires-python = "==3.12.*"
# dependencies = ["pytest", "playwright==1.57.0"]
# ///
"""no-mud/check.py on synthetic pages (one test per gate rule) and on the /admit-meds fixtures.

    uv run no-mud/tests/test_check.py

Pinned like check.py (Python 3.12: the offline uv cache holds greenlet for 3.12 only).
Plain pytest works too: uv run --python 3.12 --with pytest --with playwright==1.57.0 pytest no-mud/tests -q
"""
from __future__ import annotations

import base64
import importlib.util
import json
import subprocess
import sys
import time
import zlib
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from playwright.sync_api import Browser, Page, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("nomud_check", ROOT / "check.py")
check = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(check)
FIX = ROOT / "fixtures" / "admit-meds"


@pytest.fixture(scope="module")
def browser() -> Iterator[Browser]:
    with sync_playwright() as p:
        b = p.chromium.launch(args=["--no-sandbox"])
        yield b
        b.close()


def render(browser: Browser, body: str, css: str = "") -> Page:
    """A settled 800x600 page: grey rgb(40,40,40) body, white text, no margin."""
    page = browser.new_page(viewport={"width": 800, "height": 600})
    page.set_content(f"<!doctype html><html><head><style>{css}</style></head>"
                     f"<body style='margin:0;background:rgb(40,40,40);color:#fff'>{body}</body></html>")
    check.settle(page)
    return page


def pixel(page: Page, x: float, y: float) -> tuple[int, ...]:
    """RGB of one rendered pixel: stdlib decode of a 1x1 PNG (every PNG filter is a no-op on a lone pixel)."""
    png = page.screenshot(clip={"x": x, "y": y, "width": 1, "height": 1})
    pos, idat = 8, b""
    while pos < len(png):
        n = int.from_bytes(png[pos:pos + 4], "big")
        if png[pos + 4:pos + 8] == b"IDAT":
            idat += png[pos + 8:pos + 8 + n]
        pos += 12 + n
    return tuple(zlib.decompress(idat)[1:4])


def surfaces(browser: Browser, body: str) -> dict[str, Any]:
    return check.gate_surfaces(check.measure(render(browser, body))["layers"], 0)


def kinds(a: dict[str, Any]) -> dict[str, str]:
    return {r["layer"]: kind for kind in ("near", "same", "same_control") for r in a[kind + "_rows"]}


def cli(*args: str) -> tuple[int, dict[str, Any]]:
    """Run check.py as the CLI (a subprocess: Playwright's sync API cannot nest in the browser fixture)."""
    p = subprocess.run([sys.executable, str(ROOT / "check.py"), *args, "--json"], capture_output=True, text=True, timeout=180)
    return p.returncode, json.loads(p.stdout)


# Settling. A timer adds .tip 150 ms after load and it fades in over 400 ms (as Census's
# .nd-tip does); a spinner runs forever and must not hold the measurement up.
FADE = """<style>
  body { margin:0; background: rgb(40,40,40); color: #fff; }
  .tip { height:40px; background: rgb(200,40,40); animation: fade .4s ease-out both; }
  @keyframes fade { from { opacity: 0 } to { opacity: 1 } }
  .spin { width:30px; height:30px; animation: spin 1s linear infinite; }
  @keyframes spin { to { transform: rotate(360deg) } }
</style>"""


def test_settle_waits_for_a_timer_started_fade_but_not_an_infinite_animation(browser: Browser) -> None:
    page = browser.new_page(viewport={"width": 800, "height": 600})
    page.set_content(f"""<!doctype html><html><head>{FADE}</head><body><p>text</p><div class="spin"></div>
      <script>setTimeout(() => document.body.insertAdjacentHTML('beforeend', '<div class="tip">tip</div>'), 150)</script>
      </body></html>""")
    t0 = time.monotonic()
    unsettled = check.settle(page)
    took = time.monotonic() - t0
    rows = {r["layer"]: r["rgb"] for r in check.measure(page)["layers"]}
    assert [round(v) for v in rows["div.tip"]] == [200, 40, 40]  # final opacity 1, not mid-fade
    assert unsettled == [] and took < 3, (unsettled, took)


def test_settle_reports_what_is_still_running_when_time_runs_out(browser: Browser, capsys: pytest.CaptureFixture[str]) -> None:
    page = browser.new_page(viewport={"width": 800, "height": 600})
    page.set_content(f"""<!doctype html><html><head>{FADE}</head><body><p>text</p>
      <div class="tip" id="slow" style="animation-duration: 20s">tip</div></body></html>""")
    unsettled = check.settle(page, limit_ms=600)
    assert unsettled == ["animation fade on div#slow.tip"]
    check._print("800x600", {**check.check_page(page, 0, 0, None), "unsettled": unsettled})
    assert "WARNING not settled, measured anyway: animation fade on div#slow.tip" in capsys.readouterr().out


# Gate A: surfaces. Greys on rgb(40,40,40): 41 -> 0.48 dE, 43 -> 1.42, 61 -> 9.65, 62 -> 10.09.

def test_surface_thresholds(browser: Browser) -> None:
    a = surfaces(browser, """
      <div class="same" style="height:40px;background:rgb(41,41,41)"></div>
      <div class="near-low" style="height:40px;background:rgb(43,43,43)"></div>
      <div class="near-high" style="height:40px;background:rgb(61,61,61)"></div>
      <div class="clear" style="height:40px;background:rgb(62,62,62)"></div>
      <div class="dot" style="width:20px;height:40px;background:rgb(43,43,43)"></div>""")
    assert kinds(a) == {"div.same": "same", "div.near-low": "near", "div.near-high": "near"}
    assert (a["layers"], a["clear"], a["near"]) == (5, 2, 2)  # body on the white canvas is clear; the dot is no layer
    assert not a["ok"]


def test_alpha_fill_is_composited_over_the_layer_beneath(browser: Browser) -> None:
    a = surfaces(browser, """
      <div class="faint" style="height:40px;background:rgba(255,255,255,0.01)"></div>
      <div class="half" style="height:40px;background:rgba(255,255,255,0.5)"></div>""")
    assert kinds(a) == {"div.faint": "near"}
    assert all(41 <= v <= 45 for v in a["near_rows"][0]["rgb"])


def test_layer_beneath_is_the_nearest_painted_ancestor(browser: Browser) -> None:
    a = surfaces(browser, """
      <div class="card" style="padding:8px;background:rgb(80,80,80)">
        <div class="wrapper"><div class="nested" style="height:40px;background:rgb(84,84,84)"></div></div>
      </div>""")
    assert kinds(a) == {"div.nested": "near"}  # 1.7 dE from the card; against the body it would be clear
    assert (a["near_rows"][0]["under"], a["near_rows"][0]["under_rgb"]) == ("div.card", (80, 80, 80))


def test_identical_fill_fails_on_surfaces_and_is_reported_on_controls(browser: Browser) -> None:
    controls = surfaces(browser, """
      <div class="panel" style="padding:8px;background:rgb(80,80,80)">
        <button style="width:100px;height:30px;border:0;background:rgb(80,80,80)">Go</button>
        <a href="#" style="display:block;height:30px;background:rgb(80,80,80)">link</a>
        <div role="tab" style="height:30px;background:rgb(80,80,80)">tab</div>
      </div>""")
    assert (controls["same"], controls["same_control"], controls["ok"]) == (0, 3, True)
    card = surfaces(browser, """
      <div class="panel" style="padding:8px;background:rgb(80,80,80)">
        <div class="card" style="height:40px;background:rgb(80,80,80)"></div></div>""")
    assert [r["layer"] for r in card["same_rows"]] == ["div.card"]
    assert not card["ok"]


def test_near_miss_under_opacity_is_a_reported_state(browser: Browser) -> None:
    dimmed = surfaces(browser, """<div class="row" style="opacity:.5">
      <div class="field" style="height:40px;background:rgb(60,60,60)"></div></div>""")
    plain = surfaces(browser, """<div class="row">
      <div class="field" style="height:40px;background:rgb(50,50,50)"></div></div>""")
    # Both paint rgb(50,50,50) on rgb(40,40,40), 4.5 dE; only the opacity-dimmed one is a state.
    assert [(r["layer"], r["rgb"]) for r in dimmed["dimmed_rows"]] == [("div.field", (50, 50, 50))]
    assert (dimmed["near"], dimmed["ok"]) == (0, True)
    assert [(r["layer"], r["rgb"]) for r in plain["near_rows"]] == [("div.field", (50, 50, 50))]
    assert (plain["dimmed"], plain["ok"]) == (0, False)


def test_opacity_groups_match_the_rendered_pixels(browser: Browser) -> None:
    page = render(browser, """
      <div class="dim" style="opacity:.5;padding:10px">
        <div class="card" style="height:60px;background:rgb(200,40,40);opacity:.6">
          <div class="inner" style="height:30px;background:rgba(0,0,255,.5)"></div></div></div>""")
    rows = {r["layer"]: r["rgb"] for r in check.measure(page)["layers"]}
    for layer, (x, y) in {"div.card": (50, 60), "div.inner": (50, 20)}.items():
        assert max(abs(m - p) for m, p in zip(rows[layer], pixel(page, x, y))) <= 2, layer
    assert [round(v) for v in rows["div.card"]] == [88, 40, 40]  # 0.3 * red + 0.7 * grey


# Gate B: text.

def test_text_contrast_includes_ancestor_opacity_and_field_values(browser: Browser) -> None:
    g = check.text_groups(check.measure(render(browser, """
      <p class="full" style="color:#fff;background:#000">a</p>
      <div style="opacity:.5"><p class="half" style="color:#fff;background:#000">b</p></div>
      <input class="field" value="c" style="color:#000;background:#fff;border:0">"""))["texts"])
    # At opacity .5 over grey 40 both text (147.5) and its fill (20) are mixed with the grey.
    assert g == {"p.full": 21.0, "p.half": pytest.approx(check.contrast([147.5] * 3, [20] * 3), abs=0.05),
                 "input.field": 21.0}
    assert g["p.half"] < 7


def test_text_floor_and_ratchet(browser: Browser) -> None:
    t = check.measure(render(browser, """
      <p class="under" style="color:#777;background:#fff">4.48:1</p>
      <p class="over" style="color:#767676;background:#fff">4.54:1</p>"""))["texts"]
    assert check.gate_text(t, 0, None)["low_rows"] == [{"sig": "p.under", "min": pytest.approx(4.48, abs=0.01), "n": 1}]
    assert not check.gate_text(t, 0, None)["ok"]
    assert check.gate_text(t, 1, None)["ok"]


def test_baseline_fails_only_groups_dimmer_than_the_tolerance() -> None:
    rows = [{"sig": s, "inactive": False, "fg": [255] * 3, "bg": [0] * 3} for s in ("p.a", "p.b")]  # both 21:1 now
    g = check.gate_text(rows, 0, {"p.a": 21 / 0.93, "p.b": 21 / 0.97, "p.gone": 9.0})  # a lost 7%, b 3%
    assert [r["sig"] for r in g["dropped_rows"]] == ["p.a"]
    assert g["missing_groups"] == ["p.gone"]  # reported, not failed
    assert not g["ok"]
    assert check.gate_text(rows, 0, {"p.b": 21 / 0.97})["ok"]


INACTIVE = "button, [role=button], .hint { display:block; width:120px; height:32px; border:0; background:#000; color:rgb(63,63,63); }"


def test_text_in_inactive_controls_is_reported_not_failed(browser: Browser) -> None:
    off = check.check_page(render(browser, """<p>ok</p><button disabled>Copy</button>
      <div role="button" aria-disabled="true">Copy</div>
      <fieldset disabled style="border:0"><span class="hint">x</span></fieldset>""", INACTIVE), 0, 0, None)
    assert {r["sig"]: r["n"] for r in off["B"]["inactive_rows"]} == {"button": 1, "div": 1, "span.hint": 1}
    assert all(r["min"] == pytest.approx(2.0, abs=0.1) for r in off["B"]["inactive_rows"])
    assert (off["B"]["below_floor"], off["B"]["ok"], off["ok"]) == (0, True, True)
    assert "button" not in off["text_groups"]  # inactive text never enters a record or baseline
    on = check.check_page(render(browser, "<p>ok</p><button>Copy</button>", INACTIVE), 0, 0, None)
    assert on["B"]["low_rows"] == [{"sig": "button", "min": pytest.approx(2.0, abs=0.1), "n": 1}]
    assert on["B"]["inactive"] == 0 and not on["B"]["ok"]
    assert on["C"]["low_label"] == 1 and not on["C"]["ok"]


def test_missing_or_unreadable_baseline_is_a_named_failure(tmp_path: Path) -> None:
    page = tmp_path / "p.html"
    page.write_text("<p>x</p>")
    (tmp_path / "bad.json").write_text("{")
    (tmp_path / "other.json").write_text('{"viewports": {"800x600": {"text_groups": {"p": 21}}}}')
    for name, reason in (("nope.json", "baseline not found"), ("bad.json", "baseline unreadable"),
                         ("other.json", "baseline has no 1440x900 viewport")):
        code, out = cli(str(page), "--baseline", str(tmp_path / name))
        assert code == 1 and reason in out["error"], (name, out)


def test_blank_page_fails(browser: Browser) -> None:
    page = browser.new_page()
    page.set_content("<!doctype html><html><body></body></html>")
    r = check.check_page(page, 0, 0, None)
    assert r["empty"] == ["painted layers", "text runs"] and not r["ok"]


# Gate C: controls. Every button transitions colour over 5 s, so a probe that leaves
# transitions on reads the enabled colour back as the disabled one.
BUTTONS = """
button, [role=button] { display:block; width:120px; height:32px; border:0; transition: background-color 5s, color 5s; }
.good { background: rgb(30,90,200); color: #fff; }
.good:disabled { background: rgb(60,60,60); color: rgb(150,150,150); }
.lookalike { background: rgb(30,90,200); color: #fff; }
.lookalike:disabled { background: rgb(34,94,204); }
.faint { background: rgb(40,40,40); color: rgb(90,90,90); }
.faint:disabled { color: rgb(220,220,220); }
.aria { background: rgb(30,90,200); color: #fff; }
.aria[aria-disabled=true] { color: rgb(120,120,120); }
"""


def test_controls_label_contrast_and_disabled_lookalikes(browser: Browser) -> None:
    page = render(browser, """<button class="good">a</button><button class="lookalike">b</button>
      <button class="faint">c</button><div role="button" class="aria">d</div><button class="good" disabled>e</button>""", BUTTONS)
    c = check.gate_controls(check.measure(page)["buttons"])
    assert c["buttons"] == 4  # the disabled button is not an active control
    problems = {r["control"]: r["problems"] for r in c["rows"]}
    assert set(problems) == {"button.lookalike", "button.faint"}
    assert problems["button.lookalike"][0].startswith("disabled looks enabled")
    assert problems["button.faint"][0].startswith("label")
    assert c["no_disabled_style"] == 0  # the probe reached every disabled style, aria-disabled included
    assert not c["ok"]


def test_no_disabled_style_is_reported_but_a_faint_one_fails(browser: Browser) -> None:
    css = BUTTONS + """.plain, .weak { background: rgb(30,90,200); color: #fff; }
      .weak:disabled { background: rgb(45,105,215); }"""
    alone = check.gate_controls(check.measure(render(browser, '<button class="plain">a</button>', css))["buttons"])
    assert (alone["ok"], alone["failing"], alone["no_disabled_style"]) == (True, 0, 1)
    assert alone["no_disabled_style_rows"] == [{"control": "button.plain", "n": 1}]
    both = check.gate_controls(check.measure(render(browser, """<button class="plain">a</button>
      <button class="weak">b</button>""", css))["buttons"])
    (row,) = both["rows"]
    assert row["control"] == "button.weak" and row["problems"][0].startswith("disabled looks enabled")
    assert 1 <= row["fill_dE"] < 10 and row["label_dE"] < 1  # a disabled style exists, but too faint
    assert both["no_disabled_style"] == 1 and not both["ok"]


def test_disabled_probe_restores_exactly_and_fires_nothing(browser: Browser) -> None:
    page = render(browser, """<button class="good" id="b1">a</button>
      <button class="good" id="b2" style="color: rgb(255, 255, 0);" aria-disabled="false">b</button>
      <div role="button" class="aria" id="d1">c</div>""", BUTTONS)
    snap = """() => [document.body.innerHTML, [...document.querySelectorAll('button, [role=button]')]
                     .map(e => [getComputedStyle(e).color, getComputedStyle(e).backgroundColor])]"""
    before = page.evaluate(snap)
    page.evaluate("""() => { window.seen = [];
      for (const e of document.querySelectorAll('button, [role=button]'))
        for (const t of ['click', 'focus', 'blur', 'transitionrun']) e.addEventListener(t, () => seen.push(t)); }""")
    assert len(check.measure(page)["buttons"]) == 3
    page.evaluate("() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))")
    assert page.evaluate(snap) == before
    assert page.evaluate("() => [seen, document.getAnimations().length]") == [[], 0]


SHOT_PAGE = """<!doctype html><html><head><style>
  body { margin:0; background: rgb(40,40,40); color: #fff; }
  #b { display:block; width:300px; height:100px; border:0; background: rgb(30,90,200); color: #fff; transition: background-color 5s; }
  #b:disabled { background: rgb(200,30,30); }
</style></head><body><button id="b">Go</button><p>text</p></body></html>"""


def png_pixel(browser: Browser, png: Path, x: int, y: int) -> tuple[int, ...]:
    """RGB at (x, y) of a PNG file, read back through a canvas."""
    page = browser.new_page()
    page.set_content(f'<img src="data:image/png;base64,{base64.b64encode(png.read_bytes()).decode()}">')
    rgb = page.evaluate("""([x, y]) => { const i = document.images[0], c = document.createElement('canvas');
        c.width = i.naturalWidth; c.height = i.naturalHeight; const g = c.getContext('2d'); g.drawImage(i, 0, 0);
        return [...g.getImageData(x, y, 1, 1).data.slice(0, 3)]; }""", [x, y])
    page.close()
    return tuple(rgb)


def test_screenshot_shows_the_page_as_measured(browser: Browser, tmp_path: Path) -> None:
    page = tmp_path / "page.html"
    page.write_text(SHOT_PAGE)
    (tmp_path / "green.css").write_text("body { background: rgb(0,128,0); }")
    shot = tmp_path / "shot.png"
    _, out = cli(str(page), "--css-override", str(tmp_path / "green.css"), "--screenshot", str(shot))
    v = out["viewports"]["1440x900"]
    # The probe did force the red disabled style (1 button, a disabled style >= 10 dE away) ...
    assert (v["C"]["buttons"], v["C"]["no_disabled_style"], v["C"]["ok"]) == (1, 0, True)
    assert v["screenshot"] == str(shot)
    png = shot.read_bytes()
    assert png[:8] == b"\x89PNG\r\n\x1a\n" and int.from_bytes(png[16:20], "big") == 1440
    # ... and the image shows the restored blue button on the overridden green page.
    for (x, y), want in {(20, 20): (30, 90, 200), (600, 50): (0, 128, 0)}.items():
        assert max(abs(a - b) for a, b in zip(png_pixel(browser, shot, x, y), want)) <= 2, (x, y)
    _, out = cli(str(page), "--viewport", "800x600", "--viewport", "1000x700", "--screenshot", str(tmp_path / "multi.png"))
    for w, h in ((800, 600), (1000, 700)):
        f = tmp_path / f"multi-{w}x{h}.png"
        assert out["viewports"][f"{w}x{h}"]["screenshot"] == str(f)
        assert int.from_bytes(f.read_bytes()[16:20], "big") == w
    assert not (tmp_path / "multi.png").exists()


# Acceptance on /admit-meds (fixtures/admit-meds, synthetic meds). The kernel already has
# 3 runs below 4.5:1 (span.ok 2.09, b and span.badge 3.95), so every run ratchets at 3.

@pytest.fixture(scope="module")
def kernel(tmp_path_factory: pytest.TempPathFactory) -> tuple[int, dict[str, Any], Path]:
    record = tmp_path_factory.mktemp("acceptance") / "kernel.json"
    code, out = cli(str(FIX / "kernel.html"), "--record", str(record), "--max-text", "3")
    return code, out["viewports"]["1440x900"], record


def test_kernel_fails_on_near_misses(kernel: tuple[int, dict[str, Any], Path]) -> None:
    code, v, record = kernel
    assert code == 1
    # 4 buttons, 2 inputs and 2 selects sit in the opacity .65 not-taking row: reported, not near.
    assert (v["A"]["ok"], v["A"]["near"], v["A"]["same"], v["A"]["dimmed"]) == (False, 167, 0, 8)
    assert v["B"]["ok"] and v["C"]["ok"]
    assert json.loads(record.read_text())["viewports"]["1440x900"]["text_groups"]["span"] == pytest.approx(7.98, abs=0.01)


def test_v1_rejected_fails_text_and_controls(kernel: tuple[int, dict[str, Any], Path]) -> None:
    code, out = cli(str(FIX / "v1.html"), "--baseline", str(kernel[2]), "--max-text", "3")
    v = out["viewports"]["1440x900"]
    dropped = {r["sig"]: (r["was"], r["now"]) for r in v["B"]["dropped_rows"]}
    assert code == 1
    assert v["A"]["ok"]  # v1 met the 10 dE bar: a surface-only gate passed it
    assert dropped["span"] == (pytest.approx(7.98, abs=0.01), pytest.approx(5.52, abs=0.01))  # body text
    assert not v["B"]["ok"] and not v["C"]["ok"] and v["C"]["low_label"] == 4


def test_v2_accepted_passes_all_gates(kernel: tuple[int, dict[str, Any], Path]) -> None:
    # v2.html is the v2.1 ladder: the accepted v2 dimmed frame text (h1 14.74 -> 11.98) and
    # failed gate B; v2.1 puts the masthead back on void and field text on the primary ink.
    code, out = cli(str(FIX / "v2.html"), "--baseline", str(kernel[2]), "--max-text", "3")
    v = out["viewports"]["1440x900"]
    assert v["A"]["dimmed"] == 8  # the not-taking row's fields (6.1 dE) and buttons, reported
    assert code == 0, (f"v2 FAILS: A near {[(r['layer'], r['dE'], r['n']) for r in v['A']['near_rows']]}; "
                       f"B dimmer {[(r['sig'], r['was'], r['now']) for r in v['B']['dropped_rows']]}; C {v['C']['rows']}")


if __name__ == "__main__":
    sys.exit(pytest.main([str(Path(__file__).parent), "-q", "-p", "no:cacheprovider"]))
