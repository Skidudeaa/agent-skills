#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["pillow", "numpy", "scipy", "playwright==1.58.0"]
# ///
"""eye: a UI vision specialist any coding agent can shell out to.

Live pages: the DOM says where, rendered pixels say what is true, numbered tags tie them together.
  check    open a page, audit one area, write a tagged crop, print a table. Exit 1 on any FAIL.
  gate     definition of done. Blocks when UI files changed unchecked or a check still fails.

Screenshots (web, SwiftUI, macOS):
  measure  code reads the pixels: spacing, alignment, padding, palette, contrast, diffs. Free.
  review   measure, then GPT-6.1 Terra and Gemini 4 Argon look at zoomed crops.
  ab       each model judges A/B in both orders. Order-dependent answers count as no signal.

  eye.py check   http://localhost:3000/dashboard --focus ".filter-bar"
  eye.py gate
  eye.py measure shot.png --ref design.png --tokens tokens.json --scale 2
  eye.py review  shot.png --ref design.png --brief "dense, warm, quiet" --scale 2
  eye.py ab      a.png b.png --brief "which reads calmer at a glance"

Env: OPENAI_API_KEY, GEMINI_API_KEY. Swap models with EYE_OPENAI_MODEL, EYE_GEMINI_MODEL.
Run it as ./eye.py (uv builds the pinned environment once), so a directory's pyenv pin or a
system Python that refuses pip cannot break it. python3 eye.py works when the deps are present.
"""
import argparse
import base64
import collections
import fnmatch
import hashlib
import html
import http.server
import io
import json
import math
import os
import pathlib
import re
import shutil
import signal as os_signal  # scipy's signal module is imported below under the bare name
import subprocess
import sys
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

try:
    import numpy as np
    from PIL import Image, ImageDraw, ImageFont
    from scipy import ndimage, signal
    MISSING = None
except ImportError as err:
    # gate is stdlib-only: a missing pixel library must not turn a Stop hook into a permanent block.
    MISSING = err

OPENAI_MODEL = os.environ.get("EYE_OPENAI_MODEL", "gpt-6.1-terra")
GEMINI_MODEL = os.environ.get("EYE_GEMINI_MODEL", "gemini-4-argon")
OPENAI_BASE = os.environ.get("EYE_OPENAI_BASE", "https://api.openai.com")
GEMINI_BASE = os.environ.get("EYE_GEMINI_BASE", "https://generativelanguage.googleapis.com")
TIMEOUT = 900  # Google recommends at least 15 minutes for Argon.
MAX_CROPS = 8
MAX_PATCHES = 28000  # OpenAI rejects images above 30,000 32px patches.
CATEGORIES = ["spacing", "alignment", "color", "type", "hierarchy", "density",
              "contrast", "overflow", "clipping", "missing", "other"]

FINDINGS_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["findings", "verdict"],
    "properties": {
        "verdict": {"type": "string"},
        "findings": {"type": "array", "items": {
            "type": "object",
            "additionalProperties": False,
            "required": ["region", "category", "severity", "what", "fix"],
            "properties": {
                "region": {"type": "string"},
                "category": {"type": "string", "enum": CATEGORIES},
                "severity": {"type": "string", "enum": ["high", "med", "low"]},
                "what": {"type": "string"},
                "fix": {"type": "string"},
            },
        }},
    },
}
AB_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["winner", "why"],
    "properties": {"winner": {"type": "integer", "enum": [1, 2]}, "why": {"type": "string"}},
}


# ---------------------------------------------------------------- pixels
def load(path):
    img = Image.open(path)
    if img.mode in ("RGBA", "LA", "P"):
        rgba = img.convert("RGBA")
        canvas = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
        img = Image.alpha_composite(canvas, rgba)
    return img.convert("RGB")


def to_hex(rgb):
    return "#%02x%02x%02x" % tuple(int(c) for c in rgb)


def from_hex(value):
    value = value.lstrip("#")
    if len(value) == 3:
        value = "".join(c * 2 for c in value)
    return tuple(int(value[i:i + 2], 16) for i in (0, 2, 4))


