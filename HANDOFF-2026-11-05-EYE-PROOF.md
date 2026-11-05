# HANDOFF 2026-11-05 — EYE shows what it saw (proof pages + live feed)

Cold-read: 2026-11-05, sonnet, 30 claims checked (3 wrong), 2 harmful, diff cde3183 — fixed in the next commit; stop rule hit (2 rounds), no round 3.
(round 1: 28 claims, 3 wrong, 6 harmful, full — fixed in cde3183)

Status: built, tested, NOT yet judged by Amo. Next session opens with the presentation below and his verdict.
Nothing was running at session end. Re-check: `ssh digitalocean 'ss -ltnp | grep -E ":(7788|8791|8792) " || echo none'`

## The ask (Amo, 2026-11-05, gist)
"It needs to be able to show me what it's seeing or what it's deciding on ... present it during the session
in line somehow so I can see ... after hours of the agents telling me this or that it turns out they were
looking at the wrong fucking thing." Plus his DESIGN AGENT rubric (now `eye/DESIGN_AGENT.md`, verbatim).

## What was built (eye/eye.py, one file, no new deps) — commit 4c63334
1. **Proof page per check** (`<out>/proof/proof.html` + `proof.png`), built from the real pixels:
   - *Check these first*: alarms — redirected (host/path changed), `--focus` matched N>1 elements (only the
     first is checked), focus has no text, dirty tree with no baseline.
   - *Where it looked*: whole page, outside the checked area dimmed, focus boxed amber; beside it asked-for vs
     rendered URL, title, match count, the focused element's own text, actions taken, viewport, baseline,
     coverage, git branch@HEAD + uncommitted UI files, host/cwd/time.
   - *What it saw*: tabs Tagged / Before / Clean / Coverage (every measured element outlined by verdict).
   - *What it decided*: each flagged tag = the element cut from the screenshot, fill-on-behind swatch with dE
     and edge, text sample with Lc/WCAG, issue text; flags over `--limit` listed too.
   - *What the models said* (`--review`): each finding pinned to its tag and model; states the models got
     exactly the Clean + Tagged crops + measured JSON.
2. **`eye serve`**: stdlib live feed on port 7788, binds the Tailscale IPv4, falls back to 127.0.0.1 SILENTLY if
   `tailscale ip -4` fails (pass `--host` to make a bind failure loud). Newest first, alarms in red, "Follow
   latest" on by default (any other agent's check on that machine takes over the view; click a card to pin).
   Proofs persist in `~/.eye/feed`, pruned to 300 only when a check runs; the UI lists 150. No auth, plain HTTP,
   tailnet only. Stop: `kill <pid from ~/.eye/serve.json>` (SIGTERM removes serve.json; proofs stay).
