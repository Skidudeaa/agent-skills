"""Generate one blind eye-test round: can an agent judge UI color/contrast by looking?

    /root/somaNotes/.venv/bin/python make_round.py --out /root/scratch/round-001

Writes 12 swatch pairs (dE76 0/5/10/20, three each) and 8 /admit-meds screenshots (2 clean,
6 flawed) into --out under random names, and prints the answer key to STDOUT. Nothing else
is written unless --key-file is given. Synthetic data only (the falsifier harness, mock Jev).
"""
from __future__ import annotations

import argparse
import importlib.util
import io
import logging
import os
import random
import statistics
import sys
import time
from pathlib import Path

logging.disable(logging.CRITICAL)  # the harness logs SQLAlchemy tracebacks from an unrelated endpoint
sys.dont_write_bytecode = True  # keep .pyc files out of the read-only somaNotes tree

HERE = Path(__file__).resolve().parent
ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
ap.add_argument("--out", required=True, type=Path, help="round folder (created; must be empty or new)")
ap.add_argument("--key-file", type=Path, help="also write the key here (default: stdout only)")
ap.add_argument("--seed", type=int, help="replay a round from the seed in its key (default: os.urandom)")
ap.add_argument("--tree", type=Path, default=Path("/root/somaNotes"), help="somaNotes checkout holding the falsifier harness (read-only)")
ap.add_argument("--fixtures", type=Path, default=HERE.parent / "fixtures" / "admit-meds", help="folder with v1.css (rejected) and v2.1.css (accepted)")
args = ap.parse_args()
OUT = args.out.resolve()  # the harness import chdirs into the tree; resolve before that
KEY_FILE = args.key_file.resolve() if args.key_file else None
TREE = args.tree.resolve()
V1 = (args.fixtures / "v1.css").read_text()
V2 = (args.fixtures / "v2.1.css").read_text()

sys.path.insert(0, str(TREE))
spec = importlib.util.spec_from_file_location("falsifier", TREE / "tests/playwright/admit_meds_ui_falsifier.py")
h = importlib.util.module_from_spec(spec)
spec.loader.exec_module(h)  # serves the real /admit-meds in-process with a mock model

from PIL import Image  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

from tools.desk_depth_check import delta_e, lab  # noqa: E402

Rgb = tuple[int, int, int]
SEED = args.seed if args.seed is not None else int.from_bytes(os.urandom(8), "big")
rng = random.Random(SEED)

# ---------------------------------------------------------------- swatches
SWATCH_BG = "#0D0906"
PAD, GAP, W, H = 20, 12, 220, 140  # css px; the file is 2x
DE_CLASSES = (0, 5, 10, 20)
L_BANDS = ((3, 9), (9, 15), (15, 20))  # one pair per band, so each class spans the dark range


def warm_dark(lo: float, hi: float) -> Rgb:
    while True:
        r = rng.randint(8, 80)
        g = round(r * rng.uniform(0.55, 0.85))
        b = round(g * rng.uniform(0.5, 0.9))
        if lo <= lab((r, g, b))[0] <= hi:
            return r, g, b


def at_de(base: Rgb, de: float, near: Rgb | None = None) -> Rgb:
    """An 8-bit brown (r >= g >= b, not saturated) whose CIE76 dE from `base` is `de` +-0.03, measured on the 8-bit values.
    Random direction, or on the line from `base` toward `near` (+-1 per channel) when given."""
    if de == 0:
        return base
    k = int(5 * de) + 10
    lb = lab(base)
    for _ in range(400_000):
        if near is None:
            c = tuple(min(255, max(0, v + rng.randint(-k, k))) for v in base)
        else:
            t = rng.uniform(0, 1.5)
            c = tuple(min(255, max(0, round(v + t * (n - v)) + rng.randint(-1, 1))) for v, n in zip(base, near))
        if c[0] >= c[1] >= c[2] and c[1] >= 0.45 * c[0] and c[2] >= 0.3 * c[1] and abs(delta_e(lb, lab(c)) - de) <= 0.03:
            return c
    raise RuntimeError(f"no 8-bit color at dE {de} from {base}")


