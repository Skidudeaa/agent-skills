"""Falsifiers for eye.py. Planted defects must be found with the right numbers, clean UIs must
stay silent, and the model plumbing must survive refusals, outages and position bias."""
import base64, io, json, os, subprocess, sys, threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parent))
import eye
import eye_paid
from PIL import Image

failures, passed = [], 0
def check(name, ok, detail=""):
    global passed
    if ok: passed += 1
    else: failures.append(f"{name}: {detail}")
    print(("  ok  " if ok else "  FAIL ") + name + (f"  {detail}" if detail and not ok else ""))

def flags(r):
    L = r["layout"]
    return sum(len(L[k]) for k in L) + len(r["low_contrast"]) + len(r.get("off_token_colors", []))

print("clean controls stay silent")
for shot, tokens, scale in (("ref_1x.png", "tokens.json", 1), ("ref_2x.png", "tokens.json", 2), ("darkref.png", "dark_tokens.json", 2)):
    r, *_ = eye.measure(HERE / shot, None, HERE / tokens, scale)
    check(f"{shot} zero flags", flags(r) == 0, json.dumps({k: v for k, v in r["layout"].items() if v} | {"lc": r["low_contrast"], "off": r.get("off_token_colors")})[:400])
    r, *_ = eye.measure(HERE / shot, HERE / shot, None, scale)
    check(f"{shot} self-diff empty", r["diff"]["changed_pct"] == 0 and not r["regions"])

print("hostile clean UIs: shadows, gradient, noise, phone layout")
r, *_ = eye.measure(HERE / "stress_web.png", None, None, 2)
check("shadow cards, gradient hero, noise images: zero layout flags", not any(r["layout"].values()), r["layout"])
r, *_ = eye.measure(HERE / "stress_phone.png", None, None, 3)
check("phone list: zero layout flags", not any(r["layout"].values()), r["layout"])
check("iOS secondary gray measured at 3.44", any(c["ratio"] == 3.44 for c in r["low_contrast"]), r["low_contrast"])

print("planted defects, light UI")
for shot, ref, scale in (("bad_1x.png", "ref_1x.png", 1), ("bad_2x.png", "ref_2x.png", 2)):
    r, *_ = eye.measure(HERE / shot, HERE / ref, HERE / "tokens.json", scale)
    L = r["layout"]
    tag = f"{scale}x "
    check(tag + "card 3 dropped 2pt", any(m["edge"] == "top" and m["off_pt"] == 2 for m in L["near_misses"]))
    check(tag + "gap 16 vs 20pt", any(g["gaps_pt"] == [20, 16] for g in L["uneven_gaps"]))
    # Text padding is read from glyph ink, so side bearings put it within 1pt of the CSS value.
    check(tag + "padding drift 6pt", any(p["side"] == "left" and abs(p["pt"] - p["siblings_pt"] - 6) <= 1 for p in L["padding_drift"]), L["padding_drift"])
    check(tag + "clipped title", any(c["side"] == "right" for c in L["clipped_ink"]))
    check(tag + "muted text contrast fails", any(c["fg"] == "#b4b8c0" and c["ratio"] < 2.1 for c in r["low_contrast"]))
    check(tag + "button drift against token", any(o["hex"] == "#3f7cf2" and o["nearest_hex"] == "#2f6fed" for o in r["off_token_colors"]))
    check(tag + "moved -4,+2 despite color change", any(x.get("moved_pt") == [-4, 2] and x.get("ink") for x in r["regions"]), r["regions"][:3])
    check(tag + "fill change named", any(x.get("fill") == ["#2f6fed", "#3f7cf2"] for x in r["regions"]))

print("planted defects, dark UI")
r, *_ = eye.measure(HERE / "darkbad.png", HERE / "darkref.png", HERE / "dark_tokens.json", 2)
L = r["layout"]
check("1pt tile drop on near-black", any(m["off_pt"] == 1 for m in L["near_misses"]))
check("clipped value", any(c["side"] == "right" for c in L["clipped_ink"]))
check("subtle surface drift named", any(x.get("fill") == ["#16171a", "#191a1e"] for x in r["regions"]))
check("surface drift against token", any(o["hex"] == "#191a1e" for o in r["off_token_colors"]), r["off_token_colors"])
check("link color drift named", any(x.get("ink") == ["#8ab4ff", "#7fa6ee"] for x in r["regions"]))

