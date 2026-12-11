"""Falsifiers for eye check and eye gate, run through the CLI the way an agent runs them."""
import json, os, shutil, subprocess, sys, tempfile, threading, time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

HERE = Path(__file__).parent
EYE = str(HERE.parent / "eye.py")
APP = HERE / "app"
env = {k: v for k, v in os.environ.items() if k != "EYE_PROXY"}
failures, passed = [], 0

def ok(name, cond, detail=""):
    global passed
    passed += bool(cond)
    if not cond: failures.append(f"{name}: {detail}")
    print(("  ok  " if cond else "  FAIL ") + name + (f"  {detail}" if detail and not cond else ""))

def eye(*a, cwd=None, stdin=None, extra=None):
    return subprocess.run([sys.executable, EYE, *map(str, a)], capture_output=True, text=True, cwd=cwd, input=stdin, env={**env, **(extra or {})})

def check(page, *a, out=None, cwd=None, extra=None):
    out = out or tempfile.mkdtemp(dir=SCRATCH)
    run = eye("check", page, *a, "--limit", "40", "--json", "--out", out, cwd=cwd, extra=extra)
    return run, (json.loads(run.stdout) if run.stdout.strip().startswith("{") else None)

def codes(r, level=None):
    return [i["code"] for f in r["all_flags"] for i in f["issues"] if level is None or i["level"] == level]

SCRATCH = tempfile.mkdtemp()
env["EYE_FEED"] = str(Path(SCRATCH) / "feed")  # never write test proofs into the real feed

print("the filter bar loop")
run, r = check(APP / "turn1.html", "--focus", ".filter-bar")
ok("turn 1 exits 1", run.returncode == 1, run.stderr[-300:])
ok("bar reported blended at dE 1.0", any(x["facts"].get("sep") == 1.0 and any(i["code"] == "BLENDED" for i in x["issues"]) for x in r["rows"]))
ok("input and button fail contrast", codes(r, "FAIL").count("LOW_CONTRAST") == 2, codes(r))
run, r = check(APP / "turn2.html", "--focus", ".filter-bar")
ok("turn 2 exits 0", run.returncode == 0, codes(r))
ok("dark-on-orange stays a warning", codes(r) == ["WEAK_CONTRAST"], codes(r))

print("planted layout faults, no pixel guessing")
run, r = check(APP / "planted.html", "--focus", "#cards")
spacing = codes(r, "warn")
ok("2px card drop is a hint", "DRIFT" in spacing, spacing)
ok("uneven gaps 20 / 16 are a hint", "UNEVEN_GAPS" in spacing, spacing)
ok("padding 26 vs 20 through a display:contents wrapper is a hint", "PADDING_DRIFT" in spacing, spacing)
ok("clipped title still fails", run.returncode == 1 and "CLIPPED" in codes(r, "FAIL"), codes(r))
spacing_only = Path(SCRATCH) / "spacing-only.html"
spacing_only.write_text((APP / "planted.html").read_text()
                        .replace("Discharge planning and placement coordination", "Discharge planning")
                        .replace("background:#f6f4ef", "background:#c4c7d0"))
run, r = check(spacing_only, "--focus", "#cards", cwd=SCRATCH)
ok("spacing hints alone can pass", run.returncode == 0 and "DRIFT" in codes(r, "warn"), codes(r))
run, r = check(APP / "planted.html", "--focus", "#mud")
ok("same-tone bar blended", "BLENDED" in codes(r, "FAIL"), codes(r))
run, r = check(APP / "planted.html", "--focus", "#overlap")
ok("text collision", "TEXT_OVERLAP" in codes(r, "FAIL"), codes(r))
run, r = check(APP / "planted.html", "--focus", "#tiny")
ok("visible overflow past its surface", "OVERFLOW" in codes(r, "FAIL"), codes(r))
run, r = check(APP / "planted.html", "--focus", "#note", cwd=SCRATCH)
ok("low contrast note", "LOW_CONTRAST" in codes(r, "FAIL"), codes(r))