def render_swatches(browser) -> list[tuple[str, dict, Image.Image]]:
    page = browser.new_context(viewport={"width": 700, "height": 400}, device_scale_factor=2).new_page()
    out = []
    for de in DE_CLASSES:
        for lo, hi in L_BANDS:
            a = warm_dark(lo, hi)
            b = at_de(a, de)
            left, right = (a, b) if rng.random() < 0.5 else (b, a)
            box = lambda c: f"width:{W}px;height:{H}px;background:rgb{c}"
            page.set_content(f'<body style="margin:0;background:{SWATCH_BG}"><div id=s style="display:flex;width:fit-content;gap:{GAP}px;padding:{PAD}px;background:{SWATCH_BG}">'
                             f'<div style="{box(left)}"></div><div style="{box(right)}"></div></div>')
            im = Image.open(io.BytesIO(page.locator("#s").screenshot())).convert("RGB")
            px = lambda x: im.getpixel((int((x + W / 2) * 2), int((PAD + H / 2) * 2)))
            got = (px(PAD), px(PAD + W + GAP))
            assert got == (left, right), f"browser changed the swatch colors: wanted {(left, right)} got {got}"
            out.append(("swatch", {"truth": "same" if de == 0 else "different", "label": f"swatch dE {de}",
                                   "size": f"dE76 {delta_e(lab(got[0]), lab(got[1])):.2f}"}, im))
    return out


# ---------------------------------------------------------------- pages
CLIP = {"x": 0, "y": 0, "width": 1440, "height": 900}
# five meds: one of them "not taking", which the page itself dims (the real disabled row)
PASTE = "\n".join(l for l in h.PASTE.splitlines() if l.startswith("Medication") or l.startswith("Current")
                  or any(m in l for m in ("carvedilol", "apixaban", "lisinopril", "amiodarone", "cyclobenzaprine")))

RECTS_JS = """() => {
  const r = e => { if (!e) return null; const b = e.getBoundingClientRect(); return [b.x, b.y, b.width, b.height]; };
  const q = s => r(document.querySelector(s));
  const live = '.panel .med:not(.not-taking) :is(input:not([type=checkbox]), select)';
  return {panel: q('.panel.review'), h2: [...document.querySelectorAll('h2')].slice(0, 2).map(r),
    hold: q('.med:not(.not-taking) [data-intent=hold]'), hold_dis: q('.med.not-taking [data-intent=hold]'),
    resume: q('.med:not(.not-taking) [data-intent=bridge]'),
    status: q('#am-status'), badge: q('.badge'), muted: q('.heading span.muted'),
    fields: [...document.querySelectorAll(live)].map(r).filter(b => b[2] > 20 && b[1] + b[3] < 900)};
}"""


def render_page(browser, base: str, css: str | None) -> tuple[Image.Image, dict]:
    """css None = kernel as shipped (flag off); else the ladder file served in place of oi-depth-ladder.css."""
    h.templates.env.globals["feature_enabled"] = lambda n: css is not None and n == "ENABLE_OI_DEPTH_LADDER"
    page = browser.new_context(viewport={"width": 1440, "height": 900}, device_scale_factor=2).new_page()
    page.clock.set_fixed_time("2026-09-24T20:00:00")  # the masthead shows the time; clean copies must be pixel-identical
    if css is not None:  # closure factory: a lambda default arg would receive the Request
        page.route("**/css/oi-depth-ladder.css*", (lambda c: lambda r: r.fulfill(body=c, content_type="text/css"))(css))
    page.goto(base + "/admit-meds", wait_until="networkidle")
    h.read_list(page, PASTE)
    page.evaluate("document.fonts.ready")
    page.mouse.move(2, 2)  # no hover border from where the Read click left the mouse
    page.wait_for_timeout(800)
    rects = page.evaluate(RECTS_JS)
    im = Image.open(io.BytesIO(page.screenshot(clip=CLIP))).convert("RGB")
    page.context.close()
    return im, rects