print("model plumbing against a mock server")
class Mock(BaseHTTPRequestHandler):
    mode, log = {}, []
    def log_message(self, *a): pass
    def _send(self, code, body):
        data = json.dumps(body).encode()
        self.send_response(code); self.send_header("Content-Length", str(len(data))); self.end_headers(); self.wfile.write(data)
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        Mock.log.append((self.path, dict(self.headers), body))
        if self.path == "/v1/responses":
            assert self.headers["Authorization"] == "Bearer test"
            assert body["model"] == "gpt-6.1-terra" and body["reasoning"]["effort"] == "high"
            fmt = body["text"]["format"]; assert fmt["type"] == "json_schema" and fmt["strict"] is True
            imgs = [c for c in body["input"][0]["content"] if c["type"] == "input_image"]
            assert imgs and all(c["image_url"].startswith("data:image/png;base64,") for c in imgs)
            if Mock.mode.get("reject_original") and imgs[0]["detail"] == "original":
                return self._send(400, {"error": {"message": "detail unsupported"}})
            text = Mock.mode["openai"](imgs)
            return self._send(200, {"output": [{"type": "reasoning"}, {"type": "message", "content": [{"type": "output_text", "text": text}]}], "usage": {"input_tokens": 1}})
        if self.path == "/v1beta/interactions":
            assert self.headers["x-goog-api-key"] == "test" and body["model"] == "gemini-4-argon"
            assert body["generation_config"]["thinking_level"] == "high"
            imgs = [c for c in body["input"] if c["type"] == "image"]
            assert imgs and all(c["resolution"] == "ultra_high" and c["mime_type"] == "image/png" for c in imgs)
            if Mock.mode.get("gemini_down"):
                return self._send(503, {"error": "overloaded"})
            text = Mock.mode["gemini"](imgs)
            return self._send(200, {"steps": [{"type": "thought"}, {"type": "model_output", "content": [{"type": "text", "text": text}]}]})
        self._send(404, {})

server = HTTPServer(("127.0.0.1", 0), Mock)
threading.Thread(target=server.serve_forever, daemon=True).start()
paid_env = {**os.environ,
            "EYE_OPENAI_BASE": f"http://127.0.0.1:{server.server_port}",
            "EYE_GEMINI_BASE": f"http://127.0.0.1:{server.server_port}",
            "OPENAI_API_KEY": "test", "GEMINI_API_KEY": "test",
            "EYE_OPENAI_MODEL": "gpt-6.1-terra", "EYE_GEMINI_MODEL": "gemini-4-argon"}

def paid(*args, keys=True, expected_exit=0):
    env = paid_env.copy()
    if not keys:
        del env["OPENAI_API_KEY"], env["GEMINI_API_KEY"]
    run = subprocess.run([sys.executable, str(HERE.parent / "eye_paid.py"), *map(str, args)],
                         env=env, capture_output=True, text=True, timeout=60)
    check(f"paid {args[0]} exits {expected_exit}", run.returncode == expected_exit, run.stderr[-300:])
    return json.loads(run.stdout)

def finding(region, category, severity="med"):
    return {"region": region, "category": category, "severity": severity, "what": "x", "fix": "y"}
review = ("review", HERE / "bad_2x.png", "--ref", HERE / "ref_2x.png", "--scale", "2",
          "--brief", "calm", "--out", HERE / "out_review")
a = json.dumps({"verdict": "v", "findings": [finding("R2", "color"), finding("R9", "spacing", "high")]})
b = "```json\n" + json.dumps({"verdict": "v", "findings": [finding("R2", "color", "high")]}) + "\n```"
Mock.mode = {"openai": lambda i: a, "gemini": lambda i: b, "reject_original": True}
r = paid(*review)
f = r["findings"]
check("400 on original falls back to high", r["models"][0].get("detail") == "high", r["models"][0])
check("fenced JSON parsed", not r["models"][1].get("error"), r["models"][1])
check("agreement ranks first and keeps worst severity", f[0]["region"] == "R2" and f[0]["confirmed"] and f[0]["severity"] == "high", f[:1])
check("single-model finding stays unconfirmed", f[1]["region"] == "R9" and not f[1]["confirmed"])
sent = [x for x in Mock.log if x[0] == "/v1/responses"][-1][2]["input"][0]["content"]
crop = Image.open(io.BytesIO(base64.b64decode([c for c in sent if c["type"] == "input_image"][1]["image_url"].split(",")[1])))
check("crops decode and carry both sides of the diff", crop.width > 200, crop.size)
Mock.mode = {"openai": lambda i: a, "gemini_down": True}
r = paid(*review)
check("one outage leaves the other eye working", any(x["region"] == "R2" for x in r["findings"]) and "503" in r["models"][1]["error"], r["models"][1])
check("one outage identifies a partial review", r["review"]["status"] == "partial", r["review"])
r = paid(*review, keys=False, expected_exit=2)
check("no usable model reports an unavailable review", r["review"]["status"] == "unavailable", r["review"])
Mock.mode = {"openai": lambda _: "{}", "gemini": lambda _: '{"verdict":"ok","findings":[{}]}'}
r = paid(*review, expected_exit=2)
check("malformed replies cannot masquerade as a clean review",
      r["review"]["status"] == "unavailable" and "findings" not in r and all(m.get("error") for m in r["models"]))

comparison = ("ab", HERE / "ref_1x.png", HERE / "bad_1x.png")
def ab(openai, gemini):
    Mock.mode = {"openai": openai, "gemini": gemini}
    return paid(*comparison)

def fixed(n):
    return lambda i: json.dumps({"winner": n, "why": "z"})