3. Table leads with `looked at <final url> "<title>" matched N text "..."`, then `ALARM` lines, then `proof <link>`.
4. `--review` prompts carry `DESIGN_AGENT.md` as "OWNER'S DESIGN BAR".
5. SKILL.md: agents paste the `proof` line after every check and resolve ALARMs before reading FAILs.
6. `no-mud/fixtures/admit-meds/serve_live.py`: synthetic admit-meds harness (real router/template/static from
   the droplet's /root/somaNotes working tree, mock Jev, falsifier med list). `ladder` mode: only
   ENABLE_OI_DEPTH_LADDER on; no argument: the falsifier's own feature_enabled (all off) = kernel.
7. `eye_out/` (or any `--out`) now writes its own `.gitignore` containing `*`, so screenshots are ignored in ANY repo
   (sync.sh-style `git add -A` included). agent-skills' root `.gitignore` also lists `eye_out/`.

## Evidence
- Tests: `cd ~/agent-skills/eye/test && python3 test_check.py && python3 test_eye.py` → 82/82 and 53/53 on the
  Mac 2026-11-05 (20 new in test_check, incl. replaceState-is-not-a-redirect, eye_out self-ignore, --ref redirect alarm, placeholder-labelled focus; proof files, per-flag element crops, feed copy, context facts,
  multi-match alarm, redirect-to-login alarm, serve feed/index/proof/live-link, design bar sent, model
  findings in proof, over-limit flags listed).
- Live runs, droplet, harness rendering /root/somaNotes working tree (feat/deploy-separation, HEAD moved during
  the session; NOT the deployed build), all `cd /root/somaNotes`, `EYE_UI="static/*,templates/*"`,
  `--focus .panel.review --wait-for "#am-meds [data-kind=med]"`, `--out` under /root/scratch/eye-live-20261105/:
  | feed entry | port | viewport | --ref | verdict |
  |---|---|---|---|---|
  | 20261105-110921-957-8837 | 8791 kernel | 1920x1080 | none (recorded clean baseline) | FAIL 29: BLENDED dE 1.9/3.5 — matches his rejection |
  | 20261105-110935-318-80 | 8792 ladder | 1920x1080 | kernel 8791 | PASS: dimmer 0, 24 inherited — matches his acceptance |
  | 20261105-110942-131-1788 | 8792 ladder | 390x844 | none | FAIL 14 |
  | 20261105-110958-930-4065 | 8792 ladder | 960x900 | none | FAIL 14 |
  The 1920 PASS is relative to the kernel (its FAILs demoted to inherited). 960/390 ran without `--ref`, so the
  same debt counts as FAIL there: it is NOT a width regression. FAIL 14 = 11 PADDING_DRIFT + span.ok LOW_CONTRAST
  + input BLENDED + select BLENDED groups (from report.json all_flags), not the `--limit 14` cap.
- The feed also holds four earlier entries (105825, 105918, 105933, 110002) from before the redirect-alarm fix;
  105825 carries a FALSE "Redirected" alarm. Delete them before presenting (commands below) or explain them.
- Real catch of its own kind: the tree line showed somaNotes HEAD moving 8992de5a3 → 01b3b4269 → 94e5ab63e during
  the runs (another session committing; at session end it was e0c038066). Exactly the "checked a different tree" case.
- First false alarm, fixed: admit-meds strips `?demo=1` via replaceState; the redirect alarm now compares host+path.

## Findings on admit-meds as the harness renders the working tree (deployed state unverified; not fixed)
Re-check deployed vs tree before quoting: `ssh digitalocean 'cd /root/somaNotes-prod && git log --oneline -1;
cd /root/somaNotes && git log --oneline -1; grep -n OI_DEPTH_LADDER /root/somaNotes-prod/data/feature_flag_overrides.json'`
1. `.jev .ok{color:var(--line)}` in static/css/admit-meds.css (line 15 at the time): "Jev sure on every field"
   renders #47423e on #0d0906, WCAG 2.0 / Lc 9 — near invisible. Fixing it makes the machine-read med list look
   more trustworthy: a clinical-meaning decision for Amo. Edit the rule, not the `--line` token.
2. `label > select` and `label > input` in the review rows: #1c150f on #0d0906, dE 5.9 — mud under the 10 dE rule.
3. `#times-mN > button` ("+ now"/"+ time"/dose chips): top padding 5px vs twins' 7px.
somaNotes is a shared checkout another session commits to; never leave an uncommitted edit there. Before any
edit: `ssh digitalocean 'cd /root/somaNotes && git branch --show-current && git log --oneline -5 && git status --short'`.

## Present it (next session, ~5 min)
```bash
# 1. pull (NOT ./sync.sh: it commits and pushes anything dirty)
ssh digitalocean 'git -C /root/agent-skills pull --ff-only && git -C /root/agent-skills log -1 --format=%h'
# 2. optional: drop the four pre-fix entries
ssh digitalocean 'cd ~/.eye/feed && rm -rf 20261105-105825-161-5369 20261105-105918-463-3690 20261105-105933-127-5112 20261105-110002-646-399'
# 3. start the feed, explicit host, then confirm it is really up
ssh digitalocean 'tailscale ip -4; ss -ltnp | grep 7788 || echo 7788-free'
ssh -f digitalocean 'setsid nohup timeout 14400 /root/agent-skills/eye/eye.py serve --host 100.84.74.15 >/tmp/eye-serve.log 2>&1 </dev/null &'
ssh digitalocean 'sleep 4; cat /tmp/eye-serve.log ~/.eye/serve.json'   # must print "eye feed  http://100.84.74.15:7788/"
# 4. open http://100.84.74.15:7788/#20261105-110921-957-8837  (direct link pins the kernel proof; cards show no ids)
# 5. live demo: harness + one check landing in the feed
#    (step 5 needs 8792 FREE first: an old harness there would be checked instead, silently)
ssh digitalocean 'ss -ltn | grep -q ":8792 " && echo "8792 BUSY: run step 6 first"; true'
ssh -f digitalocean 'mkdir -p /root/scratch/eye-demo && cd /root/scratch/eye-demo && setsid nohup timeout 3600 /root/somaNotes/.venv/bin/python /root/agent-skills/no-mud/fixtures/admit-meds/serve_live.py 8792 ladder >harness.log 2>&1 </dev/null &'
ssh digitalocean 'sleep 6; ss -ltn | grep -q ":8792 " || tail /root/scratch/eye-demo/harness.log; cd /root/somaNotes && EYE_UI="static/*,templates/*" /root/agent-skills/eye/eye.py check "http://127.0.0.1:8792/admit-meds?demo=1" --focus .panel.review --wait-for "#am-meds [data-kind=med]" --viewport 960x900 --out /root/scratch/eye-demo/out > /root/scratch/eye-demo/check.txt 2>&1; echo "exit $? (0 pass, 1 FAIL, 2 could not run)"; head -12 /root/scratch/eye-demo/check.txt'
# 6. stop both, by port, only if the process is ours; prints what it stopped and confirms the ports are free
ssh digitalocean 'for p in 8792 7788; do pid=$(ss -ltnp | grep ":$p " | grep -o "pid=[0-9]*" | head -1 | cut -d= -f2); if [ -n "$pid" ] && ps -o cmd= -p "$pid" | grep -qE "serve_live|eye.py serve"; then kill "$pid" && echo "stopped $p ($pid)"; fi; done; sleep 1; ss -ltn | grep -E ":(7788|8792) " || echo ports-free'
```
Walk: kernel FAIL proof (alarms → where it looked → decided rows) → ladder PASS with the Before tab → 960 FAIL
(explain: no --ref) → finding 1 chip.

## Questions for Amo to judge
- Would the proof's first screen have caught the "wrong thing for hours" sessions? Known blind spots: a login
  wall served at the SAME URL (no redirect) and a `--focus` that matches the wrong single element WITH text raise
  no alarm; only the page view and focus text show them. What did those sessions get wrong that is not on it?
- Feed as the "in-session" surface: acceptable, or must it be inside Claude Code? (Claude Code shows images to
  the model, not to you; the tailnet feed is the only surface that reaches your eyes live.)
- Always-on `eye serve` (systemd system unit with `After=tailscaled.service` and explicit `--host`)? It would
  publish every agent's screenshots on the droplet to the tailnet with no auth. Yes/no.
- Add a hard host deny-list in eye (refuse somacura.icu) instead of the prose rule? Today nothing in code stops
  `eye check https://somacura.icu ... --storage-state` from writing real-patient screenshots to out/ and the feed,
  and `--review` would send them to OpenAI/Google. The harness is the PHI-free route to the same template.
- Fix the three admit-meds findings now, with eye in the loop? (#1 is clinical meaning.) Not before his go AND a
  branch decision: /root/somaNotes is on feat/deploy-separation, another session's branch (workspace rule: off the
  default branch, stop and ask). Findings 2/3 may live in the ladder CSS he accepted (`css/oi-depth-ladder.css`)
  or in `admit-meds.css`: locate with `grep -n "select\|times" static/css/admit-meds.css static/css/oi-depth-ladder.css`.
  Safe shape: freeze the before page with `no-mud/fixtures/admit-meds/snapshot.py` and pass it as `--ref`; edit
  only the named files; commit by explicit path (never `-a`/`add -A`, no stash/checkout/reset); nothing reaches a
  physician until that commit deploys to /root/somaNotes-prod.

## Unverified / limits
- `--review` against the real Terra/Argon APIs with the design bar: only the mock server path is tested.
- iPad Safari rendering of the feed: rendered headless at 390px only. Tailnet ACLs for :7788 not checked.
- serve_live.py imports `tests.playwright.admit_meds_ui_falsifier` from whatever branch /root/somaNotes has
  checked out; if that file moves, the harness breaks (step 5 prints harness.log).
- Baselines are keyed by url, --ref, focus, viewport, scale, click, hover, dark AND live under `<out>/runs`: a new
  `--out` or any changed option starts with none. With uncommitted UI files in /root/somaNotes (another session)
  no baseline is recorded: you get the "no baseline" ALARM and every FAIL counts.
- Code soak (after cold-read): alarms now also inspect the `--ref` page (redirect, multi-match) — it was a live
  false PASS; and focus text falls back to value/placeholder/aria-label/alt, so a labelled search field no longer
  raises "no visible text".
- Very tall pages make `proof.png` long (phone: 1400x2710); proof.html is the readable form.
- Proofs keep screenshots: synthetic/de-identified data only, never somacura.icu.