def crop(im: Image.Image, box, inset: float = 0) -> Image.Image:
    x, y, w, hh = box
    return im.crop((int((x + inset) * 2), int((y + inset) * 2), int((x + w - inset) * 2), int((y + hh - inset) * 2)))


def wcag(a: Rgb, b: Rgb) -> float:
    lum = lambda c: sum(k * (v / 255 / 12.92 if v / 255 <= 0.04045 else ((v / 255 + 0.055) / 1.055) ** 2.4) for k, v in zip((0.2126, 0.7152, 0.0722), c))
    hi, lo = sorted((lum(a), lum(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def fill_ink(im: Image.Image, box, inset: float = 0) -> tuple[Rgb, Rgb]:
    """(background, ink) of a text box on the render: the commonest color and the one farthest from it in luminance."""
    colors = crop(im, box, inset).getcolors(maxcolors=1_000_000)
    bg = max(colors)[1]
    return bg, max(colors, key=lambda c: abs(lab(c[1])[0] - lab(bg)[0]))[1]


def measure(im: Image.Image, R: dict) -> dict:
    ratio = lambda box, inset=0: wcag(*fill_ink(im, box, inset))
    px = lambda x, y: im.getpixel((int(x * 2), int(y * 2)))
    panel = px(R["panel"][0] + 8, R["panel"][1] + 8)
    fields = [delta_e(lab(px(x + 4, y + hh / 2)), lab(px(x - 3, y + hh / 2))) for x, y, w, hh in R["fields"]]
    return {
        "text": statistics.median(ratio(b) for b in R["h2"]), "muted": ratio(R["muted"]), "status": ratio(R["status"]),
        "hold": ratio(R["hold"], 4), "hold_dis": ratio(R["hold_dis"], 4),
        "field_dE": statistics.median(fields),
        "frame_dE": delta_e(lab(px(6, 400)), lab(panel)),
        "teal_amber_dE": delta_e(lab(fill_ink(im, R["status"])[1]), lab(fill_ink(im, R["badge"])[1])),
        "_panel": panel, "_inset": px(R["fields"][0][0] + 4, R["fields"][0][1] + R["fields"][0][3] / 2),
        "_text": fill_ink(im, R["h2"][0])[1], "_muted": fill_ink(im, R["muted"])[1], "_teal": fill_ink(im, R["resume"], 4)[0], "_amber": fill_ink(im, R["badge"])[1],
    }


def mix(c: Rgb, bg: Rgb, t: float) -> str:
    return "#%02x%02x%02x" % tuple(round(v + (b - v) * t) for v, b in zip(c, bg))


def dim_t(text: Rgb, bg: Rgb, target: float) -> float:
    """How far to mix `text` toward `bg` (0..1) to reach WCAG `target`:1."""
    lo, hi = 0.0, 1.0
    for _ in range(30):
        t = (lo + hi) / 2
        lo, hi = (t, hi) if wcag(tuple(round(v + (b - v) * t) for v, b in zip(text, bg)), bg) > target else (lo, t)
    return lo


def mud(c: Rgb) -> str:
    """Pull a status hue 85% toward one brown: teal and amber stop being distinguishable."""
    return "#%02x%02x%02x" % tuple(round(0.15 * v + 0.85 * b) for v, b in zip(c, (0x8A, 0x75, 0x60)))


SCOPE = '.oi-root[data-oi-ladder="derived"]'


def flaws(m: dict) -> dict[str, str]:
    """Extra unlayered CSS appended to the accepted v2 ladder; each plants one flaw."""
    field = at_de(m["_panel"], 4.0, near=m["_inset"])
    t = dim_t(m["_text"], m["_panel"], 5.0)  # all text roles dim by the same fraction, so body lands at 5:1
    dim = mix(m["_text"], m["_panel"], t)
    return {
        "text-dim": f"{SCOPE}{{color:{dim};--oi-text-primary:{dim};--oi-text-body:{dim};--oi-text-muted:{mix(m['_muted'], m['_panel'], t)}}}",
        "buttons-look-disabled": f"{SCOPE} button:not(:disabled):not(.not-taking button){{opacity:.65}}",  # the not-taking row's own opacity
        "fields-4dE": f"{SCOPE} .panel :is(input:not([type=checkbox]),select,textarea){{background-color:rgb{field}}}",
        "muddy-accents": f"{SCOPE}{{--oi-status-positive:{mud(m['_teal'])};--oi-status-warning:{mud(m['_amber'])}}}",
    }


def page_kinds(browser, base: str) -> list[tuple[str, dict, Image.Image]]:
    clean, R = render_page(browser, base, V2)
    base_m = measure(clean, R)
    jobs = [("v1-brown-wash", V1, "FLAW"), ("kernel-flat", None, "FLAW")]
    jobs += [(k, V2 + "\n" + css, "FLAW") for k, css in flaws(base_m).items()]
    out = [("page", {"truth": "clean", "label": f"clean v2 ({c})", "m": base_m, "kind": "clean"}, clean) for c in "AB"]
    for kind, css, truth in jobs:
        im, R2 = render_page(browser, base, css)
        out.append(("page", {"truth": truth, "label": kind, "m": measure(im, R2), "kind": kind}, im))
    return out


SHOW = {  # which measurements describe each flaw; the clean copy's value is printed beside it
    "clean": ("text", "muted", "field_dE", "frame_dE"), "v1-brown-wash": ("text", "muted", "frame_dE", "field_dE"),
    "kernel-flat": ("frame_dE", "field_dE"), "text-dim": ("text", "muted"),
    "buttons-look-disabled": ("hold", "hold_dis"), "fields-4dE": ("field_dE",), "muddy-accents": ("teal_amber_dE", "status"),
}
UNIT = {"text": ":1", "muted": ":1", "hold": ":1", "hold_dis": ":1", "field_dE": " dE", "frame_dE": " dE", "teal_amber_dE": " dE", "status": ":1"}
NAME = {"text": "body text", "muted": "muted text", "hold": "Hold label", "hold_dis": "not-taking row Hold label",
        "field_dE": "field vs panel", "frame_dE": "frame vs panel", "teal_amber_dE": "teal vs amber text", "status": "teal status line"}


def describe(kind: str, m: dict, clean: dict) -> str:
    return "; ".join(f"{NAME[k]} {m[k]:.1f}{UNIT[k]} (clean {clean[k]:.1f})" if kind != "clean" else f"{NAME[k]} {m[k]:.1f}{UNIT[k]}"
                     for k in SHOW[kind])


def main() -> None:
    if OUT.exists() and any(OUT.iterdir()):
        raise SystemExit(f"{OUT} is not empty")
    OUT.mkdir(parents=True, exist_ok=True)
    base = h.serve()
    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--no-sandbox"])
        items = render_swatches(browser) + page_kinds(browser, base)
        browser.close()
    clean_m = next(i[1]["m"] for i in items if i[1].get("kind") == "clean")
    names: list[str] = []
    while len(names) < len(items):
        n = f"{rng.getrandbits(40):010x}.png"
        names += [n] * (n not in names)
    stamp = time.time()
    rows = []
    for (kind, info, im), name in zip(rng.sample(items, len(items)), names):
        # PIL writes no text/ICC chunks, so nothing in the file names the variant. A random
        # compression level per file keeps pixels identical but stops byte-identical images
        # (the two clean copies, the dE-0 swatches) from matching in `ls -l`.
        im.save(OUT / name, compress_level=rng.randint(1, 9))
        os.utime(OUT / name, (stamp, stamp))
        size = info["size"] if kind == "swatch" else describe(info["kind"], info["m"], clean_m)
        rows.append((name, kind, info["truth"], info["label"], size))
    rows.sort()
    key = [f"SEED {SEED}", "| file | kind | truth | variant | measured |", "|---|---|---|---|---|"]
    key += [f"| {' | '.join(r)} |" for r in rows]
    text = "\n".join(key)
    print(text)
    if KEY_FILE:
        KEY_FILE.write_text(text + "\n")


if __name__ == "__main__":
    main()
