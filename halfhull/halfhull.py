#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["pillow", "numpy", "playwright==1.58.0"]
# ///
"""halfhull: mock first, then build to the mock, then measure the build against it.

  init                       prepare this repository (DESIGN.md, .gitignore, pointers, edit guard)
  board  SCREEN URL{v} ...   capture variants a, b, c and write one page for the user to pick from
  approve SCREEN VARIANT     record the user's pick as the spec (docs/halfhull/SCREEN/)
  verify SCREEN BUILD_URL    capture the build exactly as the mock was captured, report the drift
  accept SCREEN              the user accepted the build: close the gate
  drop   SCREEN              the user abandoned the mock: close the gate
  status                     where every screen stands
  shot   URL LABEL           plain full-page captures at the fixed viewports
  guard                      edit guard for agent hooks (reads the hook event on stdin)

Run it as ./halfhull.py: uv builds the pinned environment, the same Playwright build eye uses
(uvx playwright@1.58.0 install chromium). init, approve, accept, drop, status and guard need only
the standard library, so plain python3 runs them anywhere.

Environment: HALFHULL_VIEWPORTS ("desktop:1440x900 tablet:1366x1024"), HALFHULL_STATE (Playwright
storage-state JSON for screens behind a login; never commit it), HALFHULL_SETTLE_MS (5000),
HALFHULL_DIR (scratch folder, .halfhull), HALFHULL_UI (comma-separated globs that count as UI
files for the guard, e.g. "frontend/*,static/*").
"""
import argparse
import base64
import datetime
import fnmatch
import hashlib
import html
import json
import os
import re
import shlex
import shutil
import sys
import tempfile
from pathlib import Path

SKILL = Path(__file__).resolve().parent
VARIANTS = ("a", "b", "c")
UI_EXT = {".tsx", ".jsx", ".vue", ".svelte", ".astro", ".html", ".htm", ".css", ".scss", ".sass", ".less", ".styl"}
POINTER = ("UI changes bigger than one component (a redesign, restyle, rearrangement or new screen, however the request "
           "is worded): use the halfhull skill before editing production UI files. It lives at "
           "~/.agents/skills/halfhull/SKILL.md; read it there if your skill list does not show it.")
HOOK = 'f="$HOME/.agents/skills/halfhull/halfhull.py"; [ -f "$f" ] || exit 0; exec python3 "$f" guard'
MAX_FIX_PASSES = 2

# Drift thresholds. A cell is 16 CSS px square. Tuned on tests/test_halfhull.py: different copy in the
# same layout stays quiet, a moved, missing or recoloured block does not.
CELL = 16
FILL_T = 14.0       # distance between a cell's fill (median RGB) in the mock and in the build
INK_T = 60.0        # distance between the ink colour (text, icons) of a cell in the mock and in the build
REACH = 2           # cells: content with nothing this near it in the other capture is out of place
SAME_SHAPE = 0.30   # two variants whose content sits in the same cells, by Jaccard distance


def die(message, code=2):
    print("halfhull: " + message, file=sys.stderr)
    sys.exit(code)


# ---------------------------------------------------------------- repository state

def repo_root(start=None):
    here = Path(start or os.getcwd()).resolve()
    for folder in [here, *here.parents]:
        if (folder / ".git").exists():
            return folder
    return here


def scratch(root):
    return root / os.environ.get("HALFHULL_DIR", ".halfhull")


def ensure_scratch(root):
    """The scratch folder ignores itself, so a saved login can never be staged whatever the repo's .gitignore says."""
    folder = scratch(root)
    folder.mkdir(parents=True, exist_ok=True)
    if not (folder / ".gitignore").exists():
        (folder / ".gitignore").write_text("*\n", encoding="utf-8")
    return folder


def spec_dir(root, screen):
    return root / "docs" / "halfhull" / screen


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = tempfile.NamedTemporaryFile("w", dir=str(path.parent), delete=False, encoding="utf-8")
    with handle:
        json.dump(data, handle, indent=2)
        handle.write("\n")
    os.replace(handle.name, path)


def load_state(root):
    try:
        state = json.loads((scratch(root) / "state.json").read_text(encoding="utf-8"))
        if isinstance(state.get("screens"), dict):
            return state
    except (OSError, ValueError, AttributeError):
        pass
    return {"screens": {}}


def save_state(root, state):
    write_json(ensure_scratch(root) / "state.json", state)