print("clean UIs stay silent, including the attached verifier's false alarms")
run, r = check(APP / "clean_dark.html", "--focus", "#tiles")
# Owner ruling 2026-10-12 (no-mud): fills 1-10 dE apart are mud even with a border. The rejected admit-meds
# kernel had bordered panels at dE 1.9, so GitHub's 4.8 tiles fail this bar on purpose.
ok("GitHub-dark tiles at dE 4.8 fail the 10 dE bar despite a border", run.returncode == 1 and set(codes(r, "FAIL")) == {"BLENDED"}, codes(r))
run, r = check(APP / "clean_dark.html", "--focus", "#bar")
ok("input, pill, disabled button, sr-only text pass", run.returncode == 0, json.dumps(r["all_flags"])[:400])
run, r = check(APP / "default_placeholder.html", "--focus", "#bar")
ok("Chrome's default placeholder on dark fails", "LOW_CONTRAST" in codes(r, "FAIL"), codes(r))
run, r = check(APP / "clean_dark.html")
ok("same-color plain band and wrappers pass",
   not [f["sel"] for f in r["all_flags"] if f["sel"] in ("div.band", "div.wrap", "html > body") and any(i["code"] == "BLENDED" for i in f["issues"])],
   [f["sel"] for f in r["all_flags"]])
run, r = check(APP / "clean_shadow.html", "--focus", "#g")
ok("shadow-only cards keep their boxes and pass", run.returncode == 0, codes(r))
run, r = check(APP / "clean_shadow.html", "--focus", "#ok")
row = next(x for x in r["rows"] if "ok" in x["sel"])
ok("high-contrast button is not flagged", run.returncode == 0 and row["facts"]["text"]["lc"] > 90, row)
run, r = check(APP / "clean_shadow.html", "--focus", "#sparse")
row = next(x for x in r["rows"] if "sparse" in x["sel"])
ok("sparse text still reads black on white", row["facts"]["text"]["wcag"] > 15, row["facts"])

print("what is not painted is not measured")
run, r = check(APP / "hidden.html", "--focus", "#rows")
ok("clipped lines, closed <details> and 0.2px drift raise nothing",
   run.returncode == 0 and not set(codes(r)) & {"TEXT_OVERLAP", "INVISIBLE_TEXT", "OVERFLOW", "DRIFT", "BLENDED"}, codes(r))
run, r = check(APP / "popover.html", "--focus", "#menu")
ok("absolute menu inside an overflow:hidden card is still measured", r["checked"] >= 2, r["checked"])
run, r = check(APP / "popover.html", "--focus", "#toast")
ok("fixed toast inside an overflow:hidden card is measured and fails", run.returncode == 1 and "LOW_CONTRAST" in codes(r, "FAIL"), codes(r))

print("the clean render is the baseline")
base_repo = Path(tempfile.mkdtemp(dir=SCRATCH))
bgit = lambda *a: subprocess.run(["git", *a], cwd=base_repo, capture_output=True, text=True)
bgit("init"); bgit("config", "user.email", "t@t"); bgit("config", "user.name", "t")
(base_repo / ".gitignore").write_text("eye_out/\n")
shutil.copy(APP / "turn1.html", base_repo / "page.html"); bgit("add", "-A"); bgit("commit", "-m", "base")
bcheck = lambda: check(base_repo / "page.html", "--focus", "main", cwd=base_repo, out=base_repo / "eye_out")
run, r = bcheck()
ok("clean tree records the baseline and still reports its debt", r["baseline"]["state"] == "recorded" and run.returncode == 1, r["baseline"])
(base_repo / "page.html").write_text((APP / "turn1.html").read_text().replace("color:#e6dfd6;font:13px", "color:#a8a097;font:13px"))
run, r = bcheck()
ok("text dimmed but above the floor fails as TEXT_DIMMER", run.returncode == 1 and "TEXT_DIMMER" in codes(r, "FAIL"), r["baseline"])
ok("the committed debt is inherited, not blocking", r["baseline"]["inherited"] >= 3 and "LOW_CONTRAST" not in codes(r, "FAIL"), codes(r, "FAIL"))
run, r = bcheck()
ok("a dirty tree cannot re-baseline itself", r["baseline"]["state"] == "compared" and "TEXT_DIMMER" in codes(r, "FAIL"), r["baseline"])
(base_repo / "page.html").write_text((APP / "turn2.html").read_text())
run, r = bcheck()
ok("an edit that fixes the bar and dims nothing passes", run.returncode == 0, codes(r, "FAIL"))
pressed = ("<!doctype html><style>body{background:#0d0906;font:14px Inter;padding:24px}#bar{background:#2e2722;padding:12px;display:flex;gap:8px}"
           ".b{background:#2e2722;border:1px solid #8a7a6a;padding:4px 10px;color:#b8ab9e}.b[aria-pressed=true]{color:#f4ece4}</style><div id=bar>%s</div>")