def prefers_ref(i):
    # Finds the reference by its bytes, so the choice tracks content rather than position.
    sizes = [len(c.get("image_url", c.get("data", ""))) for c in i]
    return json.dumps({"winner": 1 if sizes[0] < sizes[1] else 2, "why": "z"})
check("position-biased models give no_call", ab(fixed(2), fixed(2))["verdict"] == "no_call")
check("order-stable models give a verdict", ab(prefers_ref, prefers_ref)["verdict"] == "A")
r = ab(prefers_ref, fixed(2))
check("biased model is dropped, stable one stands", r["verdict"] == "A" and list(r["stable_models"]) == ["gpt-6.1-terra"], r)
r = paid(*comparison, keys=False, expected_exit=2)
check("unavailable A/B models cannot vote", r.get("verdict") is None and r["review"]["status"] == "unavailable", r["review"])
server.shutdown()
server.server_close()

huge = Image.new("RGB", (6000, 6000), (10, 20, 30))
raw = base64.b64decode(eye_paid.png_b64(huge)); w, h = Image.open(io.BytesIO(raw)).size
check("huge frames stay under the patch ceiling", (w // 32 + 1) * (h // 32 + 1) <= 30000, (w, h))
out = subprocess.run([sys.executable, str(HERE.parent / "eye.py"), "measure", str(HERE / "bad_2x.png"), "--ref", str(HERE / "ref_2x.png"), "--tokens", str(HERE / "tokens.json"), "--scale", "2", "--out", str(HERE / "out_cli")], capture_output=True, text=True)
check("CLI prints valid JSON", out.returncode == 0 and json.loads(out.stdout)["diff"]["region_count"] > 0, out.stderr[-300:])

print("screenshots under the owner's bar: crop, surfaces, wash, dimmer")
import shutil
r, shot, _ = eye.measure(HERE / "bad_2x.png", None, None, 2, crop_spec="20,60,300,220", halo_pt=20)
check("--crop scopes a busy screenshot", shot.size == (680, 520) and r["image"]["clip"] == [0, 80, 680, 520], shot.size)
tmp = HERE / "out_surfaces"; tmp.mkdir(exist_ok=True)
mud = Image.new("RGB", (800, 500), (13, 17, 23)); mud.paste((17, 22, 28), (60, 60, 700, 400)); mud.save(tmp / "mud.png")
r, *_ = eye.measure(tmp / "mud.png", None, None, 2)
check("borderless dark panel blended in a bare PNG", len(r["surfaces"]["blended"]) == 1 and 1 <= r["surfaces"]["blended"][0]["dE"] < 10, r["surfaces"])
lifted = Image.new("RGB", (800, 500), (13, 9, 6)); lifted.paste((46, 39, 34), (60, 60, 700, 400)); lifted.save(tmp / "lifted.png")
r, *_ = eye.measure(tmp / "lifted.png", None, None, 2)
check("a panel stepped 14 dE from its frame passes", not r["surfaces"]["blended"], r["surfaces"])
r, *_ = eye.measure(HERE / "stress_web.png", None, None, 2)
check("stress_web has no surfaces under 10 dE", not r["surfaces"]["blended"], r["surfaces"]["blended"][:3])
r, *_ = eye.measure(HERE / "darkref.png", None, None, 2)
check("darkref: bordered sidebar at dE 1.9 and tiles at 3.6 fail the 10 dE bar", len(r["surfaces"]["blended"]) >= 4 and all(b["dE"] < 10 for b in r["surfaces"]["blended"]), r["surfaces"]["blended"][:3])
warm = Image.new("RGB", (400, 300), (0x3a, 0x2c, 0x22)); warm.save(tmp / "warm.png")
cold = Image.new("RGB", (400, 300), (0x0d, 0x11, 0x17)); cold.save(tmp / "cold.png")
r, *_ = eye.measure(tmp / "warm.png", tmp / "cold.png", None, 1)
check("wash fails against a baseline PNG", r["surfaces"]["wash"]["level"] == "FAIL", r["surfaces"]["wash"])
r, *_ = eye.measure(tmp / "warm.png", None, None, 1)
check("wash with no baseline only warns", r["surfaces"]["wash"]["level"] == "warn", r["surfaces"]["wash"])
check("navy is not a warm wash", eye.warm_dark((27, 42, 74)) is False)
check("espresso is warm dark", eye.warm_dark(eye.from_hex("#2A1C14")) is True)
r, *_ = eye.measure(HERE / "bad_2x.png", HERE / "ref_2x.png", None, 2)
check("text dimmer than a reference PNG is reported at the 5% rule", len(r["text_dimmer"]) >= 1 and all(d["now"] < d["was"] * 0.95 for d in r["text_dimmer"]), r["text_dimmer"][:2])
try:
    eye.measure("http://localhost:3000", None, None, 2)
    check("measure points pages at check", False)
except SystemExit as err:
    check("measure points pages at check", "eye.py check" in str(err))
shutil.rmtree(tmp, ignore_errors=True)

print(f"\n{passed} passed, {len(failures)} failed")
for x in failures: print("  -", x)
sys.exit(1 if failures else 0)