def luminance(rgb):
    def channel(c):
        c /= 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (channel(c) for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast_ratio(a, b):
    hi, lo = sorted((luminance(a), luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def lab(rgb):
    def f(c):
        c /= 255
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (f(c) for c in rgb)
    x = (0.4124 * r + 0.3576 * g + 0.1805 * b) / 0.95047
    y = 0.2126 * r + 0.7152 * g + 0.0722 * b
    z = (0.0193 * r + 0.1192 * g + 0.9505 * b) / 1.08883
    def g2(t):
        return t ** (1 / 3) if t > 0.008856 else 7.787 * t + 16 / 116
    fx, fy, fz = g2(x), g2(y), g2(z)
    return 116 * fy - 16, 500 * (fx - fy), 200 * (fy - fz)


def delta_e(a, b):
    return math.dist(lab(a), lab(b))


def colors(arr, min_share=0.003, merge=8):
    """Dominant exact colors, with near-identical shades merged into the commoner one."""
    if arr.size == 0:
        return []
    packed = (arr[..., 0].astype(np.uint32) << 16) | (arr[..., 1].astype(np.uint32) << 8) | arr[..., 2]
    values, counts = np.unique(packed, return_counts=True)
    order = np.argsort(-counts)[:64]
    total = packed.size
    kept = []
    for i in order:
        v = int(values[i])
        rgb = ((v >> 16) & 255, (v >> 8) & 255, v & 255)
        for item in kept:
            if math.dist(item["rgb"], rgb) <= merge:
                item["count"] += int(counts[i])
                break
        else:
            kept.append({"rgb": rgb, "count": int(counts[i])})
    kept = [k for k in kept if k["count"] / total >= min_share]
    kept.sort(key=lambda k: -k["count"])
    return [{"hex": to_hex(k["rgb"]), "rgb": k["rgb"], "pct": round(100 * k["count"] / total, 2)} for k in kept]


def box_contrast(arr):
    """Background is the commonest color; foreground is the strongest-contrast color present.
    Reads the middle of the box, so a solid icon and its corners do not count as text."""
    h, w = arr.shape[:2]
    found = colors(arr[h // 6:h - h // 6, w // 12:w - w // 12], min_share=0.004)
    if len(found) < 2:
        return None
    bg = found[0]
    fg = max(found[1:], key=lambda c: contrast_ratio(c["rgb"], bg["rgb"]))
    return {"bg": bg["hex"], "fg": fg["hex"], "ratio": round(contrast_ratio(fg["rgb"], bg["rgb"]), 2)}


# ---------------------------------------------------------------- layout from pixels
def find_blocks(arr, offset=(0, 0), depth=0, max_depth=2, scale=1):
    """Recursive box finder. A panel is a filled or outlined surface; anything else is ink."""
    h, w = arr.shape[:2]
    if h < 12 or w < 12:
        return []
    border = np.concatenate([arr[0], arr[-1], arr[:, 0], arr[:, -1]])
    packed = (border[:, 0].astype(np.uint32) << 16) | (border[:, 1].astype(np.uint32) << 8) | border[:, 2]
    values, counts = np.unique(packed, return_counts=True)
    v = int(values[np.argmax(counts)])
    bg = np.array([(v >> 16) & 255, (v >> 8) & 255, v & 255])
    mask = np.abs(arr.astype(np.int16) - bg).max(axis=2) > 3  # Low enough for near-black surfaces.
    grow = max(3, int(3 * scale)) if depth == 0 else max(4, int(4 * scale))
    labels, _ = ndimage.label(ndimage.binary_dilation(mask, structure=np.ones((grow * 2 + 1, grow * 2 + 1))))
    blocks = []
    for index, slc in enumerate(ndimage.find_objects(labels), start=1):
        inner = (labels[slc] == index) & mask[slc]
        ys, xs = np.where(inner)
        if len(xs) == 0:
            continue
        y0, y1 = slc[0].start + int(ys.min()), slc[0].start + int(ys.max()) + 1
        x0, x1 = slc[1].start + int(xs.min()), slc[1].start + int(xs.max()) + 1
        bw, bh = x1 - x0, y1 - y0
        if bw * bh < 36 * scale * scale:
            continue
        # Rounded corners of the parent surface show up as specks touching two crop edges.
        touches_x, touches_y = x0 <= 1 or x1 >= w - 1, y0 <= 1 or y1 >= h - 1
        if depth and touches_x and touches_y and bw < 40 * scale and bh < 40 * scale:
            continue
        tight = mask[y0:y1, x0:x1]
        edges = min(tight[0].mean(), tight[-1].mean(), tight[:, 0].mean(), tight[:, -1].mean())
        panel = bool(bw >= 24 * scale and bh >= 16 * scale and (tight.mean() >= 0.6 or edges >= 0.8))
        if not panel and np.abs(arr[y0:y1, x0:x1].astype(np.int16) - bg).max() < 24:
            continue  # Too faint to read: shadow falloff, not content.
        block = {"x": x0 + offset[0], "y": y0 + offset[1], "w": bw, "h": bh, "panel": panel, "children": []}
        if depth < max_depth and panel and bw > 40 * scale and bh > 40 * scale:
            inset = max(2, int(3 * scale))  # Clears the panel's own border.
            block["inset"] = inset
            block["children"] = find_blocks(arr[y0 + inset:y1 - inset, x0 + inset:x1 - inset],
                                            (block["x"] + inset, block["y"] + inset), depth + 1,
                                            max_depth, scale)
        blocks.append(block)
    return blocks


def box(b):
    return [b["x"], b["y"], b["w"], b["h"]]


def near_misses(panels, tolerance, pt, floor=0):
    """Surface edges that almost line up are drift. Exact or distant edges are intent.
    Text is excluded: glyph side bearings move ink by a pixel or two with no layout change.
    floor: smallest offset that counts. DOM boxes are fractional, and subpixel rounding is not visible."""
    issues = []
    for edge, read in (("left", lambda b: b["x"]), ("right", lambda b: b["x"] + b["w"]),
                       ("top", lambda b: b["y"]), ("bottom", lambda b: b["y"] + b["h"])):
        ordered = sorted(((read(b), i) for i, b in enumerate(panels)))
        for (first, i), (second, j) in zip(ordered, ordered[1:]):
            if 0 < second - first <= tolerance and second - first >= floor:
                issues.append({"edge": edge, "off_pt": pt(second - first),
                               "a": box(panels[i]), "b": box(panels[j])})
    return issues


def twin_groups(panels, scale):
    """Panels of one size are one repeated component, so they must agree with each other."""
    groups = collections.defaultdict(list)
    for b in panels:
        groups[(round(b["w"] / (4 * scale)), round(b["h"] / (4 * scale)))].append(b)
    return [g for g in groups.values() if len(g) >= 2]


def uneven_gaps(group, scale, pt):
    found = []
    for axis, start, size, cross, cross_size in (("h", "x", "w", "y", "h"), ("v", "y", "h", "x", "w")):
        lines = collections.defaultdict(list)
        for b in group:
            lines[round(b[cross] / (b[cross_size] * 0.5))].append(b)
        for line in lines.values():
            line.sort(key=lambda b: b[start])
            sizes = [b[start] - a[start] - a[size] for a, b in zip(line, line[1:])]
            if len(sizes) >= 2 and len(set(sizes)) > 1 and max(sizes) - min(sizes) <= 16 * scale:
                found.append({"axis": axis, "gaps_pt": [pt(g) for g in sizes], "boxes": [box(b) for b in line]})
    return found


def padding_of(b):
    kids = b["children"]
    return {"left": min(k["x"] for k in kids) - b["x"],
            "top": min(k["y"] for k in kids) - b["y"],
            "right": b["x"] + b["w"] - max(k["x"] + k["w"] for k in kids),
            "bottom": b["y"] + b["h"] - max(k["y"] + k["h"] for k in kids)}


def clipped_ink(b, scale, pt):
    """Ink flush against one edge of a padded surface is the signature of overflow or truncation."""
    rows = []
    limit = b.get("inset", 0) + scale
    roomy = 8 * scale
    for k in b["children"]:
        if k["panel"]:
            continue
        gaps_h = (k["x"] - b["x"], b["x"] + b["w"] - k["x"] - k["w"])
        gaps_v = (k["y"] - b["y"], b["y"] + b["h"] - k["y"] - k["h"])
        for side, near, far in (("right", gaps_h[1], gaps_h[0]), ("bottom", gaps_v[1], gaps_v[0])):
            if near <= limit and far >= roomy:
                rows.append({"side": side, "ink": box(k), "panel": box(b), "gap_pt": pt(near)})
    return rows


def analyze_layout(blocks, scale):
    pt = lambda v: round(v / scale, 1)
    report = {"near_misses": [], "uneven_gaps": [], "padding_drift": [], "clipped_ink": []}

    def walk(siblings):
        panels = [b for b in siblings if b["panel"]]
        report["near_misses"].extend(near_misses(panels, max(3, int(3 * scale)), pt))
        for group in twin_groups(panels, scale):
            report["uneven_gaps"].extend(uneven_gaps(group, scale, pt))
            pads = [(b, padding_of(b)) for b in group if b["children"]]
            if len(pads) >= 2:
                # Bottom and right depend on content length, so only top and left are compared.
                for side in ("left", "top"):
                    usual = collections.Counter(p[side] for _, p in pads).most_common(1)[0][0]
                    for b, pad in pads:
                        if abs(pad[side] - usual) > 2 * scale:  # Side bearings cover the rest.
                            report["padding_drift"].append({"box": box(b), "side": side, "pt": pt(pad[side]),
                                                            "siblings_pt": pt(usual)})
        for b in panels:
            report["clipped_ink"].extend(clipped_ink(b, scale, pt))
            walk(b["children"])

    walk(blocks)
    return report


# ---------------------------------------------------------------- diff against a reference
def fit_reference(ref, shot, notes):
    if ref.size == shot.size:
        return ref
    ratio = (ref.width / ref.height) / (shot.width / shot.height)
    if abs(ratio - 1) < 0.01:
        notes.append(f"reference {ref.size} rescaled to {shot.size}, so sub-pixel deltas are unreliable")
        return ref.resize(shot.size, Image.LANCZOS)
    notes.append(f"reference {ref.size} has a different aspect from {shot.size}: compared top-left overlap")
    canvas = Image.new("RGB", shot.size, (0, 0, 0))
    canvas.paste(ref, (0, 0))
    return canvas


def ink_mask(arr):
    gray = arr.astype(np.float32).mean(axis=2)
    return np.abs(gray - np.median(gray)) > 6


def estimate_shift(ref_arr, shot_arr, bbox, reach):
    """Finds the move that explains a region, on ink shape so a color change cannot hide it."""
    x, y, w, h = bbox
    H, W = shot_arr.shape[:2]
    x0, y0, x1, y1 = max(0, x - reach), max(0, y - reach), min(W, x + w + reach), min(H, y + h + reach)
    a, b = ink_mask(ref_arr[y0:y1, x0:x1]), ink_mask(shot_arr[y0:y1, x0:x1])
    if a.sum() < 8 or b.sum() < 8:
        return None
    corr = signal.fftconvolve(b.astype(np.float32), a[::-1, ::-1].astype(np.float32), mode="full")
    cy, cx = a.shape[0] - 1, a.shape[1] - 1
    top, left = max(0, cy - reach), max(0, cx - reach)
    window = corr[top:cy + reach + 1, left:cx + reach + 1]
    py, px = np.unravel_index(int(np.argmax(window)), window.shape)
    dy, dx = int(py + top - cy), int(px + left - cx)
    if (dx, dy) == (0, 0):
        return None

    def iou(mx, my):
        moved = np.zeros_like(a)
        moved[max(0, my):a.shape[0] + min(0, my), max(0, mx):a.shape[1] + min(0, mx)] = \
            a[max(0, -my):a.shape[0] - max(0, my), max(0, -mx):a.shape[1] - max(0, mx)]
        return (moved & b).sum() / max(1, (moved | b).sum())

    return [dx, dy] if iou(dx, dy) >= 0.5 and iou(dx, dy) > iou(0, 0) + 0.1 else None


def signature(arr):
    found = colors(arr, min_share=0.004)
    if not found:
        return None, None
    bg = found[0]
    fg = max(found[1:], key=lambda c: contrast_ratio(c["rgb"], bg["rgb"])) if len(found) > 1 else None
    return bg["hex"], fg["hex"] if fg else None


def diff_regions(ref, shot, scale):
    ref_arr, shot_arr = np.asarray(ref), np.asarray(shot)
    delta = np.abs(ref_arr.astype(np.int16) - shot_arr.astype(np.int16)).max(axis=2)
    mask = delta > 6
    size = max(9, int(9 * scale))
    labels, _ = ndimage.label(ndimage.binary_dilation(mask, structure=np.ones((size, size))))
    regions = []
    for index, slc in enumerate(ndimage.find_objects(labels), start=1):
        inner = (labels[slc] == index) & mask[slc]
        ys, xs = np.where(inner)
        if len(xs) < 4:
            continue
        y0, y1 = slc[0].start + int(ys.min()), slc[0].start + int(ys.max()) + 1
        x0, x1 = slc[1].start + int(xs.min()), slc[1].start + int(xs.max()) + 1
        bbox = [x0, y0, x1 - x0, y1 - y0]
        moved = estimate_shift(ref_arr, shot_arr, bbox, int(16 * scale))
        bg_before, ink_before = signature(ref_arr[y0:y1, x0:x1])
        bg_after, ink_after = signature(shot_arr[y0:y1, x0:x1])
        region = {"box": bbox, "changed_px": int(len(xs))}
        if moved:
            region["moved_pt"] = [round(moved[0] / scale, 1), round(moved[1] / scale, 1)]
        if bg_before != bg_after:
            region["fill"] = [bg_before, bg_after]
        if ink_before != ink_after:
            region["ink"] = [ink_before, ink_after]
        regions.append(region)
    regions.sort(key=lambda r: -r["changed_px"])
    return regions, round(100 * float(mask.mean()), 3)


# ---------------------------------------------------------------- tokens
def flatten_tokens(node, prefix=""):
    found = {}
    if isinstance(node, dict):
        for key, value in node.items():
            found.update(flatten_tokens(value, f"{prefix}.{key}" if prefix else key))
    elif isinstance(node, str) and node.startswith("#") and len(node) in (4, 7, 9):
        found[prefix] = node[:7]
    return found


def check_tokens(palette, tokens):
    rows = []
    for color in palette:
        name, value = min(tokens.items(), key=lambda kv: delta_e(color["rgb"], from_hex(kv[1])))
        de = delta_e(color["rgb"], from_hex(value))
        if de > 2.3 or (de > 0.7 and color["pct"] >= 1):  # 2.3 is about one just-noticeable difference.
            rows.append({"hex": color["hex"], "pct": color["pct"], "nearest": name,
                         "nearest_hex": value, "delta_e": round(de, 1)})
    return rows


# ---------------------------------------------------------------- measure
def apply_crop(img, spec, halo_pt, scale):
    parts = [float(v) for v in spec.split(",")]
    if len(parts) != 4:
        raise SystemExit("--crop expects x,y,w,h in points or CSS px")
    cx, cy, cw, ch = parts
    x0, y0 = max(0, int(round((cx - halo_pt) * scale))), max(0, int(round((cy - halo_pt) * scale)))
    x1 = min(img.width, int(round((cx + cw + halo_pt) * scale)))
    y1 = min(img.height, int(round((cy + ch + halo_pt) * scale)))
    return img.crop((x0, y0, x1, y1)), [x0, y0, x1 - x0, y1 - y0]


def analyze_surfaces(arr, blocks, scale):
    """The owner's separation rule on pixel-found panels: fills 1-10 dE apart are one tone, a shared fill needs an edge.
    A panel too close to its parent to be found at all stays invisible here, so a browser remains the stronger test."""
    outside = np.ones(arr.shape[:2], bool)
    for b in blocks:
        if b["panel"]:
            outside[b["y"]:b["y"] + b["h"], b["x"]:b["x"] + b["w"]] = False
    frame = dominant(arr[outside]) if outside.sum() >= 12 else dominant(arr)
    out = {"frame": to_hex(frame), "blended": []}

    def walk(items, behind):
        for b in items:
            if not b["panel"]:
                continue
            node = {"x": b["x"], "y": b["y"], "w": b["w"], "h": b["h"], "text": [], "border": scale, "radius": 8 * scale}
            px = own_pixels(arr, node, b["children"], 1)
            if px is None:
                continue
            fill = dominant(px)
            flat = (np.abs(px.astype(np.int16) - np.array(fill)).max(axis=1) <= 2).mean()
            if flat < 0.5 or len(px) < 0.3 * b["w"] * b["h"]:
                walk(b["children"], behind)  # Shadow falloff, a gradient, or gutters between cards.
                continue
            sep, edge = round(delta_e(fill, behind), 1), read_edge(arr, node, fill, 1, behind)
            if SAME_FILL <= sep < SEP_MIN or (sep < SAME_FILL and edge < EDGE_MIN):
                out["blended"].append({"box": box(b), "fill": to_hex(fill), "behind": to_hex(behind), "dE": sep, "edge": edge})
            walk(b["children"], fill)

    walk(blocks, frame)
    return out


def measure(shot_path, ref_path=None, tokens_path=None, scale=1, crop_spec=None, halo_pt=0):
    if str(shot_path).startswith(("http://", "https://", "file://")) or pathlib.Path(shot_path).suffix.lower() in (".html", ".htm"):
        raise SystemExit("measure reads screenshots. For a page, use: eye.py check <url> --focus <selector>")
    shot = load(shot_path)
    clip = None
    if crop_spec:
        shot, clip = apply_crop(shot, crop_spec, halo_pt, scale)
    arr = np.asarray(shot)
    notes = []
    blocks = find_blocks(arr, scale=scale)
    report = {
        "image": {"path": str(shot_path), "w": shot.width, "h": shot.height, "scale": scale, "clip": clip},
        "palette": [{k: c[k] for k in ("hex", "pct")} for c in colors(arr)],
        "layout": analyze_layout(blocks, scale),
        "surfaces": analyze_surfaces(arr, blocks, scale),
        "blocks": len(blocks),
        "low_contrast": [],
        "units": "*_pt fields are CSS px or points (image px / scale). Boxes are [x, y, w, h] in image px.",
        "notes": notes,
    }
    seen = set()

    def walk(items):
        for b in items:
            if b["children"]:
                walk(b["children"])
                continue
            c = box_contrast(arr[b["y"]:b["y"] + b["h"], b["x"]:b["x"] + b["w"]])
            if c and c["ratio"] < 4.5 and (c["bg"], c["fg"]) not in seen:
                seen.add((c["bg"], c["fg"]))
                report["low_contrast"].append({"box": box(b), **c})

    walk(blocks)
    tokens = None
    if tokens_path:
        tokens = flatten_tokens(json.loads(pathlib.Path(tokens_path).read_text()))
        report["off_token_colors"] = check_tokens(colors(arr, merge=2), tokens) if tokens else []
    regions = []
    ref = None
    ref_surface = None
    if ref_path:
        ref_raw = load(ref_path)
        if crop_spec:
            ref_raw, _ = apply_crop(ref_raw, crop_spec, halo_pt, scale)
        ref = fit_reference(ref_raw, shot, notes)
        ref_arr = np.asarray(ref)
        ref_surface = dominant(ref_arr)
        report["text_dimmer"] = []

        def compare(items):
            for b in items:
                if b["children"]:
                    compare(b["children"])
                    continue
                now = box_contrast(arr[b["y"]:b["y"] + b["h"], b["x"]:b["x"] + b["w"]])
                was = box_contrast(ref_arr[b["y"]:b["y"] + b["h"], b["x"]:b["x"] + b["w"]])
                if now and was and was["ratio"] > 1.5 and now["ratio"] < was["ratio"] * DIMMER:
                    report["text_dimmer"].append({"box": box(b), "was": was["ratio"], "now": now["ratio"]})

        compare(blocks)
        regions, pct = diff_regions(ref, shot, scale)
        report["diff"] = {"changed_pct": pct, "region_count": len(regions)}
        for i, region in enumerate(regions, start=1):
            region["id"] = f"R{i}"
    else:
        flat = sorted(blocks, key=lambda b: -(b["w"] * b["h"]))
        regions = [{"id": f"T{i}", "box": box(b)} for i, b in enumerate(flat, start=1)]
    report["regions"] = regions
    wash = judge_wash(dominant(arr), ref_surface, tokens)
    report["surfaces"]["wash"] = {"level": wash[0], "text": wash[1]} if wash else None
    return report, shot, ref


# ---------------------------------------------------------------- what the models see
def zoom_crop(img, b, margin):
    x, y, w, h = b
    left, top = max(0, x - margin), max(0, y - margin)
    right, bottom = min(img.width, x + w + margin), min(img.height, y + h + margin)
    crop = img.crop((left, top, right, bottom))
    factor = max(1, min(4, 900 // max(crop.width, crop.height, 1)))
    return crop.resize((crop.width * factor, crop.height * factor), Image.NEAREST) if factor > 1 else crop


def crops_for_models(report, shot, ref, scale):
    margin = int(32 * scale)
    crops = []
    for region in report["regions"][:MAX_CROPS]:
        after = zoom_crop(shot, region["box"], margin)
        if ref is None:
            crops.append((f"{region['id']}: zoomed crop", after))
            continue
        before = zoom_crop(ref, region["box"], margin)
        gutter = 16
        sheet = Image.new("RGB", (before.width + after.width + gutter, max(before.height, after.height)), (255, 0, 255))
        sheet.paste(before, (0, 0))
        sheet.paste(after, (before.width + gutter, 0))
        crops.append((f"{region['id']}: REFERENCE on the left, CURRENT on the right, magenta divider", sheet))
    return crops


def annotate(report, shot, path):
    """Numbered boxes on the frame and a legend beside it, so labels never cover the UI."""
    marks = collections.OrderedDict()

    def add(bbox, color, label):
        marks.setdefault(tuple(bbox), (color, []))[1].append(label)

    layout = report["layout"]
    for row in layout["clipped_ink"]:
        add(row["ink"], (255, 120, 50), "clipped at " + row["side"])
    for row in layout["padding_drift"]:
        add(row["box"], (255, 214, 64), "%s padding %g vs %gpt on its twins" % (row["side"], row["pt"], row["siblings_pt"]))
    for row in layout["near_misses"]:
        add(row["b"], (80, 220, 255), "%s edge off by %gpt" % (row["edge"], row["off_pt"]))
    for row in layout["uneven_gaps"]:
        add(row["boxes"][-1], (120, 230, 120), "gaps %spt" % " / ".join("%g" % g for g in row["gaps_pt"]))
    for row in report["low_contrast"]:
        add(row["box"], (200, 160, 255), "contrast %g on %s" % (row["ratio"], row["bg"]))
    for row in report["surfaces"]["blended"]:
        add(row["box"], (255, 90, 90), "blended %s on %s dE %g" % (row["fill"], row["behind"], row["dE"]))
    for row in report.get("text_dimmer", []):
        add(row["box"], (255, 150, 90), "contrast fell %g to %g" % (row["was"], row["now"]))
    for region in report["regions"][:MAX_CROPS]:
        if "changed_px" not in region:
            continue
        parts = [region["id"]]
        if region.get("moved_pt"):
            parts.append("moved %g,%gpt" % tuple(region["moved_pt"]))
        if region.get("fill"):
            parts.append("fill %s to %s" % tuple(region["fill"]))
        if region.get("ink") and all(region["ink"]):
            parts.append("ink %s to %s" % tuple(region["ink"]))
        add(region["box"], (255, 92, 170), " ".join(parts))
    if not marks:
        shot.save(path)
        return
    scale = report["image"]["scale"]
    font = ImageFont.load_default(size=int(13 * scale))
    row_h, gutter = int(22 * scale), int(14 * scale)
    tag_w = int(24 * scale)
    lines = ["; ".join(labels) for _, labels in marks.values()]
    legend_w = gutter * 2 + tag_w + int(max(font.getlength(t) for t in lines)) + gutter
    height = max(shot.height, gutter * 2 + row_h * len(marks))
    canvas = Image.new("RGB", (shot.width + legend_w, height), (20, 20, 22))
    canvas.paste(shot, (0, 0))
    draw = ImageDraw.Draw(canvas)

    def tag(x, y, color, number):
        draw.rectangle((x, y, x + tag_w, y + int(16 * scale)), fill=color)
        draw.text((x + tag_w / 2, y + int(8 * scale)), str(number), fill=(0, 0, 0), font=font, anchor="mm")

    for number, ((x, y, w, h), (color, _)) in enumerate(marks.items(), start=1):
        draw.rectangle((x, y, x + w, y + h), outline=color, width=max(1, int(scale)))
    tag_h = int(16 * scale)
    used = []
    for number, ((x, y, w, h), (color, _)) in enumerate(marks.items(), start=1):
        tx, ty = x, max(0, y - tag_h)  # Sits above the box, stepping right past any earlier tag.
        while any(abs(tx - ux) < tag_w + 2 and abs(ty - uy) < tag_h for ux, uy in used):
            tx += tag_w + 2
        used.append((tx, ty))
        tag(tx, ty, color, number)
        row_y = gutter + (number - 1) * row_h
        tag(shot.width + gutter, row_y, color, number)
        draw.text((shot.width + gutter * 2 + tag_w, row_y + int(8 * scale)), lines[number - 1],
                  fill=(232, 232, 228), font=font, anchor="lm")
    canvas.save(path)


def png_b64(img):
    w, h = img.size
    patches = math.ceil(w / 32) * math.ceil(h / 32)
    if patches > MAX_PATCHES:
        shrink = math.sqrt(MAX_PATCHES / patches) * 0.98
        img = img.resize((int(w * shrink), int(h * shrink)), Image.LANCZOS)
    buffer = io.BytesIO()
    img.save(buffer, "PNG")
    return base64.b64encode(buffer.getvalue()).decode()


# ---------------------------------------------------------------- model calls
def post(url, headers, payload):
    request = urllib.request.Request(url, json.dumps(payload).encode(), {"Content-Type": "application/json", **headers})
    with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
        return json.loads(response.read())


def parse_json(text):
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        raise ValueError(f"no JSON object in model output: {text[:200]!r}")
    return json.loads(text[start:end + 1])


def call_openai(images, prompt, schema, name):
    key = os.environ.get("OPENAI_API_KEY")
    if not key:
        return {"model": OPENAI_MODEL, "error": "OPENAI_API_KEY not set"}

    def payload(detail):
        content = [{"type": "input_text", "text": prompt}]
        for label, img in images:
            content.append({"type": "input_text", "text": label})
            content.append({"type": "input_image", "image_url": "data:image/png;base64," + png_b64(img),
                            "detail": detail})
        return {"model": OPENAI_MODEL, "reasoning": {"effort": "high"},
                "text": {"format": {"type": "json_schema", "name": name, "schema": schema, "strict": True}},
                "input": [{"role": "user", "content": content}]}

    headers = {"Authorization": f"Bearer {key}"}
    url = f"{OPENAI_BASE}/v1/responses"
    try:
        detail = "original"
        try:
            data = post(url, headers, payload(detail))
        except urllib.error.HTTPError as err:
            if err.code != 400:
                raise
            detail = "high"  # GPT-6.1 Terra is missing from OpenAI's sizing table.
            data = post(url, headers, payload(detail))
        text = "".join(c.get("text", "") for item in data.get("output", []) if item.get("type") == "message"
                       for c in item.get("content", []) if c.get("type") == "output_text")
        return {"model": OPENAI_MODEL, "detail": detail, "usage": data.get("usage"), "result": parse_json(text)}
    except Exception as err:  # One failed eye must not blind the other.
        return {"model": OPENAI_MODEL, "error": describe(err)}


def call_gemini(images, prompt, schema, name):
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        return {"model": GEMINI_MODEL, "error": "GEMINI_API_KEY not set"}
    content = []
    for label, img in images:
        content.append({"type": "text", "text": label})
        content.append({"type": "image", "data": png_b64(img), "mime_type": "image/png", "resolution": "ultra_high"})
    shape = json.dumps(schema, separators=(",", ":"))
    content.append({"type": "text", "text": f"{prompt}\n\nReturn only one JSON object matching this schema:\n{shape}"})
    body = {"model": GEMINI_MODEL, "input": content, "generation_config": {"thinking_level": "high"}}
    headers = {"x-goog-api-key": key, "Api-Revision": "2026-05-20"}
    try:
        data = post(f"{GEMINI_BASE}/v1beta/interactions", headers, body)
        text = "".join(c.get("text", "") for step in data.get("steps", []) if step.get("type") == "model_output"
                       for c in step.get("content", []) if c.get("type") == "text")
        return {"model": GEMINI_MODEL, "usage": data.get("usage"), "result": parse_json(text)}
    except Exception as err:
        return {"model": GEMINI_MODEL, "error": describe(err)}


def describe(err):
    if isinstance(err, urllib.error.HTTPError):
        return f"HTTP {err.code}: {err.read()[:400].decode('utf-8', 'replace')}"
    return f"{type(err).__name__}: {err}"


# ---------------------------------------------------------------- review and A/B
REVIEW_PROMPT = """You are a senior product designer reviewing a rendered UI.

MEASURED is ground truth computed from the actual pixels. Use its numbers, and never estimate a pixel value or hex yourself.
The first image is the full frame. The others are zoomed crops labeled with a region id, enlarged with nearest-neighbour scaling.
{ref_note}
Report only what a designer would change. For each finding, cite the region id ("frame" if it spans the screen) and give a concrete fix.
Measurement owns distances, colors, and clipped ink. You own what numbers cannot settle: hierarchy, density, rhythm, grouping, overlapping elements, and whether the screen matches the brief.
Do not report a problem you cannot point to. An empty findings list is a valid answer.

BRIEF: {brief}

MEASURED:
{measured}
"""


def merge_findings(answers):
    """A finding two models reach independently outranks anything either says alone."""
    rank = {"high": 0, "med": 1, "low": 2}
    grouped = collections.OrderedDict()
    for answer in answers:
        for finding in (answer.get("result") or {}).get("findings", []):
            key = (finding["region"], finding["category"])
            grouped.setdefault(key, {"region": key[0], "category": key[1], "severity": finding["severity"],
                                     "seen_by": [], "notes": []})
            row = grouped[key]
            if answer["model"] not in row["seen_by"]:
                row["seen_by"].append(answer["model"])
            row["notes"].append({"model": answer["model"], "what": finding["what"], "fix": finding["fix"]})
            if rank[finding["severity"]] < rank[row["severity"]]:
                row["severity"] = finding["severity"]
    rows = list(grouped.values())
    for row in rows:
        row["confirmed"] = len(row["seen_by"]) >= 2
    rows.sort(key=lambda r: (not r["confirmed"], rank[r["severity"]]))
    return rows


def run_review(args):
    out = pathlib.Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    report, shot, ref = measure(args.shot, args.ref, args.tokens, args.scale, getattr(args, "crop", None), getattr(args, "halo", 0))
    annotate(report, shot, out / "annotated.png")
    images = [("Full frame", shot)] + crops_for_models(report, shot, ref, args.scale)
    ref_note = ("Each crop places the reference beside the current render: judge divergence from the reference."
                if ref else "No reference was supplied: judge against the brief.")
    prompt = REVIEW_PROMPT.format(ref_note=ref_note, brief=args.brief or "(none)",
                                  measured=json.dumps(report, separators=(",", ":")))
    with ThreadPoolExecutor(2) as pool:
        jobs = [pool.submit(call, images, prompt, FINDINGS_SCHEMA, "ui_review")
                for call in (call_openai, call_gemini)]
        answers = [job.result() for job in jobs]
    report["findings"] = merge_findings(answers)
    report["models"] = answers
    report["annotated"] = str(out / "annotated.png")
    (out / "report.json").write_text(json.dumps(report, indent=2))
    return report


def settle_ab(rows):
    """Keeps a verdict only when a model holds it in both orders, and models do not split."""
    stable = {}
    for model, (first, second) in rows.items():
        if first in ("A", "B") and first == second:
            stable[model] = first
    votes = set(stable.values())
    verdict = votes.pop() if len(votes) == 1 else "no_call"
    return verdict, stable


def run_ab(args):
    a, b = load(args.a), load(args.b)
    prompt = ("Two versions of one UI. Judge only the visual design.\n"
              f"BRIEF: {args.brief or 'overall visual quality'}\n"
              "Pick the better image: 1 or 2. Base the choice on what you can see, never on the order shown.")
    orders = (("AB", [("Image 1", a), ("Image 2", b)], {1: "A", 2: "B"}),
              ("BA", [("Image 1", b), ("Image 2", a)], {1: "B", 2: "A"}))
    with ThreadPoolExecutor(4) as pool:
        jobs = [(tag, mapping, pool.submit(call, images, prompt, AB_SCHEMA, "ui_ab"))
                for call in (call_openai, call_gemini) for tag, images, mapping in orders]
        done = [(tag, mapping, job.result()) for tag, mapping, job in jobs]
    rows = collections.defaultdict(dict)
    detail = []
    for tag, mapping, answer in done:
        winner = str((answer.get("result") or {}).get("winner", ""))
        pick = mapping.get(int(winner)) if winner in ("1", "2") else None
        rows[answer["model"]][tag] = pick
        detail.append({"model": answer["model"], "order": tag, "picked": pick,
                       "why": (answer.get("result") or {}).get("why"), "error": answer.get("error")})
    verdict, stable = settle_ab({m: (o.get("AB"), o.get("BA")) for m, o in rows.items()})
    return {"verdict": verdict, "stable_models": stable, "calls": detail,
            "note": "no_call means the answer changed with image order or the models split."}


# ---------------------------------------------------------------- live pages
# CIE76 dE. Under SAME_FILL two fills are one color (a wrapper, or a control sharing its panel's fill).
SAME_FILL, SEP_MIN, EDGE_MIN = 1.0, 10.0, 6.0
DIMMER = 0.95  # no-mud gate B: a text group more than 5% dimmer than the clean render fails.
WASH_CHROMA, WASH_RISE, DARK_L = 6.5, 3.0, 30.0  # CIELAB: a warm dark surface, and how much warmer than its baseline is a wash.
FAIL_CODES = {"BLENDED", "LOW_CONTRAST", "INVISIBLE_TEXT", "CLIPPED", "OVERFLOW", "TEXT_OVERLAP",
              "DRIFT", "UNEVEN_GAPS", "PADDING_DRIFT", "PAGE_OVERFLOW", "TEXT_DIMMER", "WASH"}

SURVEY_JS = r"""({focus, cap}) => {
  const root = focus ? document.querySelector(focus) : document.body;
  if (!root) return {error: 'no element matches ' + focus};
  const alpha = c => { const m = /rgba?\(([^)]+)\)/.exec(c); if (!m) return 1;
    const p = m[1].split(/[ ,\/]+/).filter(Boolean); return p.length > 3 ? parseFloat(p[3]) : 1; };
  const clean = c => c && !/^(css-|sc-|ng-|svelte-|jsx-|_)/.test(c);
  const name = el => { if (el.id) return '#' + el.id;
    const t = el.getAttribute('data-testid'); if (t) return `[data-testid="${t}"]`;
    const cls = (typeof el.className === 'string' ? el.className : '').trim().split(/\s+/).filter(clean).slice(0, 2);
    return el.tagName.toLowerCase() + cls.map(c => '.' + c).join(''); };
  const path = el => { const n = name(el); if (/[#.\[]/.test(n)) return n;
    const p = el.parentElement; return p && p !== document.body ? name(p) + ' > ' + n : n; };
  const textBoxes = (el, cs) => {
    if (el.matches('input')) { if (/checkbox|radio|range|color|file|hidden|image/.test(el.type)) return []; }
    if (el.matches('input,textarea,select')) { const pad = k => parseFloat(cs[k]) || 0, r = el.getBoundingClientRect();
      if (!(el.value || el.placeholder)) return [];
      return [[r.x + pad('paddingLeft'), r.y + pad('paddingTop'), r.width - pad('paddingLeft') - pad('paddingRight'),
               r.height - pad('paddingTop') - pad('paddingBottom')]]; }
    const out = [];
    for (const n of el.childNodes) if (n.nodeType === 3 && n.textContent.trim()) {
      const range = document.createRange(); range.selectNodeContents(n);
      for (const b of range.getClientRects()) if (b.width > 1 && b.height > 1) out.push([b.x, b.y, b.width, b.height]); }
    return out; };
  // Range rects report lines an overflow box has cut away, so content is measured only inside the boxes that clip it.
  // Only the containing-block chain clips: an absolute box escapes every unpositioned ancestor, a fixed box every
  // ancestor short of a transform/filter/contain, so a menu or toast inside an overflow:hidden card still paints.
  // A display:contents element makes no box, so its overflow clips nothing (its 0x0 rect would clip everything away).
  const clipBy = (a, o, v) => { const cx = /hidden|clip|auto|scroll/.test(o.overflowX), cy = /hidden|clip|auto|scroll/.test(o.overflowY);
    if ((!cx && !cy) || o.display === 'contents') return v;
    const b = a.getBoundingClientRect(), l = b.left + (parseFloat(o.borderLeftWidth) || 0), t = b.top + (parseFloat(o.borderTopWidth) || 0);
    if (cx) v = [Math.max(v[0], l), v[1], Math.min(v[2], l + a.clientWidth), v[3]];
    if (cy) v = [v[0], Math.max(v[1], t), v[2], Math.min(v[3], t + a.clientHeight)];
    return v; };
  const traps = o => o.transform !== 'none' || o.filter !== 'none' || /paint|layout|strict|content/.test(o.contain);
  const holds = (o, pos) => pos === 'fixed' ? traps(o) : pos === 'absolute' ? o.position !== 'static' || traps(o) : true;
  const viewOf = (el, self) => { let v = [-1e9, -1e9, 1e9, 1e9], pos = getComputedStyle(el).position;
    if (self) v = clipBy(el, getComputedStyle(el), v);  // an element's own overflow clips its own text
    for (let a = el.parentElement; a && a !== document.documentElement; a = a.parentElement) {
      const o = getComputedStyle(a);
      if (!holds(o, pos)) continue;
      v = clipBy(a, o, v);
      pos = o.position; }
    return v; };
  const cut = (r, v) => { const x0 = Math.max(r[0], v[0]), y0 = Math.max(r[1], v[1]), x1 = Math.min(r[0] + r[2], v[2]), y1 = Math.min(r[1] + r[3], v[3]);
    return x1 - x0 > 1 && y1 - y0 > 1 ? [x0, y0, x1 - x0, y1 - y0] : null; };
  const clipper = el => { for (let a = el; a && a !== document.documentElement; a = a.parentElement) {
      const o = getComputedStyle(a), x = o.overflowX + o.overflowY;
      if (/auto|scroll/.test(x)) return null; if (/hidden|clip/.test(x)) return a; } return null; };
  const surfaceOf = el => { for (let a = el.parentElement; a && a !== document.documentElement; a = a.parentElement) {
      const o = getComputedStyle(a); if (alpha(o.backgroundColor) > 0 || parseFloat(o.borderTopWidth) > 0) return a; } return null; };
  const srOnly = el => { for (let a = el; a && a !== document.body; a = a.parentElement) { const o = getComputedStyle(a), b = a.getBoundingClientRect();
      if (/absolute|fixed/.test(o.position) && (b.width <= 2 || b.height <= 2 || /^rect\(0/.test(o.clip) || /inset\(50%\)/.test(o.clipPath))) return true; } return false; };
  // checkVisibility catches closed <details> and content-visibility:hidden, whose children still report layout boxes.
  // An element wholly outside an ancestor's clip box paints nothing either.
  const visible = (el, cs, r) => r.width >= 4 && r.height >= 4 && cs.visibility !== 'hidden' && cs.display !== 'none' && parseFloat(cs.opacity) > 0.02 && !srOnly(el)
    && (!el.checkVisibility || el.checkVisibility({checkVisibilityCSS: true, visibilityProperty: true}))
    && !!cut([r.x, r.y, r.width, r.height], viewOf(el, false));
  const opacityOf = el => { let v = 1; for (let a = el; a; a = a.parentElement) v *= parseFloat(getComputedStyle(a).opacity); return v; };
  const describe = (el, depth) => {
    const cs = getComputedStyle(el), r = el.getBoundingClientRect();
    if (!visible(el, cs, r)) return null;
    const bg = alpha(cs.backgroundColor) > 0, img = cs.backgroundImage !== 'none';
    const widths = ['Top', 'Right', 'Bottom', 'Left'].map(s => cs['border' + s + 'Style'] === 'none' || alpha(cs['border' + s + 'Color']) === 0 ? 0 : parseFloat(cs['border' + s + 'Width']) || 0);
    const border = Math.max(...widths), shadow = cs.boxShadow !== 'none';
    const control = el.matches('button,input,select,textarea,[role=button]');
    const raw = textBoxes(el, cs), clipBox = viewOf(el, true), text = raw.map(t => cut(t, clipBox)).filter(Boolean), media = el.matches('img,svg,canvas,video');
    if (!(bg || img || border || shadow || control || text.length || media) && el !== root) return null;
    const hit = text.length ? [text[0][0] + Math.min(text[0][2] / 2, 8), text[0][1] + text[0][3] / 2] : [r.x + r.width / 2, r.y + r.height / 2];
    const top = hit[0] >= 0 && hit[1] >= 0 && hit[0] < innerWidth && hit[1] < innerHeight ? document.elementFromPoint(hit[0], hit[1]) : null;
    const covered = !!top && !(el === top || el.contains(top) || top.contains(el));
    const first = (typeof el.className === 'string' ? el.className : '').trim().split(/\s+/).filter(clean)[0];
    const node = {sel: path(el), kind: el.tagName.toLowerCase() + (first ? '.' + first : ''), tag: el.tagName.toLowerCase(), depth, x: r.x, y: r.y, w: r.width, h: r.height, bg, img, border, shadow,
      radius: parseFloat(cs.borderTopLeftRadius) || 0, control, media, svg: !!el.closest('svg'), cell: el.matches('td,th,tr,thead,tbody,tfoot'),
      centered: cs.textAlign === 'center' || cs.justifyContent === 'center' || cs.alignItems === 'center' && cs.flexDirection === 'column', disabled: el.matches(':disabled,[aria-disabled=true]'), text,
      placeholder: el.matches('input,textarea') && !el.value && !!el.placeholder, size: parseFloat(cs.fontSize), weight: parseInt(cs.fontWeight) || 400,
      color: el.matches('input,textarea') && !el.value && el.placeholder ? getComputedStyle(el, '::placeholder').color : cs.color,
      opacity: opacityOf(el), covered, flow: cs.position === 'static' || cs.position === 'relative' || cs.position === 'sticky', clip: null, truncated: false, overflow: null};
    if (raw.length) { const c = clipper(el), s = surfaceOf(el), box = raw.reduce((a, t) => [Math.min(a[0], t[0]), Math.min(a[1], t[1]), Math.max(a[2], t[0] + t[2]), Math.max(a[3], t[1] + t[3])], [1e9, 1e9, -1e9, -1e9]);
      if (c) { const b = c.getBoundingClientRect(), right = b.right - (parseFloat(getComputedStyle(c).borderRightWidth) || 0), bottom = b.bottom - (parseFloat(getComputedStyle(c).borderBottomWidth) || 0);
        const side = box[2] > right + 1 && box[0] < right - 1 ? 'right' : box[3] > bottom + 1 && box[1] < bottom - 1 ? 'bottom' : null;
        if (side) { const co = getComputedStyle(c); node.clip = side; node.truncated = cs.textOverflow === 'ellipsis' || co.textOverflow === 'ellipsis' || parseInt(cs.webkitLineClamp) > 0 || parseInt(co.webkitLineClamp) > 0; } }
      else if (s && text.length && !el.matches('input,textarea,select')) { const b = s.getBoundingClientRect();
        const seen = text.reduce((a, t) => [Math.max(a[0], t[0] + t[2]), Math.max(a[1], t[1] + t[3])], [-1e9, -1e9]);
        if (seen[0] > b.right + 1) node.overflow = 'right'; else if (seen[1] > b.bottom + 1) node.overflow = 'bottom'; } }
    return node; };
  const nodes = [], index = new Map();
  const add = (el, depth) => { const n = describe(el, depth); if (!n) return; n.i = nodes.length;
    let a = el.parentElement; while (a && !index.has(a)) a = a.parentElement;
    n.parent = a ? index.get(a) : null; index.set(el, n.i); nodes.push(n); };
  let ctx = root.parentElement;
  while (ctx && ctx !== document.body && !(alpha(getComputedStyle(ctx).backgroundColor) > 0)) ctx = ctx.parentElement;
  if (ctx && root !== document.body) { add(ctx, 0); if (nodes[0]) nodes[0].context = true; }
  const visit = (el, depth) => { if (nodes.length >= cap) return; add(el, depth);
    for (const kid of el.children) if (!kid.matches('script,style,template,noscript')) visit(kid, depth + 1); };
  visit(root, 1);
  const landmarks = [], seen = {};
  for (const el of document.querySelectorAll('body *')) {
    if (landmarks.length >= 400) break;
    if (root.contains(el) || el.contains(root)) continue;
    const major = el.matches('h1,h2,h3,nav,header,footer,main,section,aside,table,form,button,input,img');
    const cs = getComputedStyle(el);
    if (!major && !(alpha(cs.backgroundColor) > 0 || parseFloat(cs.borderTopWidth) > 0 || cs.boxShadow !== 'none')) continue;
    const r = el.getBoundingClientRect(); if (r.width < 16 || r.height < 8 || cs.visibility === 'hidden') continue;
    const k = path(el); seen[k] = (seen[k] || 0) + 1; landmarks.push({k: k + '@' + seen[k], sel: k, x: r.x, y: r.y, w: r.width, h: r.height}); }
  const f = root.getBoundingClientRect();
  return {nodes, landmarks, focusBox: [f.x, f.y, f.width, f.height], scrollW: document.documentElement.scrollWidth, innerW: innerWidth, innerH: innerHeight};
}"""


def chroma(rgb):
    _, a, b = lab(rgb)
    return math.hypot(a, b)


def warm_dark(rgb):
    L, a, b = lab(rgb)
    return L < DARK_L and math.hypot(a, b) > WASH_CHROMA and b > 3


def judge_wash(surface, ref_surface, tokens):
    """A warm dark surface is a wash only when it left the baseline or the palette.
    Dark Roast is warm on purpose, so with no baseline and no tokens this stays a warning."""
    if not warm_dark(surface):
        return None
    if tokens and min(delta_e(surface, from_hex(v)) for v in tokens.values()) <= 2.3:
        return None
    if ref_surface is not None:
        if chroma(surface) - chroma(ref_surface) >= WASH_RISE:
            return "FAIL", f"surface tinted from {to_hex(ref_surface)} to {to_hex(surface)}, chroma {chroma(ref_surface):.1f} to {chroma(surface):.1f}."
        return None
    if tokens:
        return "FAIL", f"warm dark surface {to_hex(surface)} is not in your tokens."
    return "warn", f"surface {to_hex(surface)} reads as a warm wash, chroma {chroma(surface):.1f}. Pass --ref or --tokens to settle it."


def apca(text, bg):
    """APCA-W3 0.0.98G lightness contrast. Positive is dark on light, negative is light on dark."""
    def y(rgb):
        c = [(v / 255) ** 2.4 for v in rgb]
        v = 0.2126729 * c[0] + 0.7151522 * c[1] + 0.0721750 * c[2]
        return v + (0.022 - v) ** 1.414 if v < 0.022 else v
    yt, yb = y(text), y(bg)
    if abs(yb - yt) < 0.0005:
        return 0.0
    if yb > yt:
        sapc = (yb ** 0.56 - yt ** 0.57) * 1.14
        return round((sapc - 0.027) * 100, 1) if sapc >= 0.1 else 0.0
    sapc = (yb ** 0.65 - yt ** 0.62) * 1.14
    return round((sapc + 0.027) * 100, 1) if sapc <= -0.1 else 0.0


def dominant(px):
    """Commonest color, tolerant of gradients: coarse bins pick the mode, the median keeps it exact."""
    px = px.reshape(-1, 3)
    if len(px) == 0:
        return None
    coarse = px.astype(np.int32) >> 3
    keys = coarse[:, 0] * 1024 + coarse[:, 1] * 32 + coarse[:, 2]
    members = px[keys == np.bincount(keys).argmax()]
    return tuple(int(v) for v in np.median(members, axis=0))


def px_rect(box, s, shape):
    x, y, w, h = box
    H, W = shape[:2]
    x0, y0 = max(0, int(round(x * s))), max(0, int(round(y * s)))
    x1, y1 = min(W, int(round((x + w) * s))), min(H, int(round((y + h) * s)))
    return (x0, y0, x1, y1) if x1 > x0 and y1 > y0 else None


def on_screen(node, s, shape):
    return px_rect((node["x"], node["y"], node["w"], node["h"]), s, shape) is not None


def own_pixels(arr, node, kids, s):
    """The pixels the element itself paints: no border, children, or its own text."""
    r = px_rect((node["x"], node["y"], node["w"], node["h"]), s, arr.shape)
    if r is None:
        return None
    x0, y0, x1, y1 = r
    keep = np.ones((y1 - y0, x1 - x0), bool)
    for box in [(k["x"], k["y"], k["w"], k["h"]) for k in kids] + [tuple(t) for t in node["text"]]:
        c = px_rect(box, s, arr.shape)
        if c:
            keep[max(0, c[1] - y0):max(0, c[3] - y0), max(0, c[0] - x0):max(0, c[2] - x0)] = False
    inset = int(math.ceil((node["border"] + 1) * s))
    if keep.shape[0] > inset * 2 and keep.shape[1] > inset * 2:
        keep[:inset], keep[-inset:], keep[:, :inset], keep[:, -inset:] = False, False, False, False
    crop = arr[y0:y1, x0:x1]
    return crop[keep] if keep.sum() >= 12 else crop.reshape(-1, 3)


def read_fill(arr, node, kids, s):
    px = own_pixels(arr, node, kids, s)
    return dominant(px) if px is not None else None


def read_behind(arr, node, s):
    """What the element actually sits on: the ring a few points outside it."""
    g, t = int(4 * s), int(4 * s)
    H, W = arr.shape[:2]
    x0, y0 = int(round(node["x"] * s)), int(round(node["y"] * s))
    x1, y1 = int(round((node["x"] + node["w"]) * s)), int(round((node["y"] + node["h"]) * s))
    strips = []
    for a, b, c, d in ((x0, y0 - g - t, x1, y0 - g), (x0, y1 + g, x1, y1 + g + t),
                       (x0 - g - t, y0, x0 - g, y1), (x1 + g, y0, x1 + g + t, y1)):
        a, b, c, d = max(0, a), max(0, b), min(W, c), min(H, d)
        if c > a and d > b:
            strips.append(arr[b:d, a:c].reshape(-1, 3))
    return dominant(np.concatenate(strips)) if strips else None


def read_edge(arr, node, fill, s, behind=None):
    """Strongest line on the perimeter: a border inside it, a shadow just outside.
    A line counts only by how far it stands from both the fill and the surface behind, because the scan
    reaches outside the box, and the plain backdrop there would otherwise score as an edge of dE sep."""
    H, W = arr.shape[:2]
    x0, y0 = int(round(node["x"] * s)), int(round(node["y"] * s))
    x1, y1 = int(round((node["x"] + node["w"]) * s)), int(round((node["y"] + node["h"]) * s))
    margin = int((min(node["radius"], node["w"] / 2, node["h"] / 2) + 2) * s)
    mx, my = min(margin, int(node["w"] * s * 0.3)), min(margin, int(node["h"] * s * 0.3))
    best = 0.0
    for offset in range(-2 * int(s), 2 * int(s)):
        lines = []
        if 0 <= y0 + offset < H:
            lines.append(arr[y0 + offset, max(0, x0 + mx):min(W, x1 - mx)])
        if 0 <= y1 - 1 - offset < H:
            lines.append(arr[y1 - 1 - offset, max(0, x0 + mx):min(W, x1 - mx)])
        if 0 <= x0 + offset < W:
            lines.append(arr[max(0, y0 + my):min(H, y1 - my), x0 + offset])
        if 0 <= x1 - 1 - offset < W:
            lines.append(arr[max(0, y0 + my):min(H, y1 - my), x1 - 1 - offset])
        for line in lines:
            if len(line):
                seen = tuple(int(v) for v in np.median(line, axis=0))
                best = max(best, min(delta_e(seen, fill), delta_e(seen, behind)) if behind else delta_e(seen, fill))
    return round(best, 1)


def read_text(arr, node, s):
    """Background is the mode of the text box. Ink is the far tail of the pixels that differ from it,
    so sparse text is found however little of the box it covers."""
    crops = [arr[r[1]:r[3], r[0]:r[2]].reshape(-1, 3) for r in
             (px_rect(tuple(t), s, arr.shape) for t in node["text"]) if r]
    if not crops:
        return None
    px = np.concatenate(crops)
    bg = dominant(px)
    luma = px @ np.array([0.2126, 0.7152, 0.0722])
    gap = np.abs(luma - (0.2126 * bg[0] + 0.7152 * bg[1] + 0.0722 * bg[2]))
    ink = gap > 3
    if ink.sum() < 6:
        return {"bg": bg, "fg": bg}
    strong = px[ink][gap[ink] >= np.percentile(gap[ink], 90)]
    return {"bg": bg, "fg": tuple(int(v) for v in np.median(strong, axis=0))}


def css_rgb(value):
    """Opaque colors only. A translucent color has no fixed rendered value to compare against."""
    m = re.match(r"rgb\(\s*([\d.]+)[ ,]+([\d.]+)[ ,]+([\d.]+)\s*\)$", value or "")
    return tuple(int(float(v)) for v in m.groups()) if m else None


def audit_node(arr, node, kids, s, tokens):
    issues, facts = [], {}

    def flag(code, text):
        issues.append({"code": code, "level": "FAIL" if code in FAIL_CODES else "warn", "text": text})

    fill = read_fill(arr, node, kids, s)
    behind = read_behind(arr, node, s)
    if fill:
        facts["fill"] = to_hex(fill)
    wants_surface = node["bg"] or node["img"] or node["border"] or node["shadow"]
    if fill and behind and wants_surface and not node["disabled"] and not node.get("context") and not node["cell"]:
        sep = round(delta_e(fill, behind), 1)
        edge = read_edge(arr, node, fill, s, behind)
        facts.update(behind=to_hex(behind), sep=sep, edge=edge)
        plain = node["radius"] == 0 and not node["border"] and not node["shadow"] and sep < 0.5
        if node["control"] or node["w"] >= 40:
            what = "control" if node["control"] else "surface"
            if SAME_FILL <= sep < SEP_MIN and not node["shadow"]:
                # Owner ruling 2026-10-12 (no-mud): fills 1-10 dE apart read as one tone, and a border does not
                # rescue them. The rejected admit-meds kernel had panels at dE 1.9 with edge 29 and buttons at
                # dE 3.5 with edge 26. A shadowed element is left to the edge rule: its backdrop ring lands in the shadow.
                flag("BLENDED", f"{what} {to_hex(fill)} on {to_hex(behind)}: dE {sep}. Step a fill at least dE {SEP_MIN:g}, or share the fill exactly and keep the edge.")
            elif not plain and sep < SEP_MIN and edge < EDGE_MIN:
                flag("BLENDED", f"{what} {to_hex(fill)} on {to_hex(behind)}: dE {sep} with edge {edge}. Needs dE {SEP_MIN:g} or a visible edge of {EDGE_MIN:g}.")
    if node["text"]:
        seen = read_text(arr, node, s)
        if seen:
            fg, bg = seen["fg"], seen["bg"]
            lc, ratio = abs(apca(fg, bg)), round(contrast_ratio(fg, bg), 1)
            facts["text"] = {"fg": to_hex(fg), "bg": to_hex(bg), "lc": lc, "wcag": ratio}
            big = node["size"] >= 24 or (node["size"] >= 18.66 and node["weight"] >= 700)
            soft = big or node["placeholder"]
            need_wcag, fail_lc, warn_lc = (3.0, 30, 45) if soft else (4.5, 40, 60)
            if ratio < 1.15:
                flag("INVISIBLE_TEXT", f"text renders {to_hex(fg)} on {to_hex(bg)}.")
            elif not node["disabled"] and node["opacity"] < 0.99 and (ratio < need_wcag or lc < fail_lc):
                flag("DIMMED_TEXT", f"opacity {node['opacity']:.2f} leaves {to_hex(fg)} on {to_hex(bg)} at WCAG {ratio}.")
            elif not node["disabled"] and (ratio < need_wcag or lc < fail_lc):
                flag("LOW_CONTRAST", f"{to_hex(fg)} on {to_hex(bg)}: WCAG {ratio}, Lc {lc:g}. Needs WCAG {need_wcag:g} and Lc {fail_lc}.")
            elif not node["disabled"] and lc < warn_lc:
                flag("WEAK_CONTRAST", f"Lc {lc:g} passes the floor but reads weak. Aim for {warn_lc}.")
            declared = css_rgb(node["color"])
            if declared and node["opacity"] >= 0.99 and not node["svg"] and not node["placeholder"] and delta_e(declared, fg) > 15:
                flag("CSS_MISMATCH", f"CSS says {to_hex(declared)} but the screen shows {to_hex(fg)}.")
    if node["clip"]:
        if node["truncated"]:
            flag("TRUNCATED", f"text ellipsized at the {node['clip']}.")
        else:
            flag("CLIPPED", f"text cut off at the {node['clip']}.")
    if node["overflow"]:
        flag("OVERFLOW", f"text runs past the {node['overflow']} of its surface.")
    if tokens:
        for label, color in (("fill", fill), ("text", from_hex(facts["text"]["fg"]) if "text" in facts else None)):
            if color:
                name, value = min(tokens.items(), key=lambda kv: delta_e(color, from_hex(kv[1])))
                if delta_e(color, from_hex(value)) > 2.3:
                    flag("OFF_TOKEN", f"{label} {to_hex(color)} is not a token. Nearest is {name} {value}.")
    return facts, issues


def audit_spacing(nodes):
    """DOM boxes are exact, so these checks need no pixel guessing or text tolerance."""
    pt = lambda v: round(v, 1)
    by_parent = collections.defaultdict(list)
    for n in nodes:
        if n["parent"] is not None:
            by_parent[n["parent"]].append(n)

    def flag(node, code, text):
        node["issues"].append({"code": code, "level": "FAIL" if code in FAIL_CODES else "warn", "text": text})

    for parent, kids in by_parent.items():
        solid = [k for k in kids if (k["bg"] or k["border"] or k["shadow"] or k["control"]) and k["flow"] and not k["covered"]]
        for miss in near_misses(solid, 3, pt, floor=1):
            a = next(k for k in solid if box(k) == miss["a"])
            b = next(k for k in solid if box(k) == miss["b"])
            span = "h" if miss["edge"] in ("top", "bottom") else "w"
            if abs(a[span] - b[span]) <= 1:  # Different sizes are usually centered on purpose.
                flag(b, "DRIFT", f"{miss['edge']} edge is {miss['off_pt']:g}px off {a['sel']}.")
        same_kind = collections.defaultdict(list)
        for k in solid:
            same_kind[k["kind"]].append(k)  # Modifier classes stay twins: .card.a and .card.b.
        for group in (g for kind in same_kind.values() for g in twin_groups(kind, 1)):
            for row in uneven_gaps(group, 1, pt):
                flag(group[-1], "UNEVEN_GAPS", "gaps " + " / ".join("%g" % g for g in row["gaps_pt"]) + f"px across {len(group)} {group[0]['sel']}.")
            pads = []
            for b in group:
                inner = [(k["x"], k["y"], k["y"] + k["h"]) for k in by_parent.get(b["i"], [])] + [(t[0], t[1], t[1] + t[3]) for t in b["text"]]
                if inner:
                    tall = round(max(i[2] for i in inner) - min(i[1] for i in inner))
                    pads.append((b, min(i[0] for i in inner) - b["x"], min(i[1] for i in inner) - b["y"], tall))
            if len(pads) >= 2:
                for index, side in ((1, "left"), (2, "top")):
                    usual = collections.Counter(round(p[index], 1) for p in pads).most_common(1)[0][0]
                    same = collections.Counter(p[3] for p in pads).most_common(1)[0][0]
                    for pad in pads:
                        fair = not pad[0]["centered"] if index == 1 else pad[3] == same
                        if abs(pad[index] - usual) > 1.5 and fair:
                            flag(pad[0], "PADDING_DRIFT", f"{side} padding {pad[index]:g}px, its twins use {usual:g}px.")
    texts = [n for n in nodes if n["text"] and not n["covered"]]
    for i, a in enumerate(texts):
        for b in texts[i + 1:]:
            hit = any(min(p[0] + p[2], q[0] + q[2]) - max(p[0], q[0]) > 2 and min(p[1] + p[3], q[1] + q[3]) - max(p[1], q[1]) > 2
                      for p in a["text"] for q in b["text"])
            if hit:
                flag(b, "TEXT_OVERLAP", f"text collides with {a['sel']}.")


def gaps_for(node, nodes):
    kids = [n for n in nodes if n["parent"] == node["i"]]
    bits = []
    if kids:
        bits.append("pad L%g T%g R%g B%g" % (round(min(k["x"] for k in kids) - node["x"], 1), round(min(k["y"] for k in kids) - node["y"], 1),
                                             round(node["x"] + node["w"] - max(k["x"] + k["w"] for k in kids), 1),
                                             round(node["y"] + node["h"] - max(k["y"] + k["h"] for k in kids), 1)))
    earlier = [n for n in nodes if n["parent"] == node["parent"] and n["i"] < node["i"]]
    if earlier:
        p = earlier[-1]
        if p["y"] + p["h"] <= node["y"] + 0.5:
            bits.append("gap %gpx below %s" % (round(node["y"] - p["y"] - p["h"], 1), f"#{p['tag_id']}" if "tag_id" in p else p["sel"]))
        elif p["x"] + p["w"] <= node["x"] + 0.5:
            bits.append("gap %gpx after %s" % (round(node["x"] - p["x"] - p["w"], 1), f"#{p['tag_id']}" if "tag_id" in p else p["sel"]))
    return bits


def pick_tags(nodes, limit):
    def level(n):
        return 0 if any(i["level"] == "FAIL" for i in n["issues"]) else 1 if n["issues"] else 2

    def signature(n):
        return (n["sel"], tuple(sorted(i["code"] for i in n["issues"])), json.dumps(n["facts"].get("text"), sort_keys=True), n["facts"].get("fill"))

    groups = collections.OrderedDict()
    for n in nodes:
        if n["measured"]:
            groups.setdefault(signature(n), []).append(n)
    leaders = []
    for members in groups.values():
        members[0]["count"] = len(members)
        leaders.append(members[0])
    must = [n for n in leaders if n.get("context") or n["depth"] == 1]
    ranked = sorted((n for n in leaders if n not in must),
                    key=lambda n: (level(n), not (n["bg"] or n["border"] or n["control"]), n["depth"], n["i"]))
    chosen = sorted(must + ranked[:max(0, limit - len(must))], key=lambda n: n["i"])
    for number, n in enumerate(chosen, start=1):
        n["tag_id"] = number
    return chosen, groups


def compare_landmarks(previous, current):
    before = {m["k"]: m for m in previous}
    moves = collections.OrderedDict()
    for m in current:
        old = before.get(m["k"])
        if not old:
            continue
        dx, dy = round(m["x"] - old["x"], 1), round(m["y"] - old["y"], 1)
        dw, dh = round(m["w"] - old["w"], 1), round(m["h"] - old["h"], 1)
        if dx or dy or dw or dh:
            moves.setdefault((dx, dy, dw, dh), []).append(m["sel"])
    return [{"moved_px": [k[0], k[1]], "resized_px": [k[2], k[3]], "count": len(v), "examples": sorted(set(v))[:3]}
            for k, v in sorted(moves.items(), key=lambda kv: -len(kv[1]))]


def key_elements(nodes):
    """sel@n: the nth element with that selector, which is stable while the edit adds none of that selector."""
    seen = collections.Counter()
    for n in nodes:
        seen[n["sel"]] += 1
        n["key"] = f"{n['sel']}@{seen[n['sel']]}"


def baseline_snapshot(nodes, surface):
    """What the clean render shows: its focus surface, text contrast per element, element counts per selector, and its FAILs."""
    return {"surface": to_hex(surface), "text": {n["key"]: n["facts"]["text"]["wcag"] for n in nodes if n["measured"] and "text" in n["facts"]},
            "counts": dict(collections.Counter(n["sel"] for n in nodes)),
            "fails": dict(collections.Counter(f"{n['sel']}|{i['code']}" for n in nodes for i in n["issues"] if i["level"] == "FAIL"))}


def compare_baseline(nodes, base):
    """Edits against the clean render. Text more than 5% dimmer fails even above the floor (no-mud gate B).
    A FAIL the clean render already had, up to its count per selector and code, is inherited and does not block.
    Returns (dimmer, inherited) counts."""
    counts = collections.Counter(n["sel"] for n in nodes)
    before = collections.defaultdict(list)
    for key, wcag in base["text"].items():
        before[key.rsplit("@", 1)[0]].append(wcag)
    dimmer = 0
    for n in nodes:
        if not (n["measured"] and "text" in n["facts"]) or n["sel"] not in before:
            continue
        # Same count: compare element to element. Otherwise indexes have shifted, so compare against the dimmest
        # element the selector had: a median would flag every quieter sibling (an unpressed button beside pressed
        # ones) the moment one element is added, and a wash that dims them all still drops below the old minimum.
        was = base["text"].get(n["key"]) if counts[n["sel"]] == base["counts"].get(n["sel"]) else min(before[n["sel"]])
        now = n["facts"]["text"]["wcag"]
        if was and was > 1.5 and now < was * DIMMER:
            n["issues"].append({"code": "TEXT_DIMMER", "level": "FAIL",
                                "text": f"WCAG {now}, was {was} before this change ({round(100 * (now / was - 1))}%)."})
            dimmer += 1
    left, inherited = collections.Counter(base["fails"]), 0
    for n in nodes:
        for issue in n["issues"]:
            mark = f"{n['sel']}|{issue['code']}"
            if issue["level"] == "FAIL" and issue["code"] != "TEXT_DIMMER" and left[mark] > 0:
                left[mark] -= 1
                issue["level"] = "inherited"
                inherited += 1
    return dimmer, inherited


def project_root(start=None):
    try:
        done = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True, cwd=start)
        if done.returncode == 0:
            return pathlib.Path(done.stdout.strip())
    except OSError:
        pass
    return pathlib.Path(start or ".").resolve()


def allow_list(root):
    """.eye-allow lines read: selector text | CODE or * | reason. A line with no reason waives nothing."""
    rules = []
    path = root / ".eye-allow"
    if path.exists():
        for line in path.read_text().splitlines():
            parts = [p.strip() for p in line.split("|")]
            if line.strip() and not line.startswith("#") and len(parts) == 3 and all(parts):
                rules.append(parts)
    return rules


def apply_allows(nodes, rules):
    waived = 0
    for n in nodes:
        for issue in n["issues"]:
            for selector, code, reason in rules:
                if selector in n["sel"] and code in ("*", issue["code"]) and issue["level"] == "FAIL":
                    issue["level"] = "allowed"
                    issue["text"] += f" Allowed: {reason}"
                    waived += 1
    return waived


def draw_tags(crop, rows, offset, s):
    canvas = crop.copy()
    draw = ImageDraw.Draw(canvas)
    font = ImageFont.load_default(size=int(11 * s))
    tag_h, used = int(15 * s), []
    colors_by_state = {"FAIL": (255, 90, 90), "warn": (255, 196, 64), "ok": (90, 220, 140), "context": (150, 150, 158)}
    for row in rows:
        x, y, w, h = row["box"]
        x0, y0 = int(x * s) - offset[0], int(y * s) - offset[1]
        x1, y1 = int((x + w) * s) - offset[0], int((y + h) * s) - offset[1]
        color = colors_by_state[row["state"]]
        draw.rectangle((x0, y0, x1, y1), outline=color, width=max(1, int(s)))
        label = f"#{row['id']}"
        tag_w = int(font.getlength(label)) + int(6 * s)
        tx, ty = x0, max(0, y0 - tag_h)
        while any(abs(tx - ux) < tag_w + 2 and abs(ty - uy) < tag_h for ux, uy in used):
            tx += tag_w + 2
        used.append((tx, ty))
        draw.rectangle((tx, ty, tx + tag_w, ty + tag_h), fill=color)
        draw.text((tx + tag_w / 2, ty + tag_h / 2), label, fill=(0, 0, 0), font=font, anchor="mm")
    return canvas


def print_table(report):
    print(f"eye check  {report['url']}  focus {report['focus'] or 'page'}  {report['viewport']}@{report['scale']:g}x")
    seen = report["context"]["seen"]
    print(f"looked at  {seen['final_url']}  \"{seen['title']}\"" + (f"  matched {seen['matches']}" if seen["matches"] is not None else "")
          + (f"  text \"{seen['focus_text'][:80]}\"" if seen["focus_text"] else ""))
    for alarm in report["alarms"]:
        print(f"ALARM  {alarm}")
    proof = report["proof"]
    print(f"proof  {proof['feed'] or proof['html'] + '  (run eye serve for the live feed)'}")
    print(f"crops  {report['clean_crop']}  {report['tagged_crop']}")
    print(f"{report['verdict']}  checked {report['checked']}  fail {report['fails']}  warn {report['warns']}"
          + (f"  allowed {report['allowed']}" if report["allowed"] else ""))
    base = report["baseline"]
    if base["state"] == "compared":
        since = base["recorded"] if base["recorded"].startswith("--ref") else f"clean render of {base['recorded']}"
        print(f"baseline  {since}  dimmer {base['dimmer']}  inherited {base['inherited']} (shown, not blocking)")
    else:
        print(f"baseline  {base['state']}: {base['note']}")
    print()
    for row in report["rows"]:
        facts = row["facts"]
        count = f"  x{row['count']}" if row["count"] > 1 else ""
        size = "%gx%g" % (round(row["box"][2], 1), round(row["box"][3], 1))
        print(f"#{row['id']} {row['sel']}  {size}{count}  {row['state'] if row['state'] in ('FAIL', 'warn') else ''}".rstrip())
        line = []
        if "fill" in facts:
            line.append(f"fill {facts['fill']}" + (f" on {facts['behind']}  dE {facts['sep']}  edge {facts['edge']}" if "behind" in facts else ""))
        if line:
            print("   " + "  ".join(line))
        if "text" in facts:
            t = facts["text"]
            print(f"   text {t['fg']} on {t['bg']}  Lc {t['lc']:g}  WCAG {t['wcag']}")
        if row["spacing"]:
            print("   " + "  ".join(row["spacing"]))
        for issue in row["issues"]:
            print(f"   {issue['level'].upper()} {issue['code']}  {issue['text']}")
    for note in report["notes"]:
        print(f"note  {note}")
    outside = report.get("outside")
    if outside:
        print()
        print(f"OUTSIDE FOCUS  since the last run  {outside['changed_pct']:g}% of pixels changed")
        for move in outside["moves"][:6]:
            print(f"   {move['count']} moved {move['moved_px'][0]:+g},{move['moved_px'][1]:+g}px  resized {move['resized_px'][0]:+g},{move['resized_px'][1]:+g}px  {', '.join(move['examples'])}")


CHECK_PROMPT = """You are the senior product designer on this screen.

The first image is a clean crop of the area under work. The second is the same crop with numbered tags.
MEASURED is ground truth from the rendered pixels and DOM. Use its numbers. Never estimate a color or distance.
Cite the tag for every finding as region, such as "#3", or "frame" if it spans the crop.
Report what a designer would change: hierarchy, density, rhythm, grouping, emphasis, and fit with the brief.
Do not repeat FAIL rows unless your fix differs. An empty findings list is a valid answer.

BRIEF: {brief}

OWNER'S DESIGN BAR (judge against it; it overrides generic taste):
{bar}

MEASURED:
{measured}
"""
DESIGN_BAR = pathlib.Path(__file__).with_name("DESIGN_AGENT.md")


class Unreadable(Exception):
    """The page could not be opened, or the area under work is not on it."""


def open_page(context, url, args, height, shot_path, PlaywrightError):
    page = context.new_page()
    width = context.pages[0].viewport_size["width"]
    try:
        page.goto(url, wait_until="load", timeout=45000)
        try:
            page.wait_for_load_state("networkidle", timeout=4000)
        except PlaywrightError:
            pass  # Long-polling apps never go idle.
        if args.wait_for:
            page.wait_for_selector(args.wait_for, timeout=15000)
        page.add_style_tag(content="*,*::before,*::after{transition:none!important;animation:none!important;caret-color:transparent!important}")
        for selector in args.click or []:
            page.click(selector, timeout=10000)
        if args.focus:
            target = page.locator(args.focus).first
            try:
                target.wait_for(state="attached", timeout=10000)
            except PlaywrightError:
                raise Unreadable(f"no element matches {args.focus} on {url}")
            target.scroll_into_view_if_needed(timeout=10000)
            bounds = target.bounding_box()
            if bounds and bounds["height"] > height - 160:
                page.set_viewport_size({"width": width, "height": min(6000, int(bounds["height"]) + 240)})
                target.scroll_into_view_if_needed(timeout=10000)
        if args.hover:
            page.hover(args.hover, timeout=10000)
        page.evaluate("document.fonts.ready")
        survey = page.evaluate(SURVEY_JS, {"focus": args.focus, "cap": 400})
        page.screenshot(path=str(shot_path), caret="hide")
        # What the page really was: a redirect to a login screen or a selector that matched the wrong
        # element is the classic "checked the wrong thing for hours". The proof leads with these facts.
        seen = {"final_url": page.url, "title": page.title(), "matches": None, "focus_text": None}
        if args.focus:
            seen["matches"] = page.locator(args.focus).count()
            # A field shows its value or placeholder, an image its alt: innerText alone calls a labelled search box "no text".
            shown = page.locator(args.focus).first.evaluate(
                "el => el.innerText || el.value || el.placeholder || el.getAttribute('aria-label') || el.alt || el.title || ''", timeout=5000)
            seen["focus_text"] = " ".join(shown.split())[:240]
        survey["seen"] = seen
    except PlaywrightError as err:
        raise Unreadable(f"could not read {url}: {str(err).splitlines()[0]}")
    finally:
        page.close()
    if survey.get("error"):
        raise Unreadable(survey["error"])
    return survey


def audit_page(survey, arr, scale, tokens):
    nodes = survey["nodes"]
    by_parent = collections.defaultdict(list)
    for n in nodes:
        n["issues"], n["facts"] = [], {}
        by_parent[n["parent"]].append(n)
    for n in nodes:
        n["measured"] = on_screen(n, scale, arr.shape) and not n["covered"]
        if n["measured"]:
            n["facts"], n["issues"] = audit_node(arr, n, by_parent[n["i"]], scale, tokens)
    audit_spacing(nodes)
    return nodes


def focus_rect(survey, scale, shape, pad):
    fx, fy, fw, fh = survey["focusBox"]
    return px_rect((fx - pad, fy - pad, fw + pad * 2, fh + pad * 2), scale, shape) or (0, 0, shape[1], shape[0])


def surface_of(arr, box_px):
    x0, y0, x1, y1 = box_px
    return dominant(arr[y0:y1, x0:x1])


def run_check(args):
    try:
        from playwright.sync_api import Error as PlaywrightError, sync_playwright
    except ImportError:
        print(f"eye check needs playwright: run {__file__} directly, or pip install playwright==1.58.0", file=sys.stderr)
        return 2
    root = project_root()
    out = pathlib.Path(args.out) if args.out else root / "eye_out"
    (out / "runs").mkdir(parents=True, exist_ok=True)
    # Screenshots must never ride along with a `git add -A` in whatever repo the agent ran in.
    if not (out / ".gitignore").exists():
        (out / ".gitignore").write_text("*\n")
    as_url = lambda v: v if re.match(r"[a-z]+://", v) else pathlib.Path(v).resolve().as_uri()
    url, ref_url = as_url(args.url), as_url(args.ref) if args.ref else None
    width, height = (int(v) for v in args.viewport.lower().split("x"))
    scale = args.scale
    key = hashlib.sha1("|".join(map(str, (url, ref_url, args.focus, args.viewport, scale, args.click, args.hover, args.dark))).encode()).hexdigest()[:10]
    shot_path, ref_path = out / "shot.png", out / "ref.png"
    proxy = os.environ.get("EYE_PROXY")
    # Setup failures must exit 2 (unverified), not escape as a traceback whose exit 1 reads as a FAIL.
    if args.storage_state and not pathlib.Path(args.storage_state).is_file():
        print(f"eye check: --storage-state {args.storage_state} does not exist", file=sys.stderr)
        return 2
    with sync_playwright() as pw:
        try:
            browser = pw.chromium.launch(proxy={"server": proxy} if proxy else None)
        except PlaywrightError as err:
            print(f"eye check could not start Chromium: {str(err).splitlines()[0]}\n  fix: uvx playwright@1.58.0 install chromium", file=sys.stderr)
            return 2
        context = browser.new_context(viewport={"width": width, "height": height}, device_scale_factor=scale,
                                      color_scheme="dark" if args.dark else "light", ignore_https_errors=True, bypass_csp=True,
                                      storage_state=args.storage_state)
        keeper = context.new_page()  # Holds the context's viewport while pages come and go.
        ref_survey = None
        try:
            survey = open_page(context, url, args, height, shot_path, PlaywrightError)
            if ref_url:
                ref_survey = open_page(context, ref_url, args, height, ref_path, PlaywrightError)
        except Unreadable as err:
            print(f"eye check: {err}", file=sys.stderr)
            browser.close()
            return 2
        keeper.close()
        browser.close()
    shot = Image.open(shot_path).convert("RGB")
    arr = np.asarray(shot)
    tokens = flatten_tokens(json.loads(pathlib.Path(args.tokens).read_text())) if args.tokens else None
    nodes = audit_page(survey, arr, scale, tokens)
    offscreen = sum(1 for n in nodes if not on_screen(n, scale, arr.shape))
    covered = sum(1 for n in nodes if n["covered"])
    surface = surface_of(arr, focus_rect(survey, scale, arr.shape, 0))
    notes = []
    if survey["scrollW"] > survey["innerW"] + 1:
        next(n for n in nodes if not n.get("context"))["issues"].append(
            {"code": "PAGE_OVERFLOW", "level": "FAIL", "text": f"page is {survey['scrollW']}px wide in a {survey['innerW']}px viewport."})
    key_elements(nodes)
    dirty = changed_ui_files(root, [p.strip() for p in os.environ.get("EYE_UI", UI_DEFAULT).split(",") if p.strip()])
    base_file = out / "runs" / f"{key}.base.json"
    ref_surface = None
    if ref_survey:
        # An explicit --ref is the baseline whatever the tree looks like: the page before the change, rendered the same way.
        ref_arr = np.asarray(Image.open(ref_path).convert("RGB"))
        ref_nodes = audit_page(ref_survey, ref_arr, scale, None)
        key_elements(ref_nodes)
        base = baseline_snapshot(ref_nodes, surface_of(ref_arr, focus_rect(ref_survey, scale, ref_arr.shape, 0)))
        dimmer, inherited = compare_baseline(nodes, base)
        ref_surface = from_hex(base["surface"])
        baseline = {"state": "compared", "recorded": f"--ref {args.ref}", "dimmer": dimmer, "inherited": inherited}
    elif dirty == []:
        # A clean tree renders the committed state, so only it may become the baseline: an agent cannot
        # re-baseline mid-edit to turn its own faults into inherited ones.
        base_file.write_text(json.dumps({"time": time.time(), **baseline_snapshot(nodes, surface)}))
        shot.save(out / "runs" / f"{key}.base.png")
        baseline = {"state": "recorded", "note": "clean tree: this render is what later edits are compared against"}
    elif base_file.exists():
        base = json.loads(base_file.read_text())
        dimmer, inherited = compare_baseline(nodes, base)
        ref_surface = from_hex(base["surface"]) if base.get("surface") else None
        recorded = time.strftime("%Y-%m-%d %H:%M", time.localtime(base["time"]))
        baseline = {"state": "compared", "recorded": recorded, "dimmer": dimmer, "inherited": inherited}
    else:
        baseline = {"state": "none", "note": "not a git repo, every FAIL counts" if dirty is None else
                    f"no clean render on record and {len(dirty)} UI files already changed, so every FAIL counts. "
                    "Check before editing next time, pass --ref, or commit and check again."}
    wash = judge_wash(surface, ref_surface, tokens)
    if wash:
        next(n for n in nodes if not n.get("context"))["issues"].append({"code": "WASH", "level": wash[0], "text": wash[1]})
    waived = apply_allows(nodes, allow_list(root))
    chosen, groups = pick_tags(nodes, args.limit)
    rows = []
    for n in chosen:
        state = "FAIL" if any(i["level"] == "FAIL" for i in n["issues"]) else "warn" if any(i["level"] in ("warn", "inherited") for i in n["issues"]) else "context" if n.get("context") else "ok"
        rows.append({"id": n["tag_id"], "sel": n["sel"], "box": box(n), "state": state, "count": n.get("count", 1),
                     "facts": n["facts"], "issues": n["issues"], "spacing": gaps_for(n, nodes), "context": bool(n.get("context"))})
    leaders = [v[0] for v in groups.values()]
    failing = [n for n in leaders if any(i["level"] == "FAIL" for i in n["issues"])]
    warning = [n for n in leaders if any(i["level"] in ("warn", "inherited") for i in n["issues"]) and n not in failing]
    hidden = [n for n in failing + warning if "tag_id" not in n]
    if hidden:
        notes.append(f"{len(hidden)} flagged elements did not fit in --limit {args.limit}. Narrow --focus. See report.json.")
    if offscreen:
        notes.append(f"{offscreen} elements were off-screen and not checked.")
    if covered:
        notes.append(f"{covered} elements were covered by something on top and not checked.")
    fx, fy, fw, fh = survey["focusBox"]
    pad = 80 if args.focus else 0
    crop_box = px_rect((fx - pad, fy - pad, fw + pad * 2, fh + pad * 2), scale, arr.shape) or (0, 0, shot.width, shot.height)
    clean = shot.crop(crop_box)
    clean.save(out / "clean-crop.png")
    tagged_rows = [r for r in rows if not r["context"]]
    tagged = draw_tags(clean, tagged_rows, crop_box[:2], scale)
    tagged.save(out / "tagged-crop.png")
    run_file, last_png = out / "runs" / f"{key}.json", out / "runs" / f"{key}.png"
    outside = None
    if run_file.exists() and last_png.exists():
        previous = json.loads(run_file.read_text())
        old = Image.open(last_png).convert("RGB")
        if old.size == shot.size:
            delta = np.abs(np.asarray(old).astype(np.int16) - arr.astype(np.int16)).max(axis=2) > 6
            delta[crop_box[1]:crop_box[3], crop_box[0]:crop_box[2]] = False
            moves = compare_landmarks(previous["landmarks"], survey["landmarks"])
            if moves or delta.any():
                outside = {"changed_pct": round(100 * float(delta.mean()), 2), "moves": moves}
    run_file.write_text(json.dumps({"landmarks": survey["landmarks"]}))
    shot.save(last_png)
    fail_lines = [f"{n['sel']}: {i['code']} {i['text']}" for n in failing for i in n["issues"] if i["level"] == "FAIL"]
    report = {"url": url, "ref": ref_url, "focus": args.focus, "viewport": f"{width}x{height}", "scale": scale,
              "verdict": "FAIL" if failing else "PASS", "checked": sum(1 for n in nodes if n["measured"]),
              "fails": len(failing), "warns": len(warning), "allowed": waived, "baseline": baseline, "rows": rows, "notes": notes,
              "surface": {"now": to_hex(surface), "ref": to_hex(ref_surface) if ref_surface else None, "chroma": round(chroma(surface), 1)},
              "clean_crop": str(out / "clean-crop.png"), "tagged_crop": str(out / "tagged-crop.png"), "outside": outside,
              "all_flags": [{"sel": n["sel"], "count": n.get("count", 1), "issues": n["issues"]} for n in failing + warning]}
    if args.review:
        measured = json.dumps({k: report[k] for k in ("rows", "outside", "notes", "surface")}, separators=(",", ":"))
        bar = DESIGN_BAR.read_text() if DESIGN_BAR.exists() else "(none on file)"
        prompt = CHECK_PROMPT.format(brief=args.brief or "(none)", bar=bar, measured=measured)
        images = [("Clean crop", clean), ("Tagged crop", tagged)]
        with ThreadPoolExecutor(2) as pool:
            jobs = [pool.submit(call, images, prompt, FINDINGS_SCHEMA, "ui_check") for call in (call_openai, call_gemini)]
            answers = [job.result() for job in jobs]
        report["findings"] = merge_findings(answers)
        report["models"] = answers
    before = None
    if ref_survey:
        before_img = Image.open(ref_path).convert("RGB")
        rx, ry, rw, rh = ref_survey["focusBox"]
        before = before_img.crop(px_rect((rx - pad, ry - pad, rw + pad * 2, rh + pad * 2), scale, ref_arr.shape) or (0, 0, before_img.width, before_img.height))
    elif baseline["state"] == "compared" and (out / "runs" / f"{key}.base.png").exists():
        before_img = Image.open(out / "runs" / f"{key}.base.png").convert("RGB")
        if before_img.size == shot.size:
            before = before_img.crop(crop_box)
    steps = ([f"waited for {args.wait_for}"] if args.wait_for else []) + [f"clicked {c}" for c in args.click or []] \
        + ([f"hovered {args.hover}"] if args.hover else []) + (["dark mode"] if args.dark else []) \
        + (["logged in via --storage-state"] if args.storage_state else [])
    report["context"] = {"seen": survey["seen"], "ref_seen": ref_survey["seen"] if ref_survey else None, "git": git_facts(root), "steps": steps, "host": socket_host(),
                         "cwd": os.getcwd(), "time": time.strftime("%Y-%m-%d %H:%M:%S")}
    focus_px = px_rect(tuple(survey["focusBox"]), scale, arr.shape) if args.focus else None
    proof_dir, entry = write_proof(out, report, shot, clean, tagged, before, nodes, crop_box, focus_px, scale)
    report["proof"] = {"html": str(proof_dir / "proof.html"), "png": str(proof_dir / "proof.png"), "feed": feed_url(entry), "entry": entry}
    (out / "report.json").write_text(json.dumps(report, indent=2))
    state_path = out / "state.json"
    state = json.loads(state_path.read_text()) if state_path.exists() else {"checks": {}}
    state["checks"][key] = {"time": time.time(), "url": url, "focus": args.focus, "fails": fail_lines}
    state["checks"] = {k: v for k, v in state["checks"].items() if time.time() - v["time"] < 7 * 86400}
    state_path.write_text(json.dumps(state, indent=2))
    if args.json:
        json.dump(report, sys.stdout, indent=2)
        print()
    else:
        print_table(report)
        for finding in report.get("findings", []):
            tick = "CONFIRMED" if finding["confirmed"] else "one model"
            print(f"\n{tick} {finding['severity']} {finding['region']} {finding['category']}")
            for note in finding["notes"]:
                print(f"   {note['model']}: {note['what']} Fix: {note['fix']}")
        for answer in report.get("models", []):
            if answer.get("error"):
                print(f"model error  {answer['model']}: {answer['error']}")
    return 1 if failing else 0


# ---------------------------------------------------------------- proof: show what was seen and decided
# A verdict nobody can see is a verdict nobody can trust. Every check writes a proof: where it looked
# (the whole page with the focus box), what state the page was in (final URL, title, how many elements
# the selector matched, the focused element's own text), what it saw (now, before, coverage), and why it
# decided each row (the element cut from the real pixels, fill-on-behind swatches, text samples, and the
# exact images the models received). Proofs land in a feed that `eye serve` shows live on the tailnet.

FEED = pathlib.Path(os.environ.get("EYE_FEED", pathlib.Path.home() / ".eye" / "feed"))
SERVE_FILE = FEED.parent / "serve.json"
FEED_KEEP = 300
STATE_COLORS = {"FAIL": (255, 90, 90), "warn": (242, 169, 59), "ok": (46, 196, 182), "context": (150, 150, 158), "skipped": (110, 110, 118)}


def socket_host():
    return os.uname().nodename.split('.')[0]


def git_facts(root):
    """Branch, HEAD and uncommitted UI files of the tree eye ran in, or None outside git."""
    run = lambda *a: subprocess.run(["git", *a], capture_output=True, text=True, cwd=root)
    head = run("rev-parse", "--short", "HEAD")
    if head.returncode != 0:
        return None
    dirty = changed_ui_files(root, [p.strip() for p in os.environ.get("EYE_UI", UI_DEFAULT).split(",") if p.strip()]) or []
    return {"root": str(root), "branch": run("branch", "--show-current").stdout.strip(), "head": head.stdout.strip(),
            "dirty_ui": dirty[:12], "dirty_count": len(dirty)}


def page_view(shot, crop_box, focus_px, width=1400):
    """The whole page, shrunk, with everything outside the checked area dimmed and the focus boxed."""
    k = min(1.0, width / shot.width, 2400 / shot.height)
    view = shot.resize((max(1, int(shot.width * k)), max(1, int(shot.height * k))), Image.LANCZOS)
    dim = Image.new("RGB", view.size, (0, 0, 0))
    mask = Image.new("L", view.size, 150)
    cx0, cy0, cx1, cy1 = (int(v * k) for v in crop_box)
    ImageDraw.Draw(mask).rectangle((cx0, cy0, cx1, cy1), fill=0)
    view = Image.composite(dim, view, mask)
    draw = ImageDraw.Draw(view)
    if focus_px:
        fx0, fy0, fx1, fy1 = (int(v * k) for v in focus_px)
        draw.rectangle((fx0, fy0, fx1, fy1), outline=(242, 169, 59), width=3)
    return view


def coverage_view(clean, nodes, crop_box, scale):
    """Every element the audit measured inside the crop, outlined by verdict. Grey = covered, not measured."""
    canvas = clean.copy()
    draw = ImageDraw.Draw(canvas)
    for n in nodes:
        r = px_rect((n["x"], n["y"], n["w"], n["h"]), scale, (10 ** 6, 10 ** 6))
        if not r:
            continue
        x0, y0, x1, y1 = r[0] - crop_box[0], r[1] - crop_box[1], r[2] - crop_box[0], r[3] - crop_box[1]
        if x1 < 0 or y1 < 0 or x0 > canvas.width or y0 > canvas.height:
            continue
        levels = {i["level"] for i in n.get("issues", [])}
        state = "skipped" if not n.get("measured") else "FAIL" if "FAIL" in levels else "warn" if levels else "ok"
        draw.rectangle((x0, y0, x1, y1), outline=STATE_COLORS[state], width=1 if state in ("ok", "skipped") else 2)
    return canvas


def chip(shot, row, scale, side=300):
    """The element itself, cut from the screenshot with a little context and enlarged without smoothing."""
    x, y, w, h = row["box"]
    m = 6
    r = px_rect((x - m, y - m, w + 2 * m, h + 2 * m), scale, (shot.height, shot.width))
    if not r:
        return None
    piece = shot.crop(r)
    k = max(1, min(4, int(side / max(piece.width, piece.height, 1)) or 1))
    piece = piece.resize((piece.width * k, piece.height * k), Image.NEAREST)
    if max(piece.size) > side * 2:
        f = side * 2 / max(piece.size)
        piece = piece.resize((max(1, int(piece.width * f)), max(1, int(piece.height * f))), Image.LANCZOS)
    return piece


def composite(report, view, tagged):
    """One PNG an agent can open and a human can glance at: banner, where it looked, what it flagged."""
    W = 1400
    fit = lambda im, cap: im.resize((int(im.width * min(1, W / im.width, cap / im.height)), int(im.height * min(1, W / im.width, cap / im.height))), Image.LANCZOS)
    a, b = fit(view, 1100), fit(tagged, 1500)
    banner_h = 86
    out = Image.new("RGB", (W, banner_h + a.height + b.height + 24), (8, 9, 11))
    draw = ImageDraw.Draw(out)
    big, small = ImageFont.load_default(size=26), ImageFont.load_default(size=16)
    ok = report["verdict"] == "PASS"
    draw.rectangle((0, 0, 120, banner_h), fill=STATE_COLORS["ok"] if ok else STATE_COLORS["FAIL"])
    draw.text((60, banner_h / 2), report["verdict"], fill=(0, 0, 0), font=big, anchor="mm")
    seen = report["context"]["seen"]
    draw.text((136, 14), f"{report['focus'] or 'whole page'}   fail {report['fails']}  warn {report['warns']}  checked {report['checked']}", fill=(232, 230, 227), font=big)
    draw.text((136, 52), f"{seen['final_url']}   {report['viewport']}@{report['scale']:g}x   {time.strftime('%H:%M:%S')}", fill=(163, 167, 174), font=small)
    out.paste(a, (0, banner_h + 8))
    out.paste(b, (0, banner_h + a.height + 16))
    return out


def context_alarms(report):
    """Facts about the page that mean the check may have looked at the wrong thing."""
    seen, alarms = report["context"]["seen"], []
    # Host and path only: apps rewrite their own query and hash (history.replaceState), a redirect changes the page.
    where = lambda u: urllib.parse.urlsplit(u)[:3]
    # The --ref page is the baseline: if it is a login wall or the wrong element, every comparison is against it.
    for label, asked, page in (("", report["url"], seen), ("--ref ", report["ref"], report["context"]["ref_seen"])):
        if not page:
            continue
        if where(page["final_url"]) != where(asked):
            alarms.append(f"{label}Redirected: asked for {asked}, rendered {page['final_url']}.")
        if page["matches"] and page["matches"] > 1:
            alarms.append(f"{label}--focus {report['focus']} matched {page['matches']} elements; only the first was checked.")
    if report["focus"] and not seen["focus_text"]:
        alarms.append("The focused element has no visible text. Confirm it is the area you meant.")
    git = report["context"]["git"]
    if git and git["dirty_count"] and report["baseline"]["state"] == "none":
        alarms.append(f"{git['dirty_count']} UI files uncommitted and no baseline: every FAIL counts against this change.")
    return alarms


def esc(v):
    return html.escape(str(v), quote=True)


PROOF_CSS = """
:root{--void:#08090b;--panel:#1f232a;--raised:#353b45;--ink:#e8e6e3;--muted:#c2c6cc;--amber:#f2a93b;--teal:#2ec4b6;--red:#ff5a5a}
*{box-sizing:border-box}body{margin:0;background:var(--void);color:var(--ink);font:14px/1.45 ui-sans-serif,system-ui,-apple-system,"Segoe UI",sans-serif}
header{display:flex;gap:16px;align-items:stretch;background:var(--panel);border-bottom:1px solid var(--raised)}
.verdict{display:flex;align-items:center;padding:0 22px;font:700 22px/1 ui-monospace,Menlo,monospace;color:#000}
.verdict.PASS{background:var(--teal)}.verdict.FAIL{background:var(--red)}
.head{padding:12px 0;min-width:0}.head h1{margin:0;font-size:18px}.head .sub{color:var(--muted);font:12px ui-monospace,Menlo,monospace;overflow-wrap:anywhere}
main{padding:16px;display:grid;gap:16px;max-width:1500px}
section{background:var(--panel);border-radius:8px;padding:14px}
h2{margin:0 0 10px;font-size:13px;letter-spacing:.08em;text-transform:uppercase;color:var(--amber)}
.alarm{background:#4a1d1d;border-left:4px solid var(--red);padding:10px 12px;border-radius:6px;margin-bottom:8px;font-weight:600}
dl{display:grid;grid-template-columns:max-content 1fr;gap:4px 14px;margin:0;font:12px ui-monospace,Menlo,monospace}
dt{color:var(--muted)}dd{margin:0;overflow-wrap:anywhere}
img{max-width:100%;display:block;border-radius:4px}
.pair{display:grid;grid-template-columns:1fr 1fr;gap:12px}.pair figure{margin:0}
figcaption{color:var(--muted);font-size:12px;margin:0 0 6px}
.tabs{display:flex;gap:6px;margin-bottom:10px}.tabs button{background:var(--raised);color:var(--ink);border:0;border-radius:6px;padding:6px 12px;font:inherit;cursor:pointer}
.tabs button[aria-pressed=true]{background:var(--amber);color:#000;font-weight:700}
.row{display:grid;grid-template-columns:minmax(120px,300px) 1fr;gap:14px;padding:12px 0;border-top:1px solid var(--raised)}
.row:first-of-type{border-top:0}
.tag{display:inline-block;min-width:34px;text-align:center;padding:1px 6px;border-radius:4px;font:700 12px ui-monospace,Menlo,monospace;color:#000;margin-right:8px}
.tag.FAIL{background:var(--red)}.tag.warn{background:var(--amber)}.tag.ok{background:var(--teal)}.tag.context{background:#96969e}
.sel{font:13px ui-monospace,Menlo,monospace;overflow-wrap:anywhere}
.issue{margin:6px 0 0;font-size:13px}.issue b{font-family:ui-monospace,Menlo,monospace}
.issue.FAIL b{color:var(--red)}.issue.warn b,.issue.inherited b{color:var(--amber)}.issue.inherited{color:var(--muted)}
.sw{display:flex;gap:10px;flex-wrap:wrap;margin-top:8px;font:12px ui-monospace,Menlo,monospace}
.swatch{display:flex;align-items:center;gap:8px;background:var(--raised);padding:6px 8px;border-radius:6px}
.blk{width:44px;height:28px;border-radius:4px;box-shadow:inset 0 0 0 1px rgba(255,255,255,.25)}
.nest{display:flex;align-items:center;justify-content:center;width:64px;height:40px;border-radius:4px}
.nest i{display:block;width:36px;height:20px;border-radius:3px}
.text{padding:4px 10px;border-radius:4px;font:600 15px ui-sans-serif,system-ui,sans-serif}
.finding{padding:10px 0;border-top:1px solid var(--raised)}.finding .who{color:var(--muted);font-size:12px}
.legend span{margin-right:14px;font-size:12px}.legend i{display:inline-block;width:10px;height:10px;margin-right:5px;border-radius:2px}
@media (max-width:820px){.pair,.row{grid-template-columns:1fr}}
"""

PROOF_JS = """
document.querySelectorAll('.tabs').forEach(t=>t.addEventListener('click',e=>{const b=e.target.closest('button');if(!b)return;
t.querySelectorAll('button').forEach(x=>x.setAttribute('aria-pressed',x===b));document.getElementById(t.dataset.img).src=b.dataset.src;}));
"""


def proof_html(report, files, alarms):
    seen, git = report["context"]["seen"], report["context"]["git"]
    base = report["baseline"]
    base_line = (f"compared with {base['recorded']}: {base['dimmer']} texts dimmer, {base['inherited']} FAILs inherited"
                 if base["state"] == "compared" else f"{base['state']}: {base['note']}")
    steps = report["context"]["steps"]
    facts = [("asked for", report["url"]), ("rendered", seen["final_url"]), ("title", seen["title"] or "(none)"),
             ("focus", report["focus"] or "whole page"), ("matched", seen["matches"] if seen["matches"] is not None else "n/a"),
             ("focus text", seen["focus_text"] or "(no text)"), ("state", ", ".join(steps) or "loaded, nothing clicked"),
             ("viewport", f"{report['viewport']} @{report['scale']:g}x"), ("baseline", base_line),
             ("coverage", f"{report['checked']} measured · " + " · ".join(report["notes"]) if report["notes"] else f"{report['checked']} measured"),
             ("tree", f"{git['root']} {git['branch']}@{git['head']} · {git['dirty_count']} uncommitted UI files" + (f": {', '.join(git['dirty_ui'])}" if git["dirty_ui"] else "") if git else "not a git repo"),
             ("ran", f"{report['context']['host']} {report['context']['cwd']} {report['context']['time']}")]
    parts = [f"<!doctype html><html lang=en><head><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
             f"<title>eye {esc(report['verdict'])} {esc(report['focus'] or '')}</title><style>{PROOF_CSS}</style></head><body>",
             f"<header><div class='verdict {esc(report['verdict'])}'>{esc(report['verdict'])}</div><div class=head>"
             f"<h1>{esc(report['focus'] or 'whole page')} · fail {report['fails']} · warn {report['warns']}</h1>"
             f"<div class=sub>{esc(seen['final_url'])} · {esc(report['context']['time'])}</div></div></header><main>"]
    if alarms:
        parts.append("<section><h2>Check these first</h2>" + "".join(f"<div class=alarm>{esc(a)}</div>" for a in alarms) + "</section>")
    parts.append("<section><h2>Where it looked</h2><div class=pair><figure><figcaption>Whole page. Dimmed = outside the checked area. Amber = --focus.</figcaption>"
                 f"<img src='{files['page']}' alt='whole page with focus box'></figure><dl>"
                 + "".join(f"<dt>{esc(k)}</dt><dd>{esc(v)}</dd>" for k, v in facts) + "</dl></div></section>")
    tabs = [("Tagged", files["tagged"]), ("Clean", files["clean"]), ("Coverage", files["coverage"])]
    if files.get("before"):
        tabs.insert(1, ("Before", files["before"]))
    parts.append("<section><h2>What it saw</h2><div class=tabs data-img=seen>"
                 + "".join(f"<button type=button aria-pressed={'true' if i == 0 else 'false'} data-src='{src}'>{esc(name)}</button>" for i, (name, src) in enumerate(tabs))
                 + "</div><div class=legend><span><i style='background:#ff5a5a'></i>FAIL</span><span><i style='background:#f2a93b'></i>warn</span>"
                 "<span><i style='background:#2ec4b6'></i>measured, fine</span><span><i style='background:#6e6e76'></i>covered, not measured</span></div>"
                 f"<img id=seen src='{files['tagged']}' alt='checked area'></section>")
    if files.get("before"):
        parts.append(f"<section><h2>Before and now</h2><div class=pair><figure><figcaption>Before ({esc(base.get('recorded', ''))})</figcaption>"
                     f"<img src='{files['before']}' alt=before></figure><figure><figcaption>Now</figcaption><img src='{files['clean']}' alt=now></figure></div></section>")
    rows = [r for r in report["rows"] if not r["context"]]
    flagged = [r for r in rows if r["state"] in ("FAIL", "warn")] or rows[:6]
    parts.append(f"<section><h2>What it decided · {len(flagged)} of {len(rows)} tags</h2>")
    for r in flagged:
        f = r["facts"]
        sw = []
        if "behind" in f:
            sw.append(f"<span class=swatch><span class=nest style='background:{f['behind']}'><i style='background:{f['fill']}'></i></span>"
                      f"fill {f['fill']} on {f['behind']} · dE {f['sep']} · edge {f['edge']}</span>")
        elif "fill" in f:
            sw.append(f"<span class=swatch><span class=blk style='background:{f['fill']}'></span>fill {f['fill']}</span>")
        if "text" in f:
            t = f["text"]
            sw.append(f"<span class=swatch><span class=text style='color:{t['fg']};background:{t['bg']}'>Aa 12</span>"
                      f"{t['fg']} on {t['bg']} · Lc {t['lc']:g} · WCAG {t['wcag']}</span>")
        chip_img = files["chips"].get(r["id"])
        issues = "".join(f"<p class='issue {esc(i['level'])}'><b>{esc(i['level'].upper())} {esc(i['code'])}</b> {esc(i['text'])}</p>" for i in r["issues"])
        count = f" ×{r['count']}" if r["count"] > 1 else ""
        parts.append(f"<div class=row><div>{f'<img src={chr(39)}{chip_img}{chr(39)} alt=element>' if chip_img else ''}</div><div>"
                     f"<div><span class='tag {esc(r['state'])}'>#{r['id']}</span><span class=sel>{esc(r['sel'])}{count}</span></div>"
                     f"<div class=sw>{''.join(sw)}</div>{issues or '<p class=issue>No issue. Shown for context.</p>'}"
                     + (f"<p class=issue>{esc(' · '.join(r['spacing']))}</p>" if r["spacing"] else "") + "</div></div>")
    tagged_sels = {r["sel"] for r in rows}
    untagged = [f for f in report["all_flags"] if f["sel"] not in tagged_sels]
    if untagged:
        parts.append(f"<p class=issue><b>{len(untagged)} more flagged selectors, not tagged (over --limit):</b></p>")
        for f in untagged:
            parts.append(f"<div class=row><div></div><div><span class=sel>{esc(f['sel'])}{' ×' + str(f['count']) if f['count'] > 1 else ''}</span>"
                         + "".join(f"<p class='issue {esc(i['level'])}'><b>{esc(i['level'].upper())} {esc(i['code'])}</b> {esc(i['text'])}</p>" for i in f["issues"])
                         + "</div></div>")
    parts.append("</section>")
    if report.get("models"):
        parts.append("<section><h2>What the models said</h2><p class=issue>They received exactly two images: the Clean and Tagged crops above, plus the measured rows as JSON.</p>")
        for finding in report.get("findings", []):
            for note in finding["notes"]:
                parts.append(f"<div class=finding><span class='tag {'FAIL' if finding['confirmed'] else 'warn'}'>{esc(finding['region'])}</span>"
                             f"<b>{esc(finding['severity'])} {esc(finding['category'])}</b> {'(both models)' if finding['confirmed'] else '(one model)'}"
                             f"<div class=who>{esc(note['model'])}</div><p class=issue>{esc(note['what'])}</p><p class=issue><b>Fix</b> {esc(note['fix'])}</p></div>")
        for answer in report["models"]:
            if answer.get("error"):
                parts.append(f"<div class=alarm>{esc(answer['model'])} failed: {esc(answer['error'])}</div>")
        parts.append("</section>")
    parts.append(f"</main><script>{PROOF_JS}</script></body></html>")
    return "".join(parts)


def write_proof(out, report, shot, clean, tagged, before, nodes, crop_box, focus_px, scale):
    """Write out/proof/ (proof.html, proof.png and its images) and copy it into the live feed. Returns (dir, feed id)."""
    pdir = out / "proof"
    if pdir.exists():
        shutil.rmtree(pdir)
    (pdir / "chips").mkdir(parents=True)
    view = page_view(shot, crop_box, focus_px)
    view.save(pdir / "page.jpg", quality=88)
    clean.save(pdir / "clean.png")
    tagged.save(pdir / "tagged.png")
    coverage_view(clean, nodes, crop_box, scale).save(pdir / "coverage.png")
    files = {"page": "page.jpg", "clean": "clean.png", "tagged": "tagged.png", "coverage": "coverage.png", "chips": {}}
    if before is not None:
        before.save(pdir / "before.png")
        files["before"] = "before.png"
    for r in report["rows"]:
        if r["context"] or r["state"] not in ("FAIL", "warn"):
            continue
        piece = chip(shot, r, scale)
        if piece:
            piece.save(pdir / "chips" / f"{r['id']}.png")
            files["chips"][r["id"]] = f"chips/{r['id']}.png"
    alarms = context_alarms(report)
    report["alarms"] = alarms
    (pdir / "proof.html").write_text(proof_html(report, files, alarms))
    composite(report, view, tagged).save(pdir / "proof.png")
    git = report["context"]["git"]
    meta = {"time": time.time(), "verdict": report["verdict"], "fails": report["fails"], "warns": report["warns"],
            "focus": report["focus"], "url": report["context"]["seen"]["final_url"], "alarms": alarms,
            "repo": pathlib.Path(git["root"]).name if git else pathlib.Path(report["context"]["cwd"]).name,
            "head": git["head"] if git else None, "dirty": git["dirty_count"] if git else None, "host": report["context"]["host"]}
    (pdir / "meta.json").write_text(json.dumps(meta))
    entry = time.strftime("%Y%m%d-%H%M%S") + f"-{int(time.time() * 1000) % 1000:03d}-{os.getpid() % 10000}"
    FEED.mkdir(parents=True, exist_ok=True)
    shutil.copytree(pdir, FEED / entry)
    for old in sorted(p for p in FEED.iterdir() if p.is_dir())[:-FEED_KEEP]:
        shutil.rmtree(old)
    return pdir, entry


def feed_url(entry):
    """The live feed link for an entry, when `eye serve` is running on this machine; else None."""
    if not SERVE_FILE.exists():
        return None
    info = json.loads(SERVE_FILE.read_text())
    try:
        os.kill(info["pid"], 0)
    except (ProcessLookupError, PermissionError):
        return None
    return f"{info['url']}#{entry}"


FEED_HTML = """<!doctype html><html lang=en><head><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>eye feed</title><style>
:root{--void:#08090b;--panel:#1f232a;--raised:#353b45;--ink:#e8e6e3;--muted:#c2c6cc;--amber:#f2a93b;--teal:#2ec4b6;--red:#ff5a5a}
*{box-sizing:border-box}html,body{height:100%}body{margin:0;background:var(--void);color:var(--ink);font:14px/1.4 ui-sans-serif,system-ui,-apple-system,sans-serif;display:grid;grid-template-columns:340px 1fr}
aside{background:var(--panel);overflow:auto;border-right:1px solid var(--raised)}
.top{position:sticky;top:0;background:var(--panel);padding:12px 14px;border-bottom:1px solid var(--raised);display:flex;justify-content:space-between;align-items:center;gap:8px}
.top b{font:700 15px ui-monospace,Menlo,monospace;color:var(--amber)}
.top button{background:var(--raised);color:var(--ink);border:0;border-radius:6px;padding:6px 10px;font:inherit;cursor:pointer}
.top button[aria-pressed=true]{background:var(--teal);color:#000;font-weight:700}
.card{display:grid;grid-template-columns:64px 1fr;gap:10px;padding:10px 14px;border-bottom:1px solid var(--raised);cursor:pointer;color:inherit;text-decoration:none}
.card:hover{background:#2a2f37}.card[aria-current=true]{background:var(--raised);box-shadow:inset 4px 0 0 var(--amber)}
.card.new{animation:flash 1.6s}@keyframes flash{from{background:#5a4318}to{background:transparent}}
.thumb{width:64px;height:48px;object-fit:cover;object-position:top;border-radius:4px;background:#000}
.v{display:inline-block;font:700 11px ui-monospace,Menlo,monospace;padding:1px 6px;border-radius:4px;color:#000}
.v.PASS{background:var(--teal)}.v.FAIL{background:var(--red)}
.f{font:12px ui-monospace,Menlo,monospace;overflow-wrap:anywhere}.m{color:var(--muted);font-size:12px;overflow-wrap:anywhere}
.al{color:var(--red);font-size:12px;font-weight:600}
iframe{border:0;width:100%;height:100%;background:var(--void)}
.empty{padding:40px;color:var(--muted)}
@media (max-width:820px){body{grid-template-columns:1fr;grid-template-rows:40vh 60vh}aside{border-right:0;border-bottom:1px solid var(--raised)}}
</style></head><body><aside><div class=top><b>eye</b><span class=m id=count></span><button id=follow type=button aria-pressed=true>Follow latest</button></div><div id=list></div></aside>
<main><iframe id=view title="proof"></iframe><div class=empty id=empty>No checks yet. Run eye check; each one appears here within two seconds.</div></main>
<script>
let seen=new Set(),current=null,follow=true,first=true;
const ago=t=>{const s=Math.round(Date.now()/1000-t);return s<60?s+'s':s<3600?Math.round(s/60)+'m':Math.round(s/3600)+'h'};
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
function show(id){current=id;document.getElementById('view').src=id+'/proof.html';document.getElementById('empty').hidden=true;
  history.replaceState(null,'','#'+id);document.querySelectorAll('.card').forEach(c=>c.setAttribute('aria-current',c.dataset.id===id));}
document.getElementById('follow').onclick=e=>{follow=!follow;e.target.setAttribute('aria-pressed',follow);if(follow)tick();};
async function tick(){let items;try{items=await (await fetch('feed.json',{cache:'no-store'})).json()}catch(e){document.getElementById('count').textContent='server gone';return}
  const list=document.getElementById('list');
  list.innerHTML=items.map(i=>`<a class="card${!first&&!seen.has(i.id)?' new':''}" data-id="${i.id}" href="#${i.id}">
   <img class=thumb loading=lazy src="${i.id}/clean.png" alt="">
   <div><span class="v ${esc(i.verdict)}">${esc(i.verdict)}</span> <span class=m>${ago(i.time)} · fail ${i.fails} · warn ${i.warns}</span>
   <div class=f>${esc(i.focus||'whole page')}</div><div class=m>${esc(i.repo)}${i.head?'@'+esc(i.head):''}${i.dirty?' +'+i.dirty+' dirty':''} · ${esc(i.url)}</div>
   ${(i.alarms||[]).map(a=>`<div class=al>${esc(a)}</div>`).join('')}</div></a>`).join('');
  list.querySelectorAll('.card').forEach(c=>c.onclick=e=>{e.preventDefault();follow=false;document.getElementById('follow').setAttribute('aria-pressed',false);show(c.dataset.id)});
  document.getElementById('count').textContent=items.length+' checks';
  const fresh=items.filter(i=>!seen.has(i.id));items.forEach(i=>seen.add(i.id));
  const want=first&&location.hash.length>1?location.hash.slice(1):null;
  if(want)show(want);else if(items.length&&(follow&&(fresh.length||!current)))show(items[0].id);else if(current)show_mark();
  first=false;}
function show_mark(){document.querySelectorAll('.card').forEach(c=>c.setAttribute('aria-current',c.dataset.id===current));}
tick();setInterval(tick,2000);
</script></body></html>"""


def tailnet_ip():
    """This machine's Tailscale IPv4, or None."""
    for exe in ("tailscale", "/Applications/Tailscale.app/Contents/MacOS/Tailscale"):
        try:
            done = subprocess.run([exe, "ip", "-4"], capture_output=True, text=True, timeout=5)
        except (FileNotFoundError, subprocess.TimeoutExpired):
            continue
        if done.returncode == 0 and done.stdout.strip():
            return done.stdout.split()[0]
    return None


def run_serve(args):
    """Serve the live feed of proofs. Binds to the Tailscale address by default so the screenshots stay on the tailnet."""
    host = args.host or tailnet_ip() or "127.0.0.1"
    FEED.mkdir(parents=True, exist_ok=True)

    class Handler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *a, **kw):
            super().__init__(*a, directory=str(FEED), **kw)

        def log_message(self, *a):
            pass  # A request line per two-second poll would bury the URL the user needs.

        def do_GET(self):
            path = self.path.split("?")[0]
            if path in ("/", "/index.html"):
                return self.reply(FEED_HTML.encode(), "text/html; charset=utf-8")
            if path == "/feed.json":
                items = []
                for d in sorted((p for p in FEED.iterdir() if p.is_dir()), reverse=True)[:150]:
                    meta = d / "meta.json"
                    if meta.exists():
                        items.append({"id": d.name, **json.loads(meta.read_text())})
                return self.reply(json.dumps(items).encode(), "application/json")
            return super().do_GET()

        def reply(self, body, kind):
            self.send_response(200)
            self.send_header("Content-Type", kind)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    try:
        server = http.server.ThreadingHTTPServer((host, args.port), Handler)
    except OSError as err:
        print(f"eye serve: cannot bind {host}:{args.port}: {err}", file=sys.stderr)
        return 2
    url = f"http://{host}:{args.port}/"
    os_signal.signal(os_signal.SIGTERM, lambda *a: sys.exit(0))  # systemd and kill stop it with SIGTERM: still remove serve.json
    SERVE_FILE.write_text(json.dumps({"url": url, "pid": os.getpid()}))
    print(f"eye feed  {url}\nleave it open: every eye check on this machine appears within two seconds", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        SERVE_FILE.unlink(missing_ok=True)
    return 0


# ---------------------------------------------------------------- definition of done
UI_DEFAULT = "*.css,*.scss,*.less,*.html,*.htm,*.jsx,*.tsx,*.vue,*.svelte,*.astro,*.js,*.ts"


def changed_ui_files(root, patterns):
    """Uncommitted UI files, or None outside a git repo, where there is no committed state to compare against."""
    done = subprocess.run(["git", "status", "--porcelain", "--untracked-files=all"], capture_output=True, text=True, cwd=root)
    if done.returncode != 0:
        return None
    found = []
    for line in done.stdout.splitlines():
        if line[:2].strip() == "D":
            continue
        path = line[3:].split(" -> ")[-1].strip('"')
        if path.startswith("eye_out/"):
            continue
        if any(fnmatch.fnmatch(path, p) or fnmatch.fnmatch(os.path.basename(path), p) for p in patterns):
            found.append(path)
    return found


def run_gate(args):
    """Exit 0 means done. Exit 2 blocks, which sends a Claude Code Stop hook back to work."""
    cwd = None
    if args.hook:
        try:
            cwd = json.loads(sys.stdin.read() or "{}").get("cwd")
        except json.JSONDecodeError:
            cwd = None
    root = project_root(cwd)
    out = pathlib.Path(args.out) if args.out else root / "eye_out"
    changed = changed_ui_files(root, [p.strip() for p in args.ui.split(",") if p.strip()])
    if changed is None:
        print("eye gate: not a git repo, nothing to gate")
        return 0
    if not changed:
        print("eye gate: no UI files changed")
        return 0
    state_path = out / "state.json"
    state = json.loads(state_path.read_text()) if state_path.exists() else {"checks": {}}
    checks = state["checks"]
    newest_change = max((root / f).stat().st_mtime for f in changed if (root / f).exists())
    newest_check = max((c["time"] for c in checks.values()), default=0)
    fails = [line for c in checks.values() for line in c["fails"]]
    reasons = []
    if newest_check < newest_change:
        reasons.append(f"{len(changed)} UI files changed since the last eye check, such as {changed[0]}. Run eye check on the area you touched.")
    if fails:
        reasons.append(f"{len(fails)} eye check failures are open:")
        reasons.extend("  " + line for line in fails[:12])
    if not reasons:
        state.pop("gate", None)
        state_path.write_text(json.dumps(state, indent=2))
        print("eye gate: pass")
        return 0
    if args.hook and state_path.exists():
        # A hook that never lets go traps the agent, so the same block only repeats so many times.
        signature = hashlib.sha1("\n".join(sorted(fails) or changed).encode()).hexdigest()
        gate = state.get("gate", {})
        strikes = gate.get("strikes", 0) + 1 if gate.get("signature") == signature else 1
        state["gate"] = {"signature": signature, "strikes": strikes}
        state_path.write_text(json.dumps(state, indent=2))
        if strikes > args.strikes:
            print(f"eye gate: gave up after {args.strikes} identical blocks. A human needs to look.", file=sys.stderr)
            return 0
    print("eye gate: blocked\n" + "\n".join(reasons), file=sys.stderr)
    return 2


def main():
    parser = argparse.ArgumentParser(description="UI vision specialist")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("measure", "review"):
        p = sub.add_parser(name)
        p.add_argument("shot")
        p.add_argument("--ref")
        p.add_argument("--tokens", help="JSON of design tokens, flat or nested, with hex values")
        p.add_argument("--scale", type=float, default=1, help="device pixel ratio of the screenshot")
        p.add_argument("--crop", help="x,y,w,h in points, to isolate one area of a busy screenshot")
        p.add_argument("--halo", type=float, default=0, help="points of context around --crop")
        p.add_argument("--out", default="eye_out")
        if name == "review":
            p.add_argument("--brief", default="")
    p = sub.add_parser("ab")
    p.add_argument("a")
    p.add_argument("b")
    p.add_argument("--brief", default="")
    p = sub.add_parser("check", help="audit one area of a live page")
    p.add_argument("url", help="URL or local HTML file")
    p.add_argument("--focus", help="CSS selector for the area under work")
    p.add_argument("--ref", help="the page before the change, URL or HTML file: text dimmer than it or a wash against it fails")
    p.add_argument("--viewport", default="1280x800")
    p.add_argument("--scale", type=int, default=2)
    p.add_argument("--dark", action="store_true", help="emulate prefers-color-scheme: dark")
    p.add_argument("--click", action="append", help="selector to click first, repeatable, for menus and modals")
    p.add_argument("--hover", help="selector to hover before capture")
    p.add_argument("--wait-for", dest="wait_for", help="selector that means the page is ready")
    p.add_argument("--storage-state", dest="storage_state", help="Playwright auth state for logged-in apps")
    p.add_argument("--tokens", help="JSON of design tokens, flat or nested, with hex values")
    p.add_argument("--limit", type=int, default=14, help="most tags to draw and print")
    p.add_argument("--review", action="store_true", help="also ask Terra and Argon, citing tags")
    p.add_argument("--brief", default="")
    p.add_argument("--json", action="store_true")
    p.add_argument("--out", help="output folder, default eye_out at the git root")
    p = sub.add_parser("serve", help="live feed of every check's proof, on the tailnet")
    p.add_argument("--host", help="address to bind, default this machine's Tailscale IPv4, else 127.0.0.1")
    p.add_argument("--port", type=int, default=7788)
    p = sub.add_parser("gate", help="exit 0 only when checked UI work is clean")
    p.add_argument("--ui", default=os.environ.get("EYE_UI", UI_DEFAULT), help="comma-separated globs that count as UI files")
    p.add_argument("--hook", action="store_true", help="read Claude Code Stop hook JSON from stdin")
    p.add_argument("--strikes", type=int, default=4, help="identical hook blocks before letting a human take over")
    p.add_argument("--out")
    args = parser.parse_args()
    if MISSING and args.command not in ("gate", "serve"):
        print(f"eye {args.command} could not run under {sys.executable}: {MISSING}\n"
              f"  fix: run {__file__} directly (uv builds its pinned environment), or pip install pillow numpy scipy playwright",
              file=sys.stderr)
        sys.exit(2)
    if args.command == "check":
        sys.exit(run_check(args))
    if args.command == "gate":
        sys.exit(run_gate(args))
    if args.command == "serve":
        sys.exit(run_serve(args))
    if args.command == "measure":
        report, shot, _ = measure(args.shot, args.ref, args.tokens, args.scale, args.crop, args.halo)
        out = pathlib.Path(args.out)
        out.mkdir(parents=True, exist_ok=True)
        annotate(report, shot, out / "annotated.png")
        report["annotated"] = str(out / "annotated.png")
    elif args.command == "review":
        report = run_review(args)
    else:
        report = run_ab(args)
    json.dump(report, sys.stdout, indent=2)
    print()


if __name__ == "__main__":
    try:
        main()
    except Exception:  # A crash means unverified. It must never read as a design failure.
        traceback.print_exc()
        sys.exit(2)