on, off = "<button class=b aria-pressed=true>On</button>", "<button class=b>Off</button>"
(base_repo / "page.html").write_text(pressed % (on + off + on)); bgit("commit", "-qam", "pressed")
check(base_repo / "page.html", "--focus", "#bar", cwd=base_repo, out=base_repo / "eye_out")
(base_repo / "page.html").write_text(pressed % (on + off + on + on))
run, r = check(base_repo / "page.html", "--focus", "#bar", cwd=base_repo, out=base_repo / "eye_out")
ok("adding a pressed button does not make its unpressed sibling dimmer", run.returncode == 0 and r["baseline"]["dimmer"] == 0, r["baseline"])

fix = HERE.parent.parent / "no-mud" / "fixtures" / "admit-meds"
if (fix / "kernel.html").is_file():
    print("the owner's verdicts on /admit-meds (no-mud fixtures)")
    am = Path(tempfile.mkdtemp(dir=SCRATCH))
    agit = lambda *a: subprocess.run(["git", *a], cwd=am, capture_output=True, text=True)
    agit("init"); agit("config", "user.email", "t@t"); agit("config", "user.name", "t")
    (am / ".gitignore").write_text("eye_out/\n")
    shutil.copy(fix / "kernel.html", am / "page.html"); agit("add", "-A"); agit("commit", "-m", "kernel")
    acheck = lambda: check(am / "page.html", "--focus", ".panel.review", cwd=am, out=am / "eye_out")
    run, r = acheck()
    ok("kernel: bordered panel, fields and buttons under dE 10 are BLENDED", codes(r, "FAIL").count("BLENDED") >= 10, codes(r, "FAIL"))
    shutil.copy(fix / "v1.html", am / "page.html")
    run, r = acheck()
    ok("v1, rejected brown wash: fails on dimmed text", run.returncode == 1 and r["baseline"]["dimmer"] > 50, r["baseline"])
    shutil.copy(fix / "v2.html", am / "page.html")
    run, r = acheck()
    ok("v2, accepted: exits 0 with kernel debt inherited", run.returncode == 0 and r["baseline"]["dimmer"] == 0, codes(r, "FAIL"))

print("the brown wash and mud, rebuilt from the admit-meds report, under the owner's thresholds")
run, r = check(APP / "mud_like.html", "--focus", ".panel.review")
ok("near-black panel and fields are blended", "BLENDED" in codes(r, "FAIL") and run.returncode == 1, codes(r))
ok("opacity-dimmed text is reported, never blocks", "DIMMED_TEXT" in codes(r, "warn") and "LOW_CONTRAST" not in codes(r), codes(r))
run, r = check(APP / "wash_like.html", "--focus", ".panel.review", "--ref", APP / "mud_like.html")
ok("--ref: the wash fails on its tint and on dimmer text", {"WASH", "TEXT_DIMMER"} <= set(codes(r, "FAIL")) and r["baseline"]["state"] == "compared", codes(r))
run, r = check(APP / "wash_like.html", "--focus", ".panel.review")
ok("wash with no baseline and no tokens only warns", "WASH" in codes(r, "warn") and run.returncode == 0, codes(r))
run, r = check(APP / "fixed_like.html", "--focus", ".panel.review", "--ref", APP / "mud_like.html")
ok("a grey lift that dims text past 5% fails, as no-mud rules", "TEXT_DIMMER" in codes(r, "FAIL") and "WASH" not in codes(r), codes(r))
run, r = check(APP / "dark_roast.html", "--focus", ".panel.review")
ok("Dark Roast without tokens: the warm surface is a warning only", "WASH" in codes(r, "warn"), codes(r))
run, r = check(APP / "dark_roast.html", "--focus", ".panel.review", "--tokens", APP / "dark_roast_tokens.json")
ok("Dark Roast with its tokens has no wash at all", "WASH" not in codes(r), codes(r))
run, r = check(APP / "wash_like.html", "--focus", ".panel.review", "--tokens", APP / "dark_roast_tokens.json")
ok("a brown outside the palette fails on tokens alone", "WASH" in codes(r, "FAIL"), codes(r))
run, _ = check(APP / "wash_like.html", "--focus", ".panel.review", "--ref", APP / "states.html")
ok("a baseline without the focus exits 2", run.returncode == 2 and ".panel.review" in run.stderr, run.stderr[-200:])
run, _ = check(APP / "turn2.html", "--tokens", "/nonexistent.json")
ok("a crash exits 2, never 1", run.returncode == 2, run.stderr[-200:])

