"""Serve /admit-meds from the live somaNotes tree for eye check: real router, template and static files,
mock Jev, the falsifier's synthetic med list, no network, no patient data.
/admit-meds?demo=1 auto-fills that list and clicks Read so the review panel has rows.

    cd <scratch> && /root/somaNotes/.venv/bin/python serve_live.py 8791           # kernel (ladder off)
    /root/somaNotes/.venv/bin/python serve_live.py 8792 ladder                    # as production renders it
    cd /root/somaNotes && EYE_UI="static/*,templates/*" ~/.agents/skills/eye/eye.py check \
      "http://127.0.0.1:8792/admit-meds?demo=1" --focus .panel.review --wait-for "#am-meds [data-kind=med]" \
      --viewport 1920x1080 --out /root/scratch/eye-out     # --out outside the repo: eye_out/ is not ignored there
"""
import json
import sys

sys.path.insert(0, "/root/somaNotes")
import uvicorn
from fastapi import Request
from fastapi.responses import HTMLResponse

from tests.playwright import admit_meds_ui_falsifier as fal

SCRIPT = """<script>addEventListener('load', () => setTimeout(() => {
  const a = document.querySelector('#am-admit'); a.value = '2026-09-24T20:00';
  a.dispatchEvent(new Event('change', {bubbles: true}));
  const p = document.querySelector('#am-paste'); p.value = %s;
  p.dispatchEvent(new Event('input', {bubbles: true}));
  document.querySelector('#am-read').click();
}, 300));</script>""" % json.dumps(fal.PASTE)


@fal.app.middleware("http")
async def inject(request: Request, call_next):
    resp = await call_next(request)
    if request.url.path == "/admit-meds" and request.query_params.get("demo"):
        body = b"".join([c async for c in resp.body_iterator]).decode()
        return HTMLResponse(body.replace("</body>", SCRIPT + "</body>"), status_code=resp.status_code)
    return resp


# argv[2] == "ladder": render as production does (ENABLE_OI_DEPTH_LADDER on in feature_flag_overrides.json).
if len(sys.argv) > 2 and sys.argv[2] == "ladder":
    fal.templates.env.globals["feature_enabled"] = lambda name: name == "ENABLE_OI_DEPTH_LADDER"

uvicorn.run(fal.app, host="127.0.0.1", port=int(sys.argv[1]), log_level="warning")
