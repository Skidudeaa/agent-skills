"""Planted defects must be found with the right numbers and clean controls must stay silent."""
import json, subprocess, sys
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parent))
import eye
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
