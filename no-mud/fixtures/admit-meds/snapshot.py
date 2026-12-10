"""Rebuild kernel.html, v1.html and v2.html: /admit-meds loaded with synthetic meds,
frozen into self-contained static pages (stylesheets and fonts inlined, scripts removed).

/admit-meds is served in-process by somaNotes' admit-meds falsifier harness (real
router, template and CSS; synthetic med list; mocked model; no network). kernel is the
ENABLE_OI_DEPTH_LADDER flag off; v1/v2 are the flag on with v1.css (rejected by the owner
2026-11-02) or v2.1.css (the accepted v2 ladder plus its gate-B fix) served as
css/oi-depth-ladder.css. After writing each file it renders the static page beside the
live one and compares every pixel. Name fixtures to rebuild only those (default: all).

    /root/somaNotes/.venv/bin/python no-mud/fixtures/admit-meds/snapshot.py <somaNotes-tree> [kernel] [v1] [v2]
"""
from __future__ import annotations

import importlib.util
import io
import sys
from pathlib import Path

from PIL import Image, ImageChops

HERE = Path(__file__).resolve().parent
tree = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(tree))
spec = importlib.util.spec_from_file_location("falsifier", tree / "tests/playwright/admit_meds_ui_falsifier.py")
h = importlib.util.module_from_spec(spec)
spec.loader.exec_module(h)
from playwright.sync_api import sync_playwright  # noqa: E402


def settle(page, limit_ms: int = 15000) -> None:
    page.evaluate(
        """async (limitMs) => {
          const t0 = performance.now();
          await Promise.race([document.fonts.ready, new Promise(r => setTimeout(r, limitMs))]);
          const busy = () => document.getAnimations().filter(
            a => a.playState === 'running' && Number.isFinite(a.effect?.getComputedTiming().endTime));
          let quiet = performance.now();
          while (performance.now() - quiet < 300 && performance.now() - t0 < limitMs) {
            await new Promise(r => requestAnimationFrame(r));
            if (busy().length) quiet = performance.now();
          }
        }""",
        limit_ms,
    )

FREEZE_JS = """
async () => {
  const dataUrl = async url => { const b = await (await fetch(url)).blob();
    return await new Promise(ok => { const f = new FileReader(); f.onload = () => ok(f.result); f.readAsDataURL(b); }); };
  document.activeElement?.blur();
  for (const el of document.querySelectorAll('input')) {
    if (el.type === 'checkbox' || el.type === 'radio') el.toggleAttribute('checked', el.checked);
    else el.setAttribute('value', el.value);
  }
  for (const el of document.querySelectorAll('textarea')) el.textContent = el.value;
  for (const el of document.querySelectorAll('option')) el.toggleAttribute('selected', el.selected);
  for (const link of [...document.querySelectorAll('link[rel=stylesheet]')]) {
    let css = await (await fetch(link.href)).text();
    for (const m of [...css.matchAll(/url\\((['"]?)([^'")]+\\.woff2)\\1\\)/g)])
      css = css.replace(m[0], `url(${await dataUrl(new URL(m[2], link.href))})`);
    const style = document.createElement('style');
    style.textContent = css;
    link.replaceWith(style);
  }
  document.querySelectorAll('script, link:not([rel=stylesheet])').forEach(e => e.remove());
  for (const el of document.querySelectorAll('*'))
    for (const a of [...el.attributes]) if (a.name.startsWith('on')) el.removeAttribute(a.name);
  return '<!doctype html>\\n' + document.documentElement.outerHTML;
}
"""


def css_route(css: str):
    """Route handler serving css (closure factory: a default-arg lambda would get the Request)."""
    return lambda route: route.fulfill(body=css, content_type="text/css")


def shot(page) -> Image.Image:
    return Image.open(io.BytesIO(page.screenshot(full_page=True))).convert("RGB")


base = h.serve()
with sync_playwright() as p:
    browser = p.chromium.launch(args=["--no-sandbox"])
    for name, css in (("kernel", None), ("v1", HERE / "v1.css"), ("v2", HERE / "v2.1.css")):
        if sys.argv[2:] and name not in sys.argv[2:]:
            continue
        h.templates.env.globals["feature_enabled"] = (lambda n: False) if css is None else (lambda n: n == "ENABLE_OI_DEPTH_LADDER")
        live = browser.new_page(viewport={"width": 1440, "height": 900})
        if css is not None:
            live.route("**/css/oi-depth-ladder.css*", css_route(css.read_text()))
        live.goto(base + "/admit-meds", wait_until="load")
        h.read_list(live, h.PASTE)
        live.mouse.move(0, 0)  # the click on #am-read leaves the pointer hovering a dose chip
        live.evaluate("document.activeElement?.blur()")
        settle(live)
        before = shot(live)
        html = live.evaluate(FREEZE_JS)
        out = HERE / f"{name}.html"
        out.write_text(html)
        static = browser.new_page(viewport={"width": 1440, "height": 900})
        static.goto(out.as_uri(), wait_until="load")
        settle(static)
        after = shot(static)
        diff = ImageChops.difference(before, after).convert("L").point(lambda v: 255 if v > 2 else 0) \
            if before.size == after.size else None
        changed = f"{diff.histogram()[255]} in box {diff.getbbox()}" if diff else "size differs"
        samples = [(x, y) for y in range(10, before.height, 97) for x in range(10, 1440, 131)]
        same = sum(before.getpixel(s) == after.getpixel(s) for s in samples if s[1] < after.height)
        print(f"{name}: {len(html) // 1024} KB | live {before.size} static {after.size} | pixels differing > 2: "
              f"{changed} of {before.width * before.height} | grid samples identical {same}/{len(samples)}")
        live.close()
        static.close()
    browser.close()