print("states the page has to be driven into")
run, r = check(APP / "states.html", "--focus", "#open")
ok("button clean at rest", run.returncode == 0, codes(r))
run, r = check(APP / "states.html", "--focus", "#open", "--hover", "#open")
ok("hover state caught", "INVISIBLE_TEXT" in codes(r, "FAIL"), codes(r))
run, r = check(APP / "states.html", "--focus", "#modal", "--click", "#open")
ok("modal reached by click and failed", "LOW_CONTRAST" in codes(r, "FAIL"), codes(r))
run, r = check(APP / "states.html", "--click", "#open")
ok("covered text is skipped with a note", any("covered" in n for n in r["notes"]), r["notes"])

print("the owner's dark body-copy floor and baseline")
copy_dir = Path(tempfile.mkdtemp(dir=SCRATCH))

def body_page(name, color, extra=""):
    path = copy_dir / f"{name}.html"
    path.write_text(f'''<!doctype html><title>Body copy {name}</title>
<style>body{{margin:32px;background:#101010;color:{color};font:700 18px Arial}}</style>
<main id="content"><p id="copy">Important account <em>activity</em> is available here.</p>{extra}</main>''')
    return path

low = body_page("low", "#929292")
bright = body_page("bright", "#bbbbbb")
slightly_dimmer = body_page("slightly-dimmer", "#b9b9b9")
substantially_dimmer = body_page("substantially-dimmer", "#aaaaaa")
new_copy = body_page("new-copy", "#929292", '<p id="new">New account history goes here.</p>')
body_focus = ("--focus", "#content", "--viewport", "650x400")
role = ("--dark-body", "#content p")
run, r = check(low, *body_focus, cwd=SCRATCH)
ok("generic checks preserve their existing floor", run.returncode == 0, codes(r, "FAIL"))
run, r = check(low, *body_focus, *role, cwd=SCRATCH)
ok("explicit body copy below 7:1 fails, including inline text",
   run.returncode == 1 and codes(r, "FAIL").count("DARK_BODY_CONTRAST") == 2, codes(r))
run, r = check(low, *body_focus, *role, "--ref", low, cwd=SCRATCH)
ok("unchanged sub-floor copy is inherited from the old screen",
   run.returncode == 0 and r["baseline"]["inherited"] == 2, r["baseline"])
run, r = check(new_copy, *body_focus, *role, "--ref", low, cwd=SCRATCH)
ok("new sub-floor copy cannot inherit another element's failure",
   run.returncode == 1 and [f["sel"] for f in r["all_flags"] if any(i["level"] == "FAIL" for i in f["issues"])] == ["#new"],
   r["all_flags"])
run, r = check(slightly_dimmer, *body_focus, *role, "--ref", bright, cwd=SCRATCH)
ok("a small change in body copy above the floor passes",
   run.returncode == 0, codes(r, "FAIL"))
run, r = check(substantially_dimmer, *body_focus, *role, "--ref", bright, cwd=SCRATCH)
ok("a contrast regression above the floor still fails",
   run.returncode == 1 and set(codes(r, "FAIL")) == {"TEXT_DIMMER"}, codes(r, "FAIL"))
