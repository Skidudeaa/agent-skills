#!/usr/bin/env -S uv run --script
# /// script
# requires-python = "==3.12.*"
# dependencies = ["playwright==1.57.0"]
# ///
"""no-mud check: render a page and fail it when surfaces blend, text loses contrast or
active controls look disabled.

Theme-blind: it reads only what the browser paints (computed styles composited down the
DOM), never theme tokens or names. It never logs in and never switches or saves a theme;
pass --state with a session made by the app's own helper.

    uv run no-mud/check.py TARGET [--state auth.json] [--viewport 1440x900 ...] [--ready SEL]
        [--css-override new.css] [--record out.json] [--baseline in.json]
        [--max-near N] [--max-text N] [--screenshot shot.png] [--json]

Gates (exit 1 if any fails, or if a viewport paints no layers or no text):
  A surfaces  every painted element (own non-transparent background, >= 24x16 px, visible)
              against the painted layer beneath it. 1 <= dE < 10 (CIE76) is a near miss
              (owner ruling 2026-10-12: touching surfaces differ by >= 10 dE); more than
              --max-near fails. dE < 1 is an identical fill: it fails on a non-control
              (owner 2026-11-02: identical fills on different surface roles are a defect)
              and is only reported on a control (button, input, select, textarea, a,
              summary, [role=button|tab|menuitem|option|switch|checkbox|radio]). A layer
              inside an ancestor with opacity < 1 is a de-emphasized state: its near
              misses and identical fills are reported, not failed. Text gets no such
              exemption.
  B text      every visible text run, and every input/select/textarea value, against its
              painted background, ancestor opacity included. Runs below 4.5:1 are counted;
              more than --max-text fails. With --baseline, runs are grouped by element
              signature (tag + first class) and a group fails when its lowest contrast is
              more than 5% below the baseline's (TEXT_DROP). Text inside an inactive
              control (:disabled, [aria-disabled=true], a disabled fieldset) is only
              reported: WCAG 1.4.3 exempts inactive UI components.
  C controls  every enabled, visible button, input[type=button|submit|reset] and
              [role=button]: label >= 4.5:1 on its fill, and its forced disabled state
              (disabled and aria-disabled set with transitions off, measured, attributes
              restored exactly; nothing is clicked) must differ from enabled by >= 10 dE
              in label colour or fill. A button whose forced disabled state changes
              neither (both < 1 dE) has no disabled style at all, because the page never
              disables it: reported, not failed.

Scope: resting state only. Solid background-color fills composited down the DOM parent
chain with alpha and opacity; the canvas under <html> is taken as white. Not measured:
gradients, background images, borders, outlines, shadows, filters, blend modes,
pseudo-elements, placeholders, icon/SVG paint, overlap of positioned elements onto
non-ancestors, clipping, geometry, and hover/focus/active states. Page scripts may see
the attribute mutations of gate C through a MutationObserver.

Before measuring and before the screenshot it waits for fonts, then until for 300 ms no
finite animation or transition has run (so a fade a timer starts after load is waited
out) and layout holds still. Infinite animations are measured wherever they are. After
15 s it measures anyway and prints what was still busy (JSON: "unsettled").
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

from playwright.sync_api import Page, sync_playwright

MIN_STEP = 10.0  # CIE76 dE between touching surfaces, and enabled vs disabled (owner 2026-10-12)
SAME = 1.0  # below this two fills are the same paint
MIN_TEXT = 4.5  # WCAG AA body-text floor
# A text group may lose at most 5% of its baseline contrast. The owner's bar is "never
# dimmer"; the one drop he accepted as intentional is a faint label on /admit-meds v2,
# 2.09 -> 2.00 (-4.3%). Computed colours are deterministic, so no noise margin is needed.
# Measured (fixtures/admit-meds vs kernel): rejected v1 drops 15 groups by 17-31% (body
# 7.98 -> 5.52); accepted v2 also drops text on its lifted frame by 10-19% (h1 14.74 ->
# 11.98), so the two overlap and no relative tolerance separates them cleanly.
TEXT_DROP = 0.05
TOP = 25  # rows printed per finding list

# Settles the page: fonts loaded, then 300 ms in which no finite animation or transition
# runs (one a timer starts after load resets the window, so it is waited out too) and
# layout, element count and text length hold still. Infinite animations never end and are
# ignored. Returns what was still busy when the limit ran out, [] when settled.
_SETTLE_JS = """
async (limitMs) => {
  const t0 = performance.now();
  const left = () => limitMs - (performance.now() - t0);
  const fonts = await Promise.race([document.fonts.ready.then(() => true),
                                    new Promise(r => setTimeout(() => r(false), Math.max(0, left())))]);
  const label = el => !el ? '?' : el.tagName.toLowerCase() + (el.id ? '#' + el.id : '') +
    [...el.classList].slice(0, 2).map(c => '.' + c).join('');
  const busy = () => document.getAnimations().filter(a =>
    a.playState === 'running' && Number.isFinite(a.effect?.getComputedTiming().endTime));
  const layout = () => { const e = document.documentElement;
    return [e.scrollWidth, e.scrollHeight, document.getElementsByTagName('*').length,
            document.body ? document.body.innerText.length : 0].join(); };
  let last = layout(), moved = performance.now(), quiet = performance.now();
  while (performance.now() - quiet < 300) {
    if (left() <= 0) return [...(fonts ? [] : ['fonts still loading']),
      ...busy().map(a => (a.animationName ? 'animation ' + a.animationName : a.transitionProperty ?
        'transition ' + a.transitionProperty : 'animation') + ' on ' + label(a.effect?.target)),
      ...(performance.now() - moved < 300 ? ['layout still changing'] : [])];
    await new Promise(r => requestAnimationFrame(r));
    const now = layout();
    if (now !== last) moved = performance.now();
    if (now !== last || busy().length) quiet = performance.now();
    last = now;
  }
  return fonts ? [] : ['fonts still loading'];
}
"""

# Returns what the browser paints, as RGB triples; all judgement happens in Python.
# Paint model: inside every enclosing opacity group an element paints over `loc`; what
# reaches the screen is k * loc + m (an opacity group mixes its content with the backdrop,
# which is affine). A canvas normalizes any computed colour format to RGBA bytes.
_MEASURE_JS = """
() => {
  const ctx = document.createElement('canvas').getContext('2d', {willReadFrequently: true});
  const cache = new Map();
  const rgba = css => {
    if (!cache.has(css)) {
      ctx.clearRect(0, 0, 1, 1);
      ctx.fillStyle = 'rgba(0,0,0,0)';
      ctx.fillStyle = css;
      ctx.fillRect(0, 0, 1, 1);
      const d = ctx.getImageData(0, 0, 1, 1).data;
      cache.set(css, [d[0], d[1], d[2], d[3] / 255]);
    }
    return cache.get(css);
  };
  const NONE = [0, 0, 0, 0];
  const over = (c, u) => [0, 1, 2].map(i => c[3] * c[i] + (1 - c[3]) * u[i]);
  const shown = (s, c) => c.map((v, i) => s.k * v + s.m[i]);
  const enter = (p, el, cs) => {
    if (cs.display === 'contents') return {...p, fill: NONE};  // no box: no fill, no group
    const o = parseFloat(cs.opacity);
    const fill = cs.visibility === 'visible' ? rgba(cs.backgroundColor) : NONE;
    return {k: p.k * o, m: p.m.map((v, i) => v + p.k * (1 - o) * p.loc[i]), loc: over(fill, p.loc), fill};
  };
  const ROOT = {k: 1, m: [0, 0, 0], loc: [255, 255, 255], fill: NONE};
  const states = new Map();
  const stateOf = el => {
    if (!el) return ROOT;
    if (!states.has(el)) states.set(el, enter(stateOf(el.parentElement), el, getComputedStyle(el)));
    return states.get(el);
  };
  const label = el => el.tagName.toLowerCase() + (el.id ? '#' + el.id : '') +
    [...el.classList].slice(0, 2).map(c => '.' + c).join('');
  const sig = el => el.tagName.toLowerCase() + [...el.classList].slice(0, 1).map(c => '.' + c).join('');
  const size = el => { const r = el.getBoundingClientRect(); return [r.width, r.height]; };
  const painter = el => {
    for (let e = el.parentElement; e; e = e.parentElement) if (stateOf(e).fill[3] > 0) return label(e);
    return 'canvas';
  };
  const CONTROL = 'button, input, select, textarea, a, summary, [role=button], [role=tab], ' +
    '[role=menuitem], [role=option], [role=switch], [role=checkbox], [role=radio]';

  const layers = [];
  for (const el of document.querySelectorAll('body, body *')) {
    const s = stateOf(el);
    const [w, h] = size(el);
    if (s.fill[3] === 0 || s.k === 0 || w < 24 || h < 16) continue;
    const p = stateOf(el.parentElement);
    layers.push({layer: label(el), under: painter(el), control: el.matches(CONTROL), dimmed: p.k < 1,
                 rgb: shown(s, s.loc), under_rgb: shown(p, p.loc)});
  }

  const texts = [];
  // :disabled covers form controls and a disabled fieldset with everything inside it.
  const INACTIVE = ':disabled, [aria-disabled=true]';
  const run = el => {
    const cs = getComputedStyle(el);
    const [w, h] = size(el);
    const s = stateOf(el);
    if (!w || !h || cs.visibility !== 'visible' || s.k === 0) return;
    texts.push({sig: sig(el), inactive: !!el.closest(INACTIVE), fg: shown(s, over(rgba(cs.color), s.loc)), bg: shown(s, s.loc)});
  };
  const walk = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  for (let n; (n = walk.nextNode());) {
    if (n.textContent.trim() && !n.parentElement.closest('textarea, select, script, style, noscript, template')) run(n.parentElement);
  }
  const NOT_TEXT = ['checkbox', 'radio', 'range', 'color', 'file', 'hidden', 'image'];
  for (const el of document.querySelectorAll('input, textarea, select')) {
    const value = el.tagName === 'SELECT' ? (el.selectedOptions[0]?.text ?? '') : el.value;
    if (value.trim() && !NOT_TEXT.includes(el.type)) run(el);
  }

  const buttons = [];
  const BUTTON = 'button, input[type=button], input[type=submit], input[type=reset], [role=button]';
  for (const el of document.querySelectorAll(BUTTON)) {
    const [w, h] = size(el);
    if (el.matches(':disabled') || el.getAttribute('aria-disabled') === 'true' || !w || !h ||
        getComputedStyle(el).visibility !== 'visible' || stateOf(el).k === 0) continue;
    const look = () => {
      const cs = getComputedStyle(el);
      const s = enter(stateOf(el.parentElement), el, cs);
      return {label: shown(s, over(rgba(cs.color), s.loc)), fill: shown(s, s.loc)};
    };
    const enabled = look();
    const saved = ['disabled', 'aria-disabled', 'style'].map(a => el.getAttribute(a));
    const put = (a, v) => v === null ? el.removeAttribute(a) : el.setAttribute(a, v);
    // Transitions off, or getComputedStyle returns the start of a transition (the enabled colour).
    el.setAttribute('style', (saved[2] ?? '') + ';transition:none!important');  // attribute, not CSSOM: CSSOM edits leave style="" behind
    if ('disabled' in el) el.disabled = true;
    el.setAttribute('aria-disabled', 'true');
    const disabled = look();
    put('disabled', saved[0]);
    put('aria-disabled', saved[1]);
    getComputedStyle(el).color;  // settle the enabled style before transitions come back
    put('style', saved[2]);
    buttons.push({control: label(el), enabled, disabled});
  }
  return {layers, texts, buttons};
}
"""


def lab(rgb: tuple[float, ...] | list[float]) -> tuple[float, float, float]:
    """CIE Lab (D65) of an sRGB triple (0-255)."""
    def lin(c: float) -> float:
        c /= 255
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    def f(t: float) -> float:
        return t ** (1 / 3) if t > 0.008856 else 7.787 * t + 16 / 116

    r, g, b = (lin(v) for v in rgb)
    x = (0.4124 * r + 0.3576 * g + 0.1805 * b) / 0.95047
    y = 0.2126 * r + 0.7152 * g + 0.0722 * b
    z = (0.0193 * r + 0.1192 * g + 0.9505 * b) / 1.08883
    fx, fy, fz = f(x), f(y), f(z)
    return 116 * fy - 16, 500 * (fx - fy), 200 * (fy - fz)


def delta_e(a: list[float], b: list[float]) -> float:
    """CIE76 distance between two sRGB triples (0-255)."""
    return sum((p - q) ** 2 for p, q in zip(lab(a), lab(b))) ** 0.5


def contrast(fg: list[float], bg: list[float]) -> float:
    """WCAG 2 contrast ratio of two sRGB triples (0-255)."""
    def lum(c: list[float]) -> float:
        lin = [v / 255 / 12.92 if v / 255 <= 0.04045 else ((v / 255 + 0.055) / 1.055) ** 2.4 for v in c]
        return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]
    hi, lo = sorted((lum(fg), lum(bg)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def _rgb(c: list[float]) -> tuple[int, ...]:
    return tuple(round(v) for v in c)


def settle(page: Page, limit_ms: int = 15000) -> list[str]:
    """Wait for fonts, then until for 300 ms no finite animation or transition has run and
    layout held still. Returns what was still busy if limit_ms ran out ([] when settled)."""
    return page.evaluate(_SETTLE_JS, limit_ms)


def measure(page: Page) -> dict[str, list[dict[str, Any]]]:
    """Painted layers, text runs and enabled buttons of the current page, as painted RGB."""
    return page.evaluate(_MEASURE_JS)


def gate_surfaces(layers: list[dict[str, Any]], max_near: int) -> dict[str, Any]:
    """Gate A. Near misses (1 <= dE < 10) and identical fills (dE < 1), grouped by
    layer/under/colours, most frequent first. Fails on near > max_near or any
    identical fill on a non-control. Layers inside an ancestor with opacity < 1 are a
    de-emphasized state (lead decision 2026-11-02, like disabled controls): reported
    as "dimmed", never failed."""
    kinds: dict[str, Counter] = {"near": Counter(), "same": Counter(), "same_control": Counter(), "dimmed": Counter()}
    d_of: dict[tuple, float] = {}
    clear = 0
    for row in layers:
        d = delta_e(row["rgb"], row["under_rgb"])
        key = (row["layer"], _rgb(row["rgb"]), row["under"], _rgb(row["under_rgb"]))
        kind = (None if d >= MIN_STEP else "dimmed" if row["dimmed"]
                else ("same_control" if row["control"] else "same") if d < SAME else "near")
        if kind is None:
            clear += 1
            continue
        kinds[kind][key] += 1
        d_of[key] = d
    rows = {kind: [{"layer": k[0], "rgb": k[1], "under": k[2], "under_rgb": k[3], "dE": round(d_of[k], 2), "n": n}
                   for k, n in sorted(c.items(), key=lambda t: (-t[1], d_of[t[0]], t[0]))]
            for kind, c in kinds.items()}
    near = sum(kinds["near"].values())
    same = sum(kinds["same"].values())
    return {"ok": near <= max_near and same == 0, "layers": len(layers), "clear": clear,
            "near": near, "max_near": max_near, "same": same,
            "same_control": sum(kinds["same_control"].values()), "dimmed": sum(kinds["dimmed"].values()),
            "near_rows": rows["near"], "same_rows": rows["same"], "same_control_rows": rows["same_control"],
            "dimmed_rows": rows["dimmed"]}


def text_groups(texts: list[dict[str, Any]]) -> dict[str, float]:
    """Lowest contrast per element signature, over text outside inactive controls."""
    groups: dict[str, float] = {}
    for t in texts:
        if t["inactive"]:
            continue
        r = contrast(t["fg"], t["bg"])
        groups[t["sig"]] = min(r, groups.get(t["sig"], r))
    return {g: round(r, 3) for g, r in sorted(groups.items())}


def gate_text(texts: list[dict[str, Any]], max_text: int, baseline: dict[str, float] | None) -> dict[str, Any]:
    """Gate B. Runs below 4.5:1 (fail beyond max_text), and with a baseline every group
    whose lowest contrast fell more than TEXT_DROP below it. Text inside an inactive
    control is only reported (WCAG 1.4.3 exempts inactive UI components)."""
    low = Counter(t["sig"] for t in texts if not t["inactive"] and contrast(t["fg"], t["bg"]) < MIN_TEXT)
    inactive: dict[str, list[float]] = {}
    for t in texts:
        if t["inactive"]:
            inactive.setdefault(t["sig"], []).append(contrast(t["fg"], t["bg"]))
    inactive_rows = [{"sig": g, "min": round(min(v), 3), "n": len(v)} for g, v in sorted(inactive.items())]
    groups = text_groups(texts)
    low_rows = sorted(({"sig": g, "min": groups[g], "n": n} for g, n in low.items()), key=lambda r: (r["min"], r["sig"]))
    dropped, missing = [], []
    if baseline is not None:
        dropped = sorted(({"sig": g, "was": was, "now": groups[g], "change": round(groups[g] / was - 1, 3)}
                          for g, was in baseline.items() if g in groups and groups[g] < was * (1 - TEXT_DROP)),
                         key=lambda r: (r["change"], r["sig"]))
        missing = sorted(g for g in baseline if g not in groups)
    n_low = sum(low.values())
    return {"ok": n_low <= max_text and not dropped, "runs": len(texts), "groups": len(groups),
            "below_floor": n_low, "max_text": max_text, "baseline": baseline is not None,
            "inactive": sum(r["n"] for r in inactive_rows), "low_rows": low_rows, "dropped_rows": dropped,
            "missing_groups": missing, "inactive_rows": inactive_rows}


def gate_controls(buttons: list[dict[str, Any]]) -> dict[str, Any]:
    """Gate C. Enabled label contrast >= 4.5:1, and a disabled style that differs from
    enabled by >= 10 dE in label colour or fill. No disabled style at all (both < 1 dE;
    lead decision 2026-11-02 after a live Census run) is reported, not failed."""
    rows = []
    no_style: Counter = Counter()
    for b in buttons:
        en, dis = b["enabled"], b["disabled"]
        ratio = contrast(en["label"], en["fill"])
        d_label, d_fill = delta_e(en["label"], dis["label"]), delta_e(en["fill"], dis["fill"])
        if max(d_label, d_fill) < SAME:
            no_style[b["control"]] += 1
        problems = ([f"label {ratio:.2f}:1 < {MIN_TEXT}"] if ratio < MIN_TEXT else []) + \
                   ([f"disabled looks enabled (label dE {d_label:.1f}, fill dE {d_fill:.1f})"]
                    if SAME <= max(d_label, d_fill) < MIN_STEP else [])
        if problems:
            rows.append({"control": b["control"], "label_ratio": round(ratio, 2), "label_dE": round(d_label, 1),
                         "fill_dE": round(d_fill, 1), "problems": problems})
    grouped = Counter(json.dumps(r, sort_keys=True) for r in rows)
    fails = [{**json.loads(k), "n": n} for k, n in sorted(grouped.items(), key=lambda t: (-t[1], t[0]))]
    return {"ok": not rows, "buttons": len(buttons), "failing": len(rows),
            "low_label": sum(r["label_ratio"] < MIN_TEXT for r in rows),
            "looks_enabled_when_disabled": sum(any(p.startswith("disabled") for p in r["problems"]) for r in rows),
            "no_disabled_style": sum(no_style.values()), "rows": fails,
            "no_disabled_style_rows": [{"control": k, "n": n} for k, n in sorted(no_style.items(), key=lambda t: (-t[1], t[0]))]}


def check_page(page: Page, max_near: int, max_text: int, baseline: dict[str, float] | None) -> dict[str, Any]:
    """Measure the settled page and run the three gates."""
    m = measure(page)
    a = gate_surfaces(m["layers"], max_near)
    b = gate_text(m["texts"], max_text, baseline)
    c = gate_controls(m["buttons"])
    empty = [what for what, n in (("painted layers", a["layers"]), ("text runs", b["runs"])) if n == 0]
    return {"ok": a["ok"] and b["ok"] and c["ok"] and not empty, "empty": empty,
            "A": a, "B": b, "C": c, "text_groups": text_groups(m["texts"])}


def load_baseline(path: str) -> dict[str, dict[str, float]]:
    """Per-viewport text groups from a --record file. Raises ValueError with the reason."""
    try:
        data = json.loads(Path(path).read_text())
    except FileNotFoundError:
        raise ValueError(f"baseline not found: {path}") from None
    except (OSError, json.JSONDecodeError) as e:
        raise ValueError(f"baseline unreadable: {path}: {e}") from None
    views = data.get("viewports") if isinstance(data, dict) else None
    if not isinstance(views, dict) or not views or not all(isinstance(v.get("text_groups"), dict) for v in views.values()):
        raise ValueError(f"baseline has no per-viewport text_groups: {path}")
    return {vp: v["text_groups"] for vp, v in views.items()}


def _print(vp: str, r: dict[str, Any]) -> None:
    a, b, c = r["A"], r["B"], r["C"]
    word = lambda ok: "PASS" if ok else "FAIL"  # noqa: E731
    print(f"== {vp}  painted layers {a['layers']} | text runs {b['runs']} | enabled buttons {c['buttons']}")
    if r["unsettled"]:
        print(f"   WARNING not settled, measured anyway: {'; '.join(r['unsettled'])}")
    for what in r["empty"]:
        print(f"   FAIL: no {what} measured (blank page, wrong --ready, or a redirect?)")
    print(f"A surfaces  {word(a['ok'])}  near miss {a['near']} (max {a['max_near']}) | identical fill "
          f"{a['same']} non-control, {a['same_control']} control (reported) | under opacity < 1 "
          f"{a['dimmed']} (reported) | clear {a['clear']}")
    for kind, tag in (("near_rows", "near"), ("same_rows", "SAME"), ("same_control_rows", "same/control"),
                      ("dimmed_rows", "dimmed")):
        for x in a[kind][:TOP]:
            print(f"   {tag:12s} dE {x['dE']:4.1f} x{x['n']:<3d} {x['layer']} rgb{x['rgb']}  on  {x['under']} rgb{x['under_rgb']}")
    base = f" | groups >{TEXT_DROP:.0%} dimmer than baseline {len(b['dropped_rows'])}" if b["baseline"] else ""
    print(f"B text      {word(b['ok'])}  below {MIN_TEXT}:1 {b['below_floor']} (max {b['max_text']}) | groups {b['groups']}{base}"
          f" | in inactive controls {b['inactive']} (reported)")
    for x in b["dropped_rows"][:TOP]:
        print(f"   dimmer   {x['sig']:28s} {x['was']:5.2f} -> {x['now']:5.2f} ({x['change']:+.1%})")
    for x in b["low_rows"][:TOP]:
        print(f"   low      {x['sig']:28s} {x['min']:5.2f}:1 x{x['n']}")
    for x in b["inactive_rows"][:TOP]:
        print(f"   inactive {x['sig']:28s} {x['min']:5.2f}:1 x{x['n']}")
    if b["missing_groups"]:
        print(f"   baseline groups not on this page: {', '.join(b['missing_groups'][:TOP])}")
    print(f"C controls  {word(c['ok'])}  label < {MIN_TEXT}:1 {c['low_label']} | disabled within {MIN_STEP:g} dE "
          f"of enabled {c['looks_enabled_when_disabled']} | no disabled style {c['no_disabled_style']} (reported)")
    for x in c["rows"][:TOP]:
        print(f"   x{x['n']:<3d} {x['control']}: {'; '.join(x['problems'])}")
    for x in c["no_disabled_style_rows"][:TOP]:
        print(f"   no disabled style x{x['n']:<3d} {x['control']}")
    failed = [g for g in "ABC" if not r[g]["ok"]] + (["empty"] if r["empty"] else [])
    print(f"RESULT {vp} {'PASS' if r['ok'] else 'FAIL (' + ', '.join(failed) + ')'}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="no-mud check", description=__doc__.split("\n\n")[0],
                                 epilog=__doc__.split("\n\n", 2)[2], formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("target", help="URL or local HTML file")
    ap.add_argument("--state", help="Playwright storage-state JSON (logged-in session from the app's helper)")
    ap.add_argument("--viewport", action="append", metavar="WxH", help="repeatable; default 1440x900")
    ap.add_argument("--ready", metavar="SELECTOR", help="wait until this is visible before settling")
    ap.add_argument("--css-override", metavar="FILE", help="stylesheet injected after load (measure before deploying)")
    ap.add_argument("--record", metavar="OUT.json", help="save per-group text contrast")
    ap.add_argument("--baseline", metavar="IN.json", help="fail text groups that got dimmer than this record")
    ap.add_argument("--max-near", type=int, default=0, help="near misses allowed (ratchet, default 0)")
    ap.add_argument("--max-text", type=int, default=0, help="text runs below 4.5:1 allowed (ratchet, default 0)")
    ap.add_argument("--screenshot", metavar="PATH.png", help="full-page PNG of each viewport as measured; "
                    "with several viewports -WxH goes before the extension")
    ap.add_argument("--json", action="store_true", help="machine-readable output")
    args = ap.parse_args(argv)

    viewports = args.viewport or ["1440x900"]
    for vp in viewports:
        w, _, h = vp.partition("x")
        if not (w.isdigit() and h.isdigit()):
            ap.error(f"--viewport must be WxH, got {vp!r}")
    if Path(args.target).is_file():
        url = Path(args.target).resolve().as_uri()
    elif "://" in args.target:
        url = args.target
    else:
        ap.error(f"TARGET is neither a file nor a URL: {args.target!r}")
    baseline = None
    if args.baseline:
        try:
            baseline = load_baseline(args.baseline)
        except ValueError as e:
            print(json.dumps({"ok": False, "error": str(e)}) if args.json else f"FAIL {e}")
            return 1
    css = Path(args.css_override).read_text() if args.css_override else None

    results: dict[str, dict[str, Any]] = {}
    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--no-sandbox"])
        for vp in viewports:
            w, h = (int(v) for v in vp.split("x"))
            context = browser.new_context(viewport={"width": w, "height": h}, storage_state=args.state)
            page = context.new_page()
            page.goto(url, wait_until="load")
            if css is not None:
                page.add_style_tag(content=css)
            if args.ready:
                page.wait_for_selector(args.ready, state="visible")
            unsettled = settle(page)
            base_groups = None
            if baseline is not None:
                if vp not in baseline:
                    print(json.dumps({"ok": False, "error": f"baseline has no {vp} viewport"}) if args.json
                          else f"FAIL baseline has no {vp} viewport (has {', '.join(baseline)})")
                    browser.close()
                    return 1
                base_groups = baseline[vp]
            results[vp] = {**check_page(page, args.max_near, args.max_text, base_groups), "unsettled": unsettled}
            if args.screenshot:
                # The disabled probe restored the page synchronously; let the restored page paint.
                results[vp]["unsettled"] += [f"before screenshot: {x}" for x in settle(page)]
                shot = Path(args.screenshot)
                if len(viewports) > 1:
                    shot = shot.with_name(f"{shot.stem}-{vp}{shot.suffix}")
                page.screenshot(path=str(shot), full_page=True, type="png")
                results[vp]["screenshot"] = str(shot)
            context.close()
        browser.close()

    if args.record:
        Path(args.record).write_text(json.dumps(
            {"tool": "no-mud check", "target": args.target, "css_override": args.css_override,
             "viewports": {vp: {"text_groups": r["text_groups"]} for vp, r in results.items()}}, indent=1) + "\n")
    ok = all(r["ok"] for r in results.values())
    if args.json:
        print(json.dumps({"ok": ok, "target": args.target, "viewports": results}, indent=1))
    else:
        for vp, r in results.items():
            _print(vp, r)
            if "screenshot" in r:
                print(f"screenshot {vp} -> {r['screenshot']}")
        if args.record:
            print(f"recorded text groups -> {args.record}")
        print("NO-MUD PASS" if ok else "NO-MUD FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