def load_spec(root, screen):
    try:
        return json.loads((spec_dir(root, screen) / "spec.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def screen_name(value):
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", value):
        raise argparse.ArgumentTypeError("screen names are lowercase letters, digits, - and _")
    return value


def rel(root, path):
    try:
        return str(Path(path).resolve().relative_to(root))
    except ValueError:
        return str(path)


def now():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ---------------------------------------------------------------- capture

def need_environment():
    """Capture commands need the pinned packages. Started with a bare python3, hand over to uv, which has them."""
    try:
        import numpy, PIL, playwright  # noqa: F401
    except ImportError:
        uv = shutil.which("uv")
        if not uv or os.environ.get("HALFHULL_UNDER_UV"):
            die("this command needs uv (https://docs.astral.sh/uv/) to build its environment")
        os.environ["HALFHULL_UNDER_UV"] = "1"
        os.execv(uv, [uv, "run", "--quiet", "--script", str(Path(__file__).resolve())] + sys.argv[1:])


def parse_viewports(text):
    out = []
    for item in text.split():
        match = re.fullmatch(r"([A-Za-z0-9_-]+):(\d+)x(\d+)", item)
        if not match:
            die('viewports look like "desktop:1440x900 tablet:1366x1024", got "%s"' % item)
        out.append([match.group(1), int(match.group(2)), int(match.group(3))])
    if not out:
        die("no viewports given")
    return out


def capture_settings(args):
    return {
        "viewports": parse_viewports(args.viewports or os.environ.get("HALFHULL_VIEWPORTS", "desktop:1440x900 tablet:1366x1024")),
        "settle_ms": int(args.settle_ms if args.settle_ms is not None else os.environ.get("HALFHULL_SETTLE_MS", 5000)),
        "wait_for": args.wait_for,
        "state": args.state or os.environ.get("HALFHULL_STATE") or None,
    }


SCROLLING_PANE = """() => {
  let best = null;
  for (const el of document.querySelectorAll('body, body *')) {
    if (!/(auto|scroll)/.test(getComputedStyle(el).overflowY)) continue;
    const hidden = el.scrollHeight - el.clientHeight;
    if (hidden > 8 && el.clientHeight >= 200 && el.clientWidth >= innerWidth * 0.3 && (!best || hidden > best.hidden))
      best = {hidden, what: el.tagName.toLowerCase() + (el.id ? '#' + el.id : el.classList.length ? '.' + el.classList[0] : '')};
  }
  return best;
}"""


def capture(jobs, cap):
    """jobs: [(url, {viewport name: output path})]. One browser; every page is captured the same way."""
    from playwright.sync_api import Error, sync_playwright

    if cap.get("state") and not Path(cap["state"]).is_file():
        die("login state file not found: %s" % cap["state"])
    with sync_playwright() as play:
        try:
            browser = play.chromium.launch()
        except Error as exc:
            die("could not start the browser. Install it once per machine:\n"
                "  uvx playwright@1.58.0 install chromium        (Linux server, as root: add --with-deps)\n%s" % exc)
        for name, width, height in cap["viewports"]:
            context = browser.new_context(viewport={"width": width, "height": height}, device_scale_factor=1,
                                          storage_state=cap.get("state") or None)
            page = context.new_page()
            for url, outputs in jobs:
                try:
                    response = page.goto(url, wait_until="load", timeout=30000)
                except Error as exc:
                    die("could not open %s\n%s" % (url, str(exc).splitlines()[0]))
                if response is not None and response.status >= 400:
                    die("%s answered HTTP %d" % (url, response.status))
                try:
                    # Data-driven screens finish loading; pages that hold a connection open stop at the cap.
                    page.wait_for_load_state("networkidle", timeout=cap["settle_ms"])
                except Error:
                    pass
                if cap.get("wait_for"):
                    try:
                        page.wait_for_selector(cap["wait_for"], timeout=15000)
                    except Error:
                        die('"%s" never appeared at %s' % (cap["wait_for"], url))
                try:
                    page.evaluate("document.fonts.ready.then(() => true)")
                except Error:
                    pass
                # An app shell scrolls inside a pane, and a full-page capture stops at the window. Grow the
                # window until the pane shows everything, or say plainly what the capture is missing.
                pane = page.evaluate(SCROLLING_PANE)
                if pane:
                    page.set_viewport_size({"width": width, "height": height + pane["hidden"]})
                    page.wait_for_timeout(150)
                    left = page.evaluate(SCROLLING_PANE)
                    print("expanded   scrolling pane %s by %dpx so the capture holds all of it" % (pane["what"], pane["hidden"]))
                    if left:
                        print("WARNING    %dpx inside %s still does not fit and is NOT in the capture." % (left["hidden"], left["what"]))
                target = Path(outputs[name])
                target.parent.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(target), full_page=True, animations="disabled", caret="hide")
                print('looked at  %s  "%s"  %s %dx%d' % (page.url, page.title(), name, width, height))
                if pane:
                    page.set_viewport_size({"width": width, "height": height})
                if page.url.split("#")[0].rstrip("/") != url.split("#")[0].rstrip("/"):
                    print("WARNING    redirected from %s. If that is a login page, pass --state." % url)
            context.close()
        browser.close()


# ---------------------------------------------------------------- drift between two captures

def _load(path):
    import numpy as np
    from PIL import Image
    return np.asarray(Image.open(path).convert("RGB")).astype(np.float32)


def _lum(img):
    return img[..., 0] * 0.299 + img[..., 1] * 0.587 + img[..., 2] * 0.114


def _profile(lum, bins=48):
    import numpy as np
    cuts = np.linspace(0, lum.shape[1], bins + 1).astype(int)
    return np.add.reduceat(lum, cuts[:-1], axis=1) / np.diff(cuts)


def _track(pa, pb, strip=32, reach=800, tol=5.0):
    """Vertical offset of the build for each row of the mock.

    A taller header pushes everything below it down. Without this, the whole page under it reads as
    drift. Walk down in strips; when a strip stops matching where it should, look for it higher or
    lower in the build, and carry that offset on if the strips below agree.
    """
    import numpy as np
    ha, hb = len(pa), len(pb)
    offsets = np.zeros(ha, dtype=np.int32)

    def miss(y0, shift):
        y1 = min(y0 + strip, ha)
        if y0 + shift < 0 or y1 + shift > hb:
            return float("inf")
        return float(np.abs(pa[y0:y1] - pb[y0 + shift:y1 + shift]).mean())

    def busy(y0):  # a flat strip matches anywhere, so only a strip with content in it counts
        return float(pa[y0:y0 + strip].std()) > 2.0

    shift = 0
    for y0 in range(0, ha, strip):
        y1 = min(y0 + strip, ha)
        block, rows, here = pa[y0:y1], y1 - y0, miss(y0, shift)
        if here > tol and busy(y0) and hb >= rows:
            low, high = max(-y0, shift - reach), min(hb - y1, shift + reach)
            if high >= low:
                windows = np.lib.stride_tricks.sliding_window_view(pb, rows, axis=0)[y0 + low:y0 + high + 1]
                errors = np.abs(windows - block.T[None]).mean(axis=(1, 2))
                best = float(errors.min())
                if best <= tol and best < here * 0.5:
                    # Repeated rows match at several offsets: take the one nearest the current offset.
                    near = np.flatnonzero(errors <= max(best * 1.25, best + 0.5)) + low
                    candidate = int(near[np.abs(near - shift).argmin()])
                    # A real shift carries on down the page. A lookalike somewhere else does not.
                    ahead = [y for y in range(y1, min(ha, y1 + 3 * strip), strip) if busy(y)]
                    if all(miss(y, candidate) <= tol and miss(y, candidate) <= miss(y, shift) for y in ahead):
                        shift = candidate
        offsets[y0:y1] = shift
    return offsets


def _cells(img):
    import numpy as np
    h, w = img.shape[:2]
    rows, cols = -(-h // CELL), -(-w // CELL)
    pad = [(0, rows * CELL - h), (0, cols * CELL - w)] + [(0, 0)] * (img.ndim - 2)
    padded = np.pad(img, pad, mode="edge")
    return padded.reshape((rows, CELL, cols, CELL) + img.shape[2:]).mean(axis=(1, 3))


def _edges(lum):
    import numpy as np
    grad = np.zeros_like(lum)
    grad[:, 1:] = np.abs(np.diff(lum, axis=1))
    grad[1:, :] = np.maximum(grad[1:, :], np.abs(np.diff(lum, axis=0)))
    return (grad > 6).astype(np.float32)  # low enough to see a white card on an off-white page


def _surface(img):
    """Per cell: the fill (median colour, whatever text sits on it), how many pixels are ink (far from that
    fill), the ink's mean colour, and the ink as a pixel mask."""
    import numpy as np
    h, w = img.shape[:2]
    rows, cols = -(-h // CELL), -(-w // CELL)
    padded = np.pad(img, [(0, rows * CELL - h), (0, cols * CELL - w), (0, 0)], mode="edge")
    pixels = padded.reshape(rows, CELL, cols, CELL, 3).transpose(0, 2, 1, 3, 4).reshape(rows, cols, -1, 3)
    fill = np.median(pixels, axis=2)
    ink = np.abs(_lum(pixels) - _lum(fill)[..., None]) > 40
    count = ink.sum(axis=2)
    colour = (pixels * ink[..., None]).sum(axis=2) / np.maximum(count, 1)[..., None]
    mask = ink.reshape(rows, cols, CELL, CELL).transpose(0, 2, 1, 3).reshape(rows * CELL, cols * CELL)
    return fill, count, colour, mask


def _runs(flags):
    """Start and end of every run of True in a 1-D array."""
    import numpy as np
    edges = np.diff(np.concatenate([[0], flags.astype(np.int8), [0]]))
    return list(zip(np.flatnonzero(edges == 1).tolist(), np.flatnonzero(edges == -1).tolist()))


def _resized(mask_mock, mask_build, shape):
    """Cells where a line of ink is clearly taller or shorter in the build: type or a control changed size.
    Different wording moves a line's height by a descender at most, so only a change of a quarter or more counts."""
    import numpy as np
    flags = np.zeros(shape, dtype=bool)
    block = 10 * CELL  # wide enough to hold a whole word or figure: single glyphs differ in height, lines do not
    for x0 in range(0, mask_mock.shape[1], block):
        theirs = _runs(mask_build[:, x0:x0 + block].any(axis=1))
        for top, bottom in _runs(mask_mock[:, x0:x0 + block].any(axis=1)):
            tall = bottom - top
            if not 12 <= tall <= 160:
                continue
            overlap, other = max(((min(bottom, b) - max(top, t), b - t) for t, b in theirs), default=(0, 0))
            if overlap > 0 and abs(tall - other) >= 5 and abs(tall - other) / max(tall, other) >= 0.26:
                flags[top // CELL:(bottom - 1) // CELL + 1, x0 // CELL:(x0 + block) // CELL] = True
    return flags


def _occupied(lum):
    """Cells that hold content: text, a border, an icon."""
    return _cells(_edges(lum)) > 0.02


def _near(grid, reach):
    import numpy as np
    padded = np.pad(grid, reach)
    rows, cols = grid.shape
    out = np.zeros_like(grid)
    for dy in range(2 * reach + 1):
        for dx in range(2 * reach + 1):
            out |= padded[dy:dy + rows, dx:dx + cols]
    return out


def shape_distance(one, two):
    """How differently two captures lay content out, 0 (same cells) to 1. Blind to colour and wording."""
    import numpy as np
    a, b = _occupied(_lum(one)), _occupied(_lum(two))
    rows, cols = max(len(a), len(b)), min(a.shape[1], b.shape[1])
    a, b = [np.pad(g[:, :cols], [(0, rows - len(g)), (0, 0)]) for g in (a, b)]
    return 1.0 - float((a & b).sum()) / max(1, int((a | b).sum()))


def _regions(flags):
    """Group flagged cells that touch (a one-cell gap still touches) into boxes."""
    rows, cols = len(flags), len(flags[0]) if len(flags) else 0
    seen = [[False] * cols for _ in range(rows)]
    found = []
    for r in range(rows):
        for c in range(cols):
            if not flags[r][c] or seen[r][c]:
                continue
            stack, members = [(r, c)], []
            seen[r][c] = True
            while stack:
                y, x = stack.pop()
                members.append((y, x))
                for ny in range(max(0, y - 2), min(rows, y + 3)):
                    for nx in range(max(0, x - 2), min(cols, x + 3)):
                        if flags[ny][nx] and not seen[ny][nx]:
                            seen[ny][nx] = True
                            stack.append((ny, nx))
            if len(members) >= 2:
                ys, xs = [m[0] for m in members], [m[1] for m in members]
                found.append({"cells": len(members), "x": min(xs) * CELL, "y": min(ys) * CELL,
                              "w": (max(xs) - min(xs) + 1) * CELL, "h": (max(ys) - min(ys) + 1) * CELL})
    return found


def drift(mock, build):
    """Compare a build with its mock. Returns the flagged share of the page, its regions, and where the build shifted.

    A region is anything the build got wrong that a person would call drift: a surface with the wrong fill,
    content out of place, ink of the wrong colour, a line of a different size, or spacing that moved what follows.
    """
    import numpy as np
    width = min(mock.shape[1], build.shape[1])
    mock, build = mock[:, :width], build[:, :width]
    offsets = _track(_profile(_lum(mock)), _profile(_lum(build)))
    # The build may run on past the end of the mock. Extend the mock with its last row (page background)
    # so whatever the build has down there is compared too.
    tail = build.shape[0] - (mock.shape[0] + int(offsets[-1]))
    mock_h = mock.shape[0]
    if tail > 0:
        mock = np.concatenate([mock, np.repeat(mock[-1:], tail, axis=0)])
        offsets = np.concatenate([offsets, np.full(tail, offsets[-1], dtype=offsets.dtype)])
    # Past the end of the build, compare against its last row: page background, usually.
    aligned = build[np.clip(np.arange(mock.shape[0]) + offsets, 0, build.shape[0] - 1)]

    there, here = _occupied(_lum(mock)), _occupied(_lum(aligned))
    fill_m, count_m, ink_m, mask_m = _surface(mock)
    fill_b, count_b, ink_b, mask_b = _surface(aligned)
    apart = lambda one, two: np.sqrt(((one - two) ** 2).sum(axis=2))
    # Wrong surface: the fill differs. Cells with text in both are skipped, since glyphs skew the median.
    flags = (apart(fill_m, fill_b) > FILL_T) & ~(there & here)
    # Out of place: content in one capture with nothing near it in the other. Different wording stays near.
    flags |= (there & ~_near(here, REACH)) | (here & ~_near(there, REACH))
    # Wrong ink: text or an icon in both, in a different colour.
    flags |= (count_m >= 6) & (count_b >= 6) & (apart(ink_m, ink_b) > INK_T)
    # Wrong size: a line of type or a control clearly taller or shorter.
    flags |= _resized(mask_m, mask_b, flags.shape)

    regions = _regions(flags.tolist())
    for region in regions:
        region["shift"] = int(offsets[min(region["y"], len(offsets) - 1)])
        region["why"] = "differs"
    shifts, previous = [], 0
    for y in np.flatnonzero(np.diff(offsets, prepend=0)):
        step = int(offsets[y]) - previous
        shifts.append({"y": int(y), "by": step})
        if abs(step) >= 2:  # spacing is drift: the gap above this line grew or shrank
            top = max(0, int(y) - 64)
            regions.append({"cells": 10 ** 6, "x": 0, "y": top, "w": width, "h": 176, "shift": previous,
                            "why": "spacing: from y=%d the build sits %dpx %s" % (y, abs(step), "lower" if step > 0 else "higher")})
        previous = int(offsets[y])
    return {"share": float(flags.mean()), "regions": sorted(regions, key=lambda r: (r["y"], r["x"])),
            "shifts": shifts, "tail": int(tail), "mock_h": int(mock_h), "build_h": int(build.shape[0])}


def _font(size):
    from PIL import ImageFont
    try:
        return ImageFont.load_default(size)
    except TypeError:
        return ImageFont.load_default()


def _pair(left, right, labels):
    """Two images side by side under a label strip."""
    from PIL import Image, ImageDraw
    gap, bar = 12, 30
    sheet = Image.new("RGB", (left.width + right.width + gap, max(left.height, right.height) + bar), (16, 18, 22))
    sheet.paste(left, (0, bar))
    sheet.paste(right, (left.width + gap, bar))
    draw = ImageDraw.Draw(sheet)
    draw.text((8, 5), labels[0], fill=(235, 238, 242), font=_font(18))
    draw.text((left.width + gap + 8, 5), labels[1], fill=(235, 238, 242), font=_font(18))
    return sheet


def write_proof(mock_path, build_path, result, out, name, limit=8):
    """An overview with numbered boxes, and a full-size crop pair for each of the largest regions."""
    from PIL import Image, ImageDraw
    mock, build = Image.open(mock_path).convert("RGB"), Image.open(build_path).convert("RGB")
    shown = sorted(result["regions"], key=lambda r: -r["cells"])[:limit]
    shown.sort(key=lambda r: (r["y"], r["x"]))
    for number, region in enumerate(shown, 1):
        region["tag"] = number

    scale = 640 / mock.width
    small = [im.resize((640, max(1, round(im.height * scale)))) for im in (mock, build)]
    for index, image in enumerate(small):
        draw = ImageDraw.Draw(image)
        for region in shown:
            top = region["y"] + (region["shift"] if index else 0)
            box = [round(v * scale) for v in (region["x"], top, region["x"] + region["w"], top + region["h"])]
            draw.rectangle(box, outline=(255, 59, 48), width=3)
            tag_top = box[1] - 24 if box[1] >= 24 else box[3]  # beside the box, never over what it marks
            draw.rectangle([box[0], tag_top, box[0] + 26, tag_top + 24], fill=(255, 59, 48))
            draw.text((box[0] + 6, tag_top + 2), str(region["tag"]), fill=(255, 255, 255), font=_font(18))
    overview = out / ("overview-%s.png" % name)
    _pair(small[0], small[1], ("APPROVED MOCK", "BUILD")).save(overview)

    halo = 32
    for region in shown:
        x0, x1 = max(0, region["x"] - halo), min(mock.width, region["x"] + region["w"] + halo)
        y0 = max(0, region["y"] - halo)
        y1 = min(y0 + 900, region["y"] + region["h"] + halo)
        left = mock.crop((x0, y0, x1, min(y1, mock.height)))
        top = min(max(0, y0 + region["shift"]), max(0, build.height - 1))
        right = build.crop((x0, top, min(x1, build.width), min(top + (y1 - y0), build.height)))
        region["crop"] = out / ("%s-%d.png" % (name, region["tag"]))
        _pair(left, right, ("#%d APPROVED MOCK" % region["tag"], "#%d BUILD" % region["tag"])).save(region["crop"])
    return overview, shown


# ---------------------------------------------------------------- commands

def cmd_shot(args):
    need_environment()
    root = repo_root()
    cap = capture_settings(args)
    out = Path(args.out) if args.out else ensure_scratch(root)
    outputs = {name: out / ("%s-%s.png" % (args.label, name)) for name, _, _ in cap["viewports"]}
    capture([(args.url, outputs)], cap)
    for path in outputs.values():
        print(path)


BOARD_CSS = """
:root{color-scheme:dark}
*{box-sizing:border-box}
body{margin:0;background:#0b0c0e;color:#eceef1;font:15px/1.45 system-ui,-apple-system,"Segoe UI",sans-serif}
header{position:sticky;top:0;z-index:2;display:flex;flex-wrap:wrap;gap:8px 20px;align-items:center;
  padding:12px 20px;background:#242830;border-bottom:1px solid #454c58}
h1{margin:0;font-size:17px;font-weight:650}
.ask{color:#c3c9d3}
.tabs{margin-left:auto;display:flex;gap:6px}
.tabs button{font:inherit;color:#eceef1;background:#0b0c0e;border:1px solid #454c58;border-radius:6px;padding:5px 12px;cursor:pointer}
.tabs button[aria-pressed=true]{background:#eceef1;color:#0b0c0e;border-color:#eceef1;font-weight:650}
.note{margin:16px 20px 0;padding:10px 14px;border:1px solid #d9a441;border-radius:8px;background:#2b2413;color:#f6dfae}
main{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:16px;padding:16px 20px 40px;align-items:start}
figure{margin:0;background:#242830;border:1px solid #454c58;border-radius:8px;overflow:hidden}
figcaption{display:flex;gap:12px;align-items:flex-start;padding:12px 14px;border-bottom:1px solid #454c58;min-height:76px}
.letter{flex:none;display:grid;place-items:center;width:34px;height:34px;border-radius:6px;background:#eceef1;color:#0b0c0e;
  font-size:19px;font-weight:750;text-transform:uppercase}
figure img{display:none;width:100%;cursor:zoom-in}
figure img.on{display:block}
figure.zoom{grid-column:1/-1}
figure.zoom img{width:auto;max-width:100%;margin:0 auto;cursor:zoom-out}
@media (max-width:900px){main{grid-template-columns:1fr}}
"""

BOARD_JS = """
const set = vp => {
  document.querySelectorAll('img[data-vp]').forEach(i => i.classList.toggle('on', i.dataset.vp === vp));
  document.querySelectorAll('.tabs button').forEach(b => b.setAttribute('aria-pressed', b.dataset.vp === vp));
};
document.querySelectorAll('.tabs button').forEach(b => b.onclick = () => set(b.dataset.vp));
document.querySelectorAll('figure img').forEach(i => i.onclick = () => i.closest('figure').classList.toggle('zoom'));
set(document.querySelector('.tabs button').dataset.vp);
"""


def write_board(path, screen, cap, variants, notes):
    names = [name for name, _, _ in cap["viewports"]]
    tabs = "".join('<button data-vp="%s">%s %d</button>' % (n, html.escape(n), w) for n, w, _ in cap["viewports"])
    figures = []
    for letter in VARIANTS:
        images = "".join(
            '<img data-vp="%s" alt="variant %s, %s" src="data:image/png;base64,%s">'
            % (n, letter, n, base64.b64encode(Path(variants[letter]["shots"][n]).read_bytes()).decode("ascii"))
            for n in names)
        figures.append('<figure><figcaption><span class="letter">%s</span><span>%s</span></figcaption>%s</figure>'
                       % (letter, html.escape(variants[letter]["tradeoff"]), images))
    note = "".join('<p class="note">%s</p>' % html.escape(n) for n in notes)
    path.write_text(
        '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
        "<title>Halfhull: %s</title><style>%s</style>"
        '<header><h1>%s</h1><span class="ask">Pick one: reply a, b or c. Click a mock to see it full size.</span>'
        '<div class="tabs">%s</div></header>%s<main>%s</main><script>%s</script></html>'
        % (html.escape(screen), BOARD_CSS, html.escape(screen), tabs, note, "".join(figures), BOARD_JS),
        encoding="utf-8")


def cmd_board(args):
    need_environment()
    root = repo_root()
    if "{v}" not in args.url:
        die('the URL needs {v} where the variant letter goes, e.g. "http://localhost:5173/mockups/%s/{v}"' % args.screen)
    tradeoffs = {}
    for item in args.tradeoff or []:
        letter, _, text = item.partition("=")
        if letter not in VARIANTS or not text.strip():
            die('--tradeoff looks like  a="one line on what this variant gains and what it gives up"')
        tradeoffs[letter] = text.strip()
    missing = [v for v in VARIANTS if v not in tradeoffs]
    if missing:
        die("every variant needs its one-line tradeoff. Missing: --tradeoff %s=..." % ", ".join(missing))

    cap = capture_settings(args)
    folder = ensure_scratch(root) / args.screen
    variants = {}
    for letter in VARIANTS:
        shots = {name: folder / ("%s-%s.png" % (letter, name)) for name, _, _ in cap["viewports"]}
        variants[letter] = {"url": args.url.replace("{v}", letter), "tradeoff": tradeoffs[letter], "shots": shots}
    capture([(v["url"], v["shots"]) for v in variants.values()], cap)

    # Three variants must be three shapes. A recolour or new copy on the same layout is one shape twice.
    notes, first = [], cap["viewports"][0][0]
    images = {letter: _load(variants[letter]["shots"][first]) for letter in VARIANTS}
    for one, two in (("a", "b"), ("a", "c"), ("b", "c")):
        distance = shape_distance(images[one], images[two])
        same = distance < SAME_SHAPE
        print("shape      %s vs %s  layout distance %.2f%s" % (one, two, distance, "  SAME SHAPE" if same else ""))
        if same:
            notes.append("Variants %s and %s share one layout (distance %.2f, where 0 is identical). "
                         "A recolour or new copy is not a different variant." % (one, two, distance))

    board = folder / "board.html"
    write_board(board, args.screen, cap, variants, notes)
    state = load_state(root)
    state["screens"][args.screen] = {
        "status": "pending", "board": rel(root, board), "created": now(), "capture": cap,
        "variants": {k: {"url": v["url"], "tradeoff": v["tradeoff"],
                         "shots": {n: rel(root, p) for n, p in v["shots"].items()}} for k, v in variants.items()},
    }
    save_state(root, state)
    print("board      %s" % board)
    if notes:
        print("REPLACE    a variant before showing the board: %s" % " ".join(notes))
    print("next       Show the user the board and the three tradeoffs, then stop and wait for their pick.\n"
          "           Production UI files are locked until they choose. Edits under mockups/ stay open.")


def cmd_approve(args):
    root = repo_root()
    state = load_state(root)
    entry = state["screens"].get(args.screen)
    if not entry or "variants" not in entry:
        die("no board for %s in this checkout. Run board first; the user approves what the board showed." % args.screen)
    picked = entry["variants"][args.variant]
    target = spec_dir(root, args.screen)
    target.mkdir(parents=True, exist_ok=True)
    for name, source in picked["shots"].items():
        if not (root / source).is_file():
            die("capture missing: %s. Run board again." % source)
        shutil.copyfile(root / source, target / ("approved-%s.png" % name))
    capture_used = dict(entry["capture"])
    capture_used["state"] = bool(capture_used.get("state"))  # the path holds cookies and is local; record only that one was used
    write_json(target / "spec.json", {
        "screen": args.screen, "variant": args.variant, "url": picked["url"], "tradeoff": picked["tradeoff"],
        "rejected": {k: v["tradeoff"] for k, v in entry["variants"].items() if k != args.variant},
        "capture": capture_used, "approved": now(),
    })
    entry.update(status="approved", variant=args.variant, runs=0, fixes=0, last=None)
    save_state(root, state)
    print("approved   %s variant %s -> %s/" % (args.screen, args.variant, rel(root, target)))
    print("next       Commit %s/. Build only this variant in production files.\n"
          "           If the user said why they passed on the others, add one general rule to the ban list in DESIGN.md."
          % rel(root, target))


def next_run(entry, digest):
    """Number this verify and count fix passes. A fix pass is a changed build after a run that found drift,
    so reading the same build twice costs nothing. Returns (run number, whether the build changed)."""
    last = entry.get("last") or {}
    if last.get("digest") == digest:
        return int(entry.get("runs", 1)), False
    entry["runs"] = int(entry.get("runs", 0)) + 1
    if last.get("drift"):
        entry["fixes"] = int(entry.get("fixes", 0)) + 1
    return entry["runs"], True


def cmd_verify(args):
    need_environment()
    root = repo_root()
    spec = load_spec(root, args.screen)
    if not spec:
        die("no approved spec at %s/spec.json. The user picks a variant first (board, then approve)." % rel(root, spec_dir(root, args.screen)))
    state = load_state(root)
    entry = state["screens"].setdefault(args.screen, {"status": "approved", "variant": spec["variant"], "runs": 0})
    if entry.get("status") == "pending":
        die("%s has a newer board waiting for the user's pick. Approve or drop it first." % args.screen)

    cap = dict(spec["capture"])
    cap["state"] = args.state or os.environ.get("HALFHULL_STATE") or None
    if spec["capture"].get("state") and not cap["state"]:
        die("the mock was captured signed in. Pass --state or set HALFHULL_STATE so the build is too.")
    fresh = ensure_scratch(root) / args.screen / "capture"
    shutil.rmtree(fresh, ignore_errors=True)
    shots = {name: fresh / ("build-%s.png" % name) for name, _, _ in cap["viewports"]}
    capture([(args.url, shots)], cap)
    digest = hashlib.sha256(b"".join(path.read_bytes() for path in shots.values())).hexdigest()
    run, changed = next_run(entry, digest)
    out = scratch(root) / args.screen / ("run-%d" % run)
    shutil.rmtree(out, ignore_errors=True)
    fresh.rename(out)
    builds = {name: out / path.name for name, path in shots.items()}
    if not changed:
        print("unchanged  the build is the same as at the last verify, so this run is not counted")

    worst = 0
    for name, width, _ in cap["viewports"]:
        approved = spec_dir(root, args.screen) / ("approved-%s.png" % name)
        result = drift(_load(approved), _load(builds[name]))
        overview, shown = write_proof(approved, builds[name], result, out, name)
        worst = max(worst, len(result["regions"]))
        print("\n%s  mock %dx%d  build %dx%d" % (name, width, result["mock_h"], width, result["build_h"]))
        if result["tail"] > 0:
            print("  tail     the build runs %dpx past the end of the mock; that stretch is compared too" % result["tail"])
        for region in shown:
            print("  #%d  x=%d y=%d w=%d h=%d  %s  %s" % (region["tag"], region["x"], region["y"], region["w"], region["h"],
                                                       region["why"], region["crop"]))
        hidden = len(result["regions"]) - len(shown)
        print("  drift    %.1f%% of the page in %d region%s%s" % (
            result["share"] * 100, len(result["regions"]), "" if len(result["regions"]) == 1 else "s",
            " (%d small ones not cropped)" % hidden if hidden > 0 else ""))
        print("  overview %s" % overview)

    entry["last"] = {"digest": digest, "drift": bool(worst)}
    save_state(root, state)
    fixes_used = int(entry.get("fixes", 0))
    print()
    if not worst:
        print("verdict    no drift found. The measure is blind to states you did not open, hover and focus, type size\n"
              "           changes under a quarter, and feel: show the user.")
    elif fixes_used < MAX_FIX_PASSES:
        print("verdict    drift found. Open each crop: mock on the left, build on the right. Fix real drift in\n"
              "           layout, grouping, spacing, colour and size; leave different copy and font rendering alone.\n"
              "           Fix pass %d of %d may follow, then verify again." % (fixes_used + 1, MAX_FIX_PASSES))
    else:
        print("verdict    drift remains and both fix passes are used. Stop fixing. Report what still differs,\n"
              "           with the crops, and let the user make the call.")
    sys.exit(1 if worst else 0)


def cmd_accept(args):
    root = repo_root()
    state = load_state(root)
    if state["screens"].pop(args.screen, None) is None and not load_spec(root, args.screen):
        die("nothing recorded for %s" % args.screen)
    save_state(root, state)
    print("accepted   %s. Delete the /mockups/%s/ route and its files now. docs/halfhull/%s/ stays as the record."
          % (args.screen, args.screen, args.screen))


def cmd_drop(args):
    root = repo_root()
    state = load_state(root)
    if state["screens"].pop(args.screen, None) is None:
        die("no open gate for %s" % args.screen)
    save_state(root, state)
    print("dropped    %s. Delete its mock route and files if the user is done with them." % args.screen)


def cmd_status(args):
    root = repo_root()
    state = load_state(root)
    names = set(state["screens"])
    folder = root / "docs" / "halfhull"
    if folder.is_dir():
        names |= {p.parent.name for p in folder.glob("*/spec.json")}
    if not names:
        print("no screens yet. Start with: halfhull.py board SCREEN \"http://localhost:PORT/mockups/SCREEN/{v}\" --tradeoff a=... b=... c=...")
        return
    for name in sorted(names):
        entry, spec = state["screens"].get(name), load_spec(root, name)
        if entry and entry.get("status") == "pending":
            print("%-20s WAITING FOR PICK   board %s" % (name, entry.get("board")))
        elif entry:
            print("%-20s BUILDING variant %s   fix passes used %d of %d"
                  % (name, entry.get("variant"), entry.get("fixes", 0), MAX_FIX_PASSES))
        else:
            print("%-20s ACCEPTED variant %s   approved %s" % (name, spec.get("variant"), spec.get("approved")))


def cmd_init(args):
    # The gate's state lives at the git root, so the setup goes there too, wherever this was run from.
    root = repo_root()
    if root != Path.cwd().resolve():
        print("note     setting up at the repository root %s" % root)
    ensure_scratch(root)
    if (root / "DESIGN.md").exists():
        print("kept     DESIGN.md (already exists)")
    else:
        shutil.copyfile(SKILL / "assets" / "DESIGN.md", root / "DESIGN.md")
        print("created  DESIGN.md. The owner corrects the Direction lines before the first run.")

    ignore = root / ".gitignore"
    text = ignore.read_text(encoding="utf-8") if ignore.exists() else ""
    if ".halfhull/" in text.splitlines():
        print("kept     .gitignore entry .halfhull/")
    else:
        ignore.write_text(text + ("" if not text or text.endswith("\n") else "\n") + ".halfhull/\n", encoding="utf-8")
        print("added    .gitignore entry .halfhull/")

    for name in ("AGENTS.md", "CLAUDE.md"):
        path = root / name
        text = path.read_text(encoding="utf-8") if path.exists() else ""
        if "halfhull skill" in text:
            print("kept     %s pointer" % name)
        else:
            gap = "" if not text else ("\n" if text.endswith("\n") else "\n\n")
            path.write_text(text + gap + POINTER + "\n", encoding="utf-8")
            print("added    %s pointer" % name)

    wanted = {"type": "command", "command": HOOK, "timeout": 5}
    for where, matcher in ((root / ".claude" / "settings.json", "Edit|Write|MultiEdit|NotebookEdit|Bash"),
                           (root / ".codex" / "hooks.json", "apply_patch|Edit|Write|Bash")):
        try:
            settings = json.loads(where.read_text(encoding="utf-8")) if where.exists() else {}
            groups = settings.setdefault("hooks", {}).setdefault("PreToolUse", [])
            ours = [g for g in groups if any("halfhull.py" in h.get("command", "") for h in g.get("hooks", []))]
            if ours and ours[0].get("matcher") == matcher and ours[0].get("hooks") == [wanted]:
                print("kept     %s edit guard" % rel(root, where))
                continue
            if ours:  # an older registration: bring it up to date in place
                ours[0].update(matcher=matcher, hooks=[wanted])
            else:
                groups.append({"matcher": matcher, "hooks": [wanted]})
        except (OSError, ValueError, AttributeError, TypeError):
            print("skipped  %s (could not read it as settings; add the guard by hand)" % rel(root, where))
            continue
        write_json(where, settings)
        print("%s  %s edit guard" % ("updated" if ours else "added  ", rel(root, where)))

    print("browser  once per machine: uvx playwright@1.58.0 install chromium   (Linux server, as root: add --with-deps)")


# ---------------------------------------------------------------- edit guard (agent hook)

READ_ONLY = {"cat", "head", "tail", "less", "more", "bat", "grep", "egrep", "rg", "ag", "ls", "tree", "wc", "diff", "cmp",
             "file", "stat", "du", "open", "echo", "printf", "cd", "pwd", "test", "[", "which", "type", "curl", "wget",
             "jq", "sort", "uniq", "cut", "tr", "nl", "realpath", "basename", "dirname", "md5", "shasum", "true"}
GIT_READ_ONLY = {"diff", "log", "show", "status", "blame", "grep", "ls-files", "rev-parse", "branch", "fetch", "add",
                 "commit", "push", "remote", "describe", "tag"}
UI_PATH = re.compile(r"[\w./~@+-]+\.(?:%s)\b" % "|".join(sorted(e[1:] for e in UI_EXT)))


def _segment_writes(words):
    """Files one simple command may write. A redirect target always counts. Beyond that the rule is deliberately
    blunt: a command that is not plainly read-only and names a file is treated as writing it. cp, mv,
    git checkout, sed -i and a python one-liner all change files, and listing every such tool is a losing game."""
    targets, rest, skip = [], [], False
    for index, word in enumerate(words):
        if skip:
            skip = False
        elif word in (">", ">>", ">|", "&>", "&>>"):
            targets += words[index + 1:index + 2]
            skip = True
        elif not (word and set(word) <= set("<>&()")):
            rest.append(word)
    while rest and (re.fullmatch(r"\w+=.*", rest[0]) or rest[0] in ("sudo", "time", "env", "command", "nohup", "exec")):
        rest.pop(0)
    if not rest:
        return targets
    name, args = os.path.basename(rest[0]), rest[1:]
    if name == "git":
        read_only = next((a for a in args if not a.startswith("-")), "") in GIT_READ_ONLY
    elif name == "sed":
        read_only = not any(a.startswith("--in-place") or re.fullmatch(r"-[A-Za-z]*i.*", a) for a in args)
    elif name == "find":
        read_only = not any(a in ("-delete", "-exec", "-execdir", "-ok") for a in args)
    else:
        read_only = name in READ_ONLY
    plain = [a for a in args if not a.startswith("-") and "://" not in a]
    if name in ("cp", "rsync", "install", "ln") and len(plain) >= 2:
        # Only the destination is written. Copying a production file into mockups/ is how a mock starts.
        sources, dest = plain[:-1], plain[-1]
        targets += [dest] if Path(dest).suffix else [os.path.join(dest, os.path.basename(src)) for src in sources]
    elif not read_only:
        for arg in args:
            if "://" not in arg:
                targets += [arg] + UI_PATH.findall(arg)
    return targets


def shell_writes(command):
    """Files a shell command may write. Heredoc bodies are skipped: the HTML inside one is content, not a command."""
    paths, until = [], None
    for line in command.splitlines():
        if until is not None:
            if line.strip() == until:
                until = None
            continue
        heredoc = re.search(r"<<-?\s*[\"']?(\w+)[\"']?", line)
        if heredoc:
            until, line = heredoc.group(1), line.replace(heredoc.group(0), " ")
        try:
            lexer = shlex.shlex(line, posix=True, punctuation_chars=True)
            lexer.whitespace_split = True
            words = list(lexer)
        except ValueError:  # an unclosed quote: a string that runs over several lines
            words = line.split()
        segment = []
        for word in words + [";"]:
            if word and set(word) <= set(";|&") and word not in ("&>", "&>>"):
                paths += _segment_writes(segment)
                segment = []
            else:
                segment.append(word)
    return paths


def edited_paths(event):
    tool_input = event.get("tool_input")
    command = tool_input.get("command") if isinstance(tool_input, dict) else None
    if isinstance(command, list):
        command = " ".join(str(part) for part in command)
    if isinstance(command, str) and "*** Begin Patch" not in command:
        return shell_writes(command)
    paths = []
    if isinstance(tool_input, dict):
        paths += [tool_input[k] for k in ("file_path", "path", "notebook_path") if isinstance(tool_input.get(k), str)]
    paths += re.findall(r"\*\*\* (?:Add|Update|Delete) File: ([^\n\\\"]+)", json.dumps(tool_input))
    return paths


def is_ui(relative):
    globs = [g.strip() for g in os.environ.get("HALFHULL_UI", "").split(",") if g.strip()]
    if globs:
        return any(fnmatch.fnmatch(relative, g) for g in globs)
    return Path(relative).suffix.lower() in UI_EXT


def guard(event):
    """Decide one edit. Returns ("deny", reason), ("nudge", text) or None."""
    here = Path(event.get("cwd") or os.getcwd())
    root = repo_root(here)
    scratch_at = rel(root, scratch(root))
    targets = []
    for raw in edited_paths(event):
        path = Path(os.path.expanduser(raw))
        relative = rel(root, path if path.is_absolute() else here / path)
        if os.path.isabs(relative) or relative == scratch_at or relative.startswith(scratch_at + os.sep):
            continue  # outside this repository, or the skill's own scratch folder
        if any("mockup" in part.lower() for part in Path(relative).parts[:-1]):
            continue  # a mock: it lives in a folder named for it
        if is_ui(relative):
            targets.append(relative)
    if not targets:
        return None
    state = load_state(root)
    waiting = sorted(n for n, e in state["screens"].items() if e.get("status") == "pending")
    if waiting:
        name = waiting[0]
        return ("deny",
                "Halfhull: \"%s\" is waiting for the user's pick (board: %s), so %s is locked. "
                "Until they choose, edit only files under mockups/. When they pick: halfhull.py approve %s <a|b|c>. "
                "If they tell you to abandon the mock: halfhull.py drop %s. If they asked for this edit and it has "
                "nothing to do with that screen, tell them the gate is open and ask whether to drop it."
                % (name, state["screens"][name].get("board"), targets[0], name, name))
    if any(e.get("status") == "approved" for e in state["screens"].values()):
        return None  # building an approved variant
    session = re.sub(r"[^A-Za-z0-9_-]", "", str(event.get("session_id") or "")) or "unknown"
    marker = ensure_scratch(root) / "sessions" / session
    if marker.exists():
        return None
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.write_text(now(), encoding="utf-8")
    return ("nudge",
            "Halfhull: this repository mocks UI changes before building them. If what you are doing is bigger than "
            "one component (a new screen, a redesign, a restyle, a rearrangement, \"more cohesive\"), stop before this "
            "edit and follow the halfhull skill: three mock variants, the user's pick, then the build. "
            "A tweak to one component carries on.")


def cmd_guard(args):
    # A guard that crashes must never block work: any failure lets the edit through.
    try:
        event = json.load(sys.stdin)
        verdict = guard(event)
    except Exception:
        return
    if not verdict:
        return
    name = event.get("hook_event_name") or "PreToolUse"
    if verdict[0] == "deny":
        print(json.dumps({"hookSpecificOutput": {"hookEventName": name, "permissionDecision": "deny",
                                                 "permissionDecisionReason": verdict[1]}}))
    else:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": name, "additionalContext": verdict[1]}}))


# ---------------------------------------------------------------- command line

def main():
    parser = argparse.ArgumentParser(prog="halfhull.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)

    def capture_options(p):
        p.add_argument("--viewports", help='name:WxH pairs, default "desktop:1440x900 tablet:1366x1024"')
        p.add_argument("--state", help="Playwright storage-state JSON for screens behind a login")
        p.add_argument("--wait-for", help="CSS selector that must appear before the capture")
        p.add_argument("--settle-ms", type=int, help="longest wait for the network to go quiet, default 5000")

    p = sub.add_parser("init", help="prepare this repository; safe to run again")
    p.set_defaults(run=cmd_init)

    p = sub.add_parser("board", help="capture variants a, b, c and write the page the user picks from")
    p.add_argument("screen", type=screen_name)
    p.add_argument("url", help='mock URL with {v} for the variant letter, e.g. "http://localhost:5173/mockups/inbox/{v}"')
    p.add_argument("--tradeoff", action="append", metavar="LETTER=TEXT", help="one line per variant; give it three times")
    capture_options(p)
    p.set_defaults(run=cmd_board)

    p = sub.add_parser("approve", help="record the variant the user picked as the spec")
    p.add_argument("screen", type=screen_name)
    p.add_argument("variant", choices=VARIANTS)
    p.set_defaults(run=cmd_approve)

    p = sub.add_parser("verify", help="capture the build like the mock and report the drift; exit 1 when there is any")
    p.add_argument("screen", type=screen_name)
    p.add_argument("url", help="URL of the built screen")
    p.add_argument("--state", help="Playwright storage-state JSON, when the mock was captured signed in")
    p.set_defaults(run=cmd_verify)

    for name, run, text in (("accept", cmd_accept, "the user accepted the build"), ("drop", cmd_drop, "the user abandoned the mock")):
        p = sub.add_parser(name, help=text)
        p.add_argument("screen", type=screen_name)
        p.set_defaults(run=run)

    p = sub.add_parser("status", help="where every screen stands")
    p.set_defaults(run=cmd_status)

    p = sub.add_parser("shot", help="plain full-page captures of one URL")
    p.add_argument("url")
    p.add_argument("label")
    p.add_argument("--out", help="output folder, default .halfhull")
    capture_options(p)
    p.set_defaults(run=cmd_shot)

    p = sub.add_parser("guard", help="edit guard for agent hooks; reads the hook event on stdin")
    p.set_defaults(run=cmd_guard)

    args = parser.parse_args()
    args.run(args)


if __name__ == "__main__":
    main()