run, r = check(bright, *body_focus, *role, "--ref", low, cwd=SCRATCH)
ok("raising body copy to the owner's floor passes", run.returncode == 0, codes(r, "FAIL"))
run, _ = check(bright, *body_focus, "--dark-body", "#typo", cwd=SCRATCH)
ok("a body selector with no measured copy exits 2", run.returncode == 2 and "no painted body text" in run.stderr, run.stderr)

print("neighbors the edit disturbed")
tmp = Path(tempfile.mkdtemp(dir=SCRATCH))
page, out = tmp / "page.html", tmp / "o"
shutil.copy(APP / "turn1.html", page)
check(page, "--focus", ".filter-bar", out=out)
shutil.copy(APP / "turn2.html", page)
run, r = check(page, "--focus", ".filter-bar", out=out)
moved = r["outside"]["moves"] if r["outside"] else []
ok("table moved 12px is named", any(m["moved_px"] == [0, 12] and any("table" in e for e in m["examples"]) for m in moved), moved[:2])

print("the proof shows what it saw and decided")
run, r = check(APP / "planted.html", "--focus", "#note", cwd=SCRATCH)
pd = Path(r["proof"]["html"]).parent
ok("proof page, composite, page view, crops and coverage written",
   all((pd / f).is_file() for f in ("proof.html", "proof.png", "page.jpg", "clean.png", "tagged.png", "coverage.png", "meta.json")), sorted(x.name for x in pd.iterdir()))
ok("every flagged tag gets its element cut from the pixels",
   {f"{x['id']}.png" for x in r["rows"] if x["state"] in ("FAIL", "warn") and not x["context"]} <= {c.name for c in (pd / "chips").iterdir()}, list((pd / "chips").iterdir()))
ok("proof copied into the feed", (Path(env["EYE_FEED"]) / r["proof"]["entry"] / "proof.html").is_file(), r["proof"])
seen = r["context"]["seen"]
ok("context names the rendered page, match count and the focused element's own text",
   seen["final_url"].endswith("planted.html") and seen["matches"] == 1 and seen["focus_text"], seen)
ok("a clean single match raises no alarm", r["alarms"] == [], r["alarms"])
html_text = (pd / "proof.html").read_text()
ok("proof page shows the verdict, the measured swatches and the issue text",
   r["verdict"] in html_text and "LOW_CONTRAST" in html_text and "class=swatch" in html_text, html_text[:300])
run, r = check(APP / "planted.html", "--focus", "div")
ok("a selector matching many elements is an alarm", any("matched" in a for a in r["alarms"]), r["alarms"])

class Redirect(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/app":
            self.send_response(302); self.send_header("Location", "/login"); self.end_headers(); return
        if self.path.startswith("/strip"):  # an app that tidies its own query string, as admit-meds does with ?demo=1
            body = b"<!doctype html><body style='background:#111;color:#eee'><main id=m><h1>Meds</h1></main><div id=blank style='width:200px;height:40px;background:#333'></div><script>history.replaceState(null,'','/strip')</script></body>"
            self.send_response(200); self.send_header("Content-Type", "text/html"); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body); return
        body = b"<!doctype html><body style='background:#111;color:#eee'><form id=login><h1>Sign in</h1><input placeholder=user></form></body>"
        self.send_response(200); self.send_header("Content-Type", "text/html"); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
    def log_message(self, *a): pass
rs = HTTPServer(("127.0.0.1", 0), Redirect)
threading.Thread(target=rs.serve_forever, daemon=True).start()
run, r = check(f"http://127.0.0.1:{rs.server_port}/app", "--focus", "body")
ok("a redirect to a login page is the first alarm", r and r["alarms"] and r["alarms"][0].startswith("Redirected"), r and r["alarms"])
run, r = check(f"http://127.0.0.1:{rs.server_port}/strip?demo=1", "--focus", "#m")
ok("an app rewriting its own query string is not a redirect", r and not any(a.startswith("Redirected") for a in r["alarms"]), r and r["alarms"])
run, r = check(f"http://127.0.0.1:{rs.server_port}/strip", "--ref", f"http://127.0.0.1:{rs.server_port}/app", "--focus", "body")
ok("a --ref that lands on a login page is an alarm too", r and any(a.startswith("--ref Redirected") for a in r["alarms"]), r and r["alarms"])
run, r2 = check(f"http://127.0.0.1:{rs.server_port}/strip", "--focus", "#blank")
ok("a focused element showing nothing is still an alarm", any("no visible text" in a for a in r2["alarms"]), r2["alarms"])
run, r2 = check(APP / "turn2.html", "--focus", ".filter-bar input", cwd=SCRATCH)
ok("a field labelled only by its placeholder is not 'no text'", not r2["alarms"] and r2["context"]["seen"]["focus_text"] == "Filter by bed or problem", (r2["alarms"], r2["context"]["seen"]))
ok("eye_out ignores itself in any repo", (Path(r["proof"]["html"]).parent.parent / ".gitignore").read_text().strip() == "*")
rs.shutdown()

