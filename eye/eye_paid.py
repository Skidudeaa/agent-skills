#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["pillow", "numpy", "scipy", "playwright==1.58.0"]
# ///
"""Explicit external reviewers for eye. Run only outside supervised OMC sessions."""
import base64
import io
import json
import math
import os
import sys
import urllib.error
import urllib.request

if __name__ == "__main__":
    supervised = any(os.environ.get(key) for key in ("OMC_TEAM_WORKER", "OMC_CAGE_RUNTIME", "GOV_STATE_DIR"))
    opted_in = any(os.environ.get(key) == "1" for key in ("OMC_PAIR_ACTIVE", "OMC_RUNTIME_V2", "OMC_USER_REQUESTED"))
    if supervised or opted_in:
        print("Paid eye review is unavailable in supervised OMC. Run eye.py to review in the current session.", file=sys.stderr)
        sys.exit(2)

import eye
from PIL import Image


OPENAI_MODEL = os.environ.get("EYE_OPENAI_MODEL", "gpt-6.1-terra")
GEMINI_MODEL = os.environ.get("EYE_GEMINI_MODEL", "gemini-4-argon")
OPENAI_BASE = os.environ.get("EYE_OPENAI_BASE", "https://api.openai.com")
GEMINI_BASE = os.environ.get("EYE_GEMINI_BASE", "https://generativelanguage.googleapis.com")
TIMEOUT = 900  # Google recommends at least 15 minutes for Argon.
MAX_PATCHES = 28000  # OpenAI rejects images above 30,000 32px patches.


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


def parse_json(text, schema):
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        raise ValueError(f"no JSON object in model output: {text[:200]!r}")
    result = json.loads(text[start:end + 1])
    if not isinstance(result, dict):
        raise ValueError("reviewer returned an invalid result")
    if schema is eye.AB_SCHEMA:
        if type(result.get("winner")) is not int or result["winner"] not in (1, 2) or not isinstance(result.get("why"), str):
            raise ValueError("reviewer returned an invalid comparison")
    else:
        if not isinstance(result.get("verdict"), str) or not isinstance(result.get("findings"), list):
            raise ValueError("reviewer returned an invalid verdict or findings list")
        fields = eye.FINDINGS_SCHEMA["properties"]["findings"]["items"]["required"]
        for row in result["findings"]:
            if (not isinstance(row, dict) or not all(isinstance(row.get(key), str) for key in fields)
                    or row["category"] not in eye.CATEGORIES or row["severity"] not in ("high", "med", "low")):
                raise ValueError("reviewer returned an invalid finding")
    return result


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
        return {"model": OPENAI_MODEL, "detail": detail, "usage": data.get("usage"), "result": parse_json(text, schema)}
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
        return {"model": GEMINI_MODEL, "usage": data.get("usage"), "result": parse_json(text, schema)}
    except Exception as err:
        return {"model": GEMINI_MODEL, "error": describe(err)}


def describe(err):
    if isinstance(err, urllib.error.HTTPError):
        return f"HTTP {err.code}: {err.read()[:400].decode('utf-8', 'replace')}"
    return f"{type(err).__name__}: {err}"


REVIEWERS = (call_openai, call_gemini)


if __name__ == "__main__":
    eye.cli(REVIEWERS)
