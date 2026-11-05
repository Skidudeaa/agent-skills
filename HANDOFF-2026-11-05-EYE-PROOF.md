# HANDOFF 2026-11-05 — EYE shows what it saw (proof pages + live feed)

Status: built, tested, NOT yet judged by Amo. Next session opens with the presentation below and his verdict.

## The ask (Amo, 2026-11-05, verbatim gist)
"It needs to be able to show me what it's seeing or what it's deciding on ... present it during the session
in line somehow so I can see ... after hours of the agents telling me this or that it turns out they were
looking at the wrong fucking thing." Plus his DESIGN AGENT rubric (now `eye/DESIGN_AGENT.md`).

## What was built (eye/eye.py, one file, no new deps)
1. **Proof page per check** (`eye_out/proof/proof.html` + `proof.png`), built from the real pixels:
   - *Check these first*: alarms for the wrong-thing failure class — redirected (host/path changed, e.g. login
     wall), `--focus` matched N>1 elements (only the first is checked), focus has no text, dirty tree with no
     baseline.
   - *Where it looked*: whole page, everything outside the checked area dimmed, focus boxed amber; beside it
     asked-for vs rendered URL, title, match count, the focused element's own text, actions taken
     (wait/click/hover/dark/login), viewport, baseline, coverage, git branch@HEAD + uncommitted UI files, host/cwd/time.
   - *What it saw*: tabs Tagged / Before / Clean / Coverage (every measured element outlined by verdict; grey = covered).
   - *What it decided*: each flagged tag = the element cut from the screenshot (nearest-neighbour zoom),
     fill-on-behind swatch with dE + edge, text sample with Lc/WCAG, issue text; flags over `--limit` listed too.
   - *What the models said* (with `--review`): each finding pinned to its tag, which model, and the statement
     that they received exactly the Clean + Tagged crops + measured JSON.
2. **`eye serve`**: stdlib live feed, binds the Tailscale IPv4 (fallback 127.0.0.1), port 7788. Every check on
   that machine appears within 2 s, newest first, alarms in red, "Follow latest" toggle; works at phone width.
   Proofs persist in `~/.eye/feed` (last 300, `EYE_FEED` overrides). `check` prints `proof <live link>` when
   serve is up (pid-checked), else the local proof.html path.
3. Table now leads with `looked at <final url> "<title>" matched N text "..."` and `ALARM` lines.
4. `--review` prompts carry `DESIGN_AGENT.md` as "OWNER'S DESIGN BAR".
5. SKILL.md: agents must paste the `proof` line after every check and resolve ALARMs before reading FAILs.
6. `no-mud/fixtures/admit-meds/serve_live.py`: the synthetic admit-meds harness for live-tree checks.

## Evidence
- Tests: `test/test_check.py` 77/77 (15 new: proof files, per-flag element crops, feed copy, context facts,
  multi-match alarm, redirect-to-login alarm, serve feed/index/proof/live-link, design bar sent, model findings
  in proof, over-limit flags listed), `test/test_eye.py` 53/53. Run: `cd eye/test && python3 test_check.py`.
- Live run on droplet (somaNotes feat/deploy-separation, synthetic data, ~/.eye/feed on droplet):
  | check | verdict | feed entry |
  |---|---|---|
  | kernel, 1920 | FAIL 29 (BLENDED dE 1.9/3.5) — matches rejection | 20261105-110921-957-8837 |
  | production ladder, 1920, --ref kernel | PASS, dimmer 0, 24 inherited — matches acceptance | 20261105-110935-318-80 |
  | production ladder, 390 phone | FAIL 14 | 20261105-110942-131-1788 |
  | production ladder, 960 (half screen, his real use) | FAIL 14 | 20261105-110958-930-4065 |
- First real catch of its own kind: the proof's tree line showed somaNotes HEAD moving 8992de5a3 → 01b3b4269 →
  94e5ab63e during this session (another session committing). Exactly the "checked a different tree" case.
- First false alarm, fixed: admit-meds strips `?demo=1` via replaceState; redirect alarm now compares host+path only.

## Findings on the production admit-meds screen (not fixed: clinical UI, other session owns that branch)
1. `.jev .ok{color:var(--line)}` (static/css/admit-meds.css:15): "Jev sure on every field" renders #47423e on
   #0d0906, WCAG 2.0 / Lc 9 — the positive confirmation is near invisible at every width.
2. Route/frequency selects and dose inputs: #1c150f on #0d0906, dE 5.9 — still mud under the 10 dE rule.
3. `#times-mN > button`: top padding 5px vs twins' 7px.

## Present it (next session, ~5 min)
```bash
ssh digitalocean 'cd /root/agent-skills && ./sync.sh'                      # if not already pulled
ssh -f digitalocean 'setsid nohup timeout 14400 ~/.agents/skills/eye/eye.py serve >/tmp/eye-serve.log 2>&1 </dev/null &'
# open http://100.84.74.15:7788/ on iPad/second screen; the four entries above are already in the feed
# live demo: start serve_live.py 8792 ladder (see its docstring), run one check, watch it land
```
Walk: feed → kernel FAIL proof (where it looked, decided rows) → ladder PASS with Before tab → half-screen FAIL
→ finding 1 (`span.ok`).

## Questions for Amo to judge
- Is the proof's first screen (alarms + where it looked + facts) the thing that would have caught the
  "wrong thing for hours" sessions? What did those sessions get wrong that is NOT on it?
- Feed as the "in-session" surface: acceptable, or must it be inside Claude Code itself? (Claude Code shows
  images to the model, not to you; the feed on the tailnet is the only surface that reaches your eyes live.)
- Make `eye serve` a systemd user service on the droplet (always-on), yes/no.
- Fix the three admit-meds findings now, with eye in the loop?

## Unverified / limits
- `--review` against the real Terra/Argon APIs with the design bar: only the mock server path is tested.
- iPad Safari rendering of the feed: rendered headless at 390px only.
- Baselines are per viewport+URL+focus key: a new viewport's first clean run records itself, so its FAILs
  count as current debt, not inherited (that is why 960/390 show 14 FAILs that 1920 inherits).
- Very tall pages make `proof.png` long (phone: 1400x2710); proof.html is the readable form.
- Proofs keep screenshots: synthetic/de-identified data only, never somacura.icu.