port = (lambda sk: (sk.bind(("127.0.0.1", 0)), sk.getsockname()[1], sk.close())[1])(__import__("socket").socket())
srv = subprocess.Popen([sys.executable, EYE, "serve", "--host", "127.0.0.1", "--port", str(port)], env=env, stdout=subprocess.PIPE, text=True)
first_line = srv.stdout.readline()
import urllib.request
feed = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{port}/feed.json", timeout=5).read())
index = urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=5).read().decode()
ok("eye serve lists every check, newest first, with verdict and alarms",
   len(feed) >= 3 and feed[0]["id"] > feed[-1]["id"] and any("Redirected" in " ".join(i["alarms"]) for i in feed), [(i["id"], i["verdict"]) for i in feed][:4])
ok("eye serve page polls the feed", "feed.json" in index and "Follow latest" in index, index[:200])
proof_page = urllib.request.urlopen(f"http://127.0.0.1:{port}/{feed[0]['id']}/proof.html", timeout=5).read().decode()
ok("eye serve serves each proof", "Where it looked" in proof_page, proof_page[:200])
run, r = check(APP / "planted.html", "--focus", "#note", cwd=SCRATCH)
ok("with the server up, check prints the live link", r["proof"]["feed"] == f"http://127.0.0.1:{port}/#{r['proof']['entry']}", r["proof"])
srv.terminate(); srv.wait(timeout=10)

print("failure modes")
run, _ = check(APP / "turn1.html", "--focus", ".nope")
ok("missing selector exits 2", run.returncode == 2 and ".nope" in run.stderr, run.stderr[-200:])
run, _ = check("http://127.0.0.1:9/none", "--focus", "main")
ok("dead server exits 2", run.returncode == 2, run.stderr[-200:])
run = eye("check", APP / "turn1.html", "--focus", ".filter-bar", "--out", tempfile.mkdtemp(dir=SCRATCH))
ok("table prints tags and crops", "#2 div.filter-bar" in run.stdout and "tagged-crop.png" in run.stdout, run.stdout[:300])
ok("crops exist", all((Path(l.split()[2]).exists() and Path(l.split()[1]).exists()) for l in run.stdout.splitlines() if l.startswith("crops ")))

print("the gate")
repo = Path(tempfile.mkdtemp(dir=SCRATCH))
git = lambda *a: subprocess.run(["git", *a], cwd=repo, capture_output=True, text=True)
git("init"); git("config", "user.email", "t@t"); git("config", "user.name", "t")
(repo / "app.py").write_text("x = 1\n"); (repo / ".gitignore").write_text("eye_out/\n")
shutil.copy(APP / "turn1.html", repo / "page.html"); git("add", "-A"); git("commit", "-m", "base")
ok("no UI change passes", eye("gate", cwd=repo).returncode == 0)
(repo / "app.py").write_text("x = 2\n")
ok("backend change passes", eye("gate", cwd=repo).returncode == 0)
(repo / "page.html").write_text((APP / "turn1.html").read_text() + "\n")
run = eye("gate", cwd=repo)
ok("unchecked UI change blocks", run.returncode == 2 and "since the last eye check" in run.stderr, run.stderr)
time.sleep(1.1)
check(repo / "page.html", "--focus", ".filter-bar", cwd=repo, out=repo / "eye_out")
run = eye("gate", cwd=repo)
ok("failing check blocks and names the fault", run.returncode == 2 and "BLENDED" in run.stderr, run.stderr[:300])
(repo / ".eye-allow").write_text(".filter-bar | BLENDED\n")
check(repo / "page.html", "--focus", ".filter-bar", cwd=repo, out=repo / "eye_out")
ok("an allow line without a reason waives nothing", "BLENDED" in eye("gate", cwd=repo).stderr)
(repo / ".eye-allow").write_text(".filter-bar | BLENDED | design review 11/3\n#placeholder | * | none\n")
run, r = check(repo / "page.html", "--focus", ".filter-bar", cwd=repo, out=repo / "eye_out")
bar_codes = [i["code"] for f in r["all_flags"] if f["sel"] == "div.filter-bar" for i in f["issues"] if i["level"] == "FAIL"]
ok("an allow line with a reason waives that code only", r["allowed"] == 1 and "LOW_CONTRAST" in codes(r, "FAIL") and "BLENDED" not in bar_codes,
   (r["allowed"], bar_codes))
os.remove(repo / ".eye-allow")
time.sleep(1.1)
hook = '{"cwd": "%s"}' % repo
check(repo / "page.html", "--focus", ".filter-bar", cwd=repo, out=repo / "eye_out")
results = [eye("gate", "--hook", "--strikes", "2", stdin=hook).returncode for _ in range(3)]
ok("hook blocks twice, then hands off to a human", results == [2, 2, 0], results)
(repo / "page.html").write_text((APP / "turn2.html").read_text())
ok("stale pass does not count", eye("gate", cwd=repo).returncode == 2)
time.sleep(1.1)
run, r = check(repo / "page.html", "--focus", ".filter-bar", cwd=repo, out=repo / "eye_out")
ok("fixed and rechecked passes", run.returncode == 0 and eye("gate", cwd=repo).returncode == 0, eye("gate", cwd=repo).stderr)
gate_state = repo / "eye_out" / "state.json"
saved = json.loads(gate_state.read_text())
last_check = next(iter(saved["checks"].values()))
last_check["fails"] = [".card: DRIFT top edge is 2px off .card.", ".card: UNEVEN_GAPS gaps 20 / 16px across 3 .card.",
                       ".card: PADDING_DRIFT left padding 26px, its twins use 20px.",
                       "#copy: TEXT_DIMMER WCAG 9.12, was 9.31 before this change (-2.0%)."]
gate_state.write_text(json.dumps(saved))
ok("saved spacing and small contrast findings from old releases do not block the gate", eye("gate", cwd=repo).returncode == 0)
last_check["fails"].append("#copy: TEXT_DIMMER WCAG 8.01, was 9.31 before this change (-14%).")
gate_state.write_text(json.dumps(saved))
run = eye("gate", cwd=repo)
ok("a saved contrast regression still blocks the gate", run.returncode == 2 and "WCAG 8.01" in run.stderr, run.stderr)

lim_out = tempfile.mkdtemp(dir=SCRATCH)
run = eye("check", APP / "planted.html", "--limit", "3", "--json", "--out", lim_out)  # check() would append --limit 40
r = json.loads(run.stdout)
proof_text = Path(r["proof"]["html"]).read_text()
ok("flags beyond --limit are still listed in the proof", "not tagged (over --limit)" in proof_text, r["notes"])

print("a display:contents wrapper has no box: it clips nothing and is no surface")
run, r = check(APP / "contents_clip.html", "--focus", "#panel")
ok("content under a display:contents wrapper with overflow:hidden is measured", bool(r) and len(r["rows"]) > 0, (run.stderr or run.stdout)[-300:])
ok("its dim line fails contrast", bool(r) and "LOW_CONTRAST" in codes(r, "FAIL"), codes(r) if r else "no result")
ok("and nothing inside it reads as CLIPPED or OVERFLOW", bool(r) and len(r["rows"]) > 0 and not {"CLIPPED", "OVERFLOW"} & set(codes(r)), codes(r) if r else "no result")

shutil.rmtree(SCRATCH, ignore_errors=True)
print(f"\n{passed} passed, {len(failures)} failed")
for f in failures: print("  -", f)
sys.exit(1 if failures else 0)
