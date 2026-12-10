---
name: lessons
description: "Distilled universal catalog of hard-won lessons from past sessions: evidence & diagnosis, testing traps, browser verification, git/shell/deploy pitfalls, metrics errors, PHI/safety rules, code structure, agent orchestration, and communication norms. Consult when debugging, writing tests, verifying a fix, auditing, doing git surgery, deploying, measuring anything, or before shipping. Project-specific ops notes (somaNotes, physioTheater, KML/Vercel) live in references/project-ops.md; dated war stories live in ~/.claude/lessons-archive.md."
---

# Lessons Catalog (distilled)

Universal lessons distilled from past incidents. Project-specific operational gotchas (somaNotes, physioTheater, Google My Maps, Vercel) live in [references/project-ops.md](references/project-ops.md). Original dated incident write-ups live in `~/.claude/lessons-archive.md`. New lessons: append a one-liner to the right section here (or to `references/project-ops.md` if repo-specific) and log the war story in the archive.

## Evidence & diagnosis
- Read a log line's own fields (tier/limit/ids) before citing it as evidence — a limit that doesn't match the user's tier means the line is someone else's request.
- Ruling a component out of TODAY'S symptom is not ruling it healthy — keep brittle components on the fix list when narrowing a diagnosis.
- A prior fix's commit message usually says whether it ever REPRODUCED the bug — read it before treating a report as already-addressed; hardening a class without reproducing the symptom is not a fix.
- When the user says they uploaded a screenshot/file, FIND IT in the working tree before continuing (`find -newermt` + `git status`; `.heic` needs `pillow-heif`). The user's evidence outranks your instrumentation.
- When two users see different UI, enumerate ENVIRONMENT differences (viewport width, zoom, cached bundle) before hunting role/permission gating; reproduce at the reporter's width.
- "Perpetually loading"/hang reports: read the logs (`/tmp/*.log`, `journalctl`, stderr) before guessing at root cause.
- Absence observed in a window is not absence in the corpus — grep the whole corpus before asserting a field is never written.
- A background task's output file EXISTING is not completion — 0-byte output + "started" journal records = still running; wait or read transcripts.
- A route in `app.routes` is not reachable — flags/middleware can 410 it; verify with one authenticated request. A 404 on `/openapi.json` means schema disabled, not route missing.
- Before concluding an external service is broken, probe through the transport the APP uses (its session/proxy/UA/retries) — a hand-rolled client's failure says nothing; otherwise label the reading provisional.
- Time-filtering logs with string comparison leaks untimestamped lines (tracebacks); filter on parsed timestamps and resolve continuation lines via the next timestamped line.
- `journalctl --since/--until` parse LOCAL time while apps may stamp UTC — convert or use `--utc` before concluding absence.
- A wrong STOP costs more than a wrong fact: verify a blocking condition holds NOW before recording it, and re-verify inherited blockers instead of trusting them; check whether an artifact you already hold answers the question.
- When handed someone else's analysis of your output, judge the output on your OWN terms first, then reconcile — reading their conclusion first anchors you.
- Failing test in a file your diff never touched: empty `git diff HEAD --stat -- <path>` proves it pre-existing — still read the failure before leaving it red; it can be a clock time bomb.
- A check that passes alone and fails under load with the SAME values every time is reading a different state, not noise: sample over time and list running animations before calling it a flake.
- Before promising to read something back from logs or a table later, grep that a line or row actually records it; a promised follow-up with no telemetry behind it is a claim you cannot keep.

## Testing traps
- A verification check must not RE-DERIVE the rule it verifies — read the implementation's own constant, replay the check against its founding bug, and fail loudly if the constant can't be read.
- A working defensive guard on a degenerate input looks identical to a broken fix — probe refuse-to-empty safeguards with REALISTIC inputs.
- Truncation lies both directions: build fixtures from saved artifacts (never terminal output), and read the FULL source (check length) before calling LLM output fabricated.
- A test file that hangs or throws at import provides zero coverage, including its regression guards; fixing it surfaces masked failures that are not new breakage.
- `node:test` async bodies need `async` on the `it()` callback directly — an inner async IIFE swallows failures after the test passes.
- `node --test --test-timeout` also limits each FILE: a file whose tests all pass but whose total runs past it is `cancelled` (`# fail 0`, exit 1). Read `# cancelled`, and share one browser page across cases.
- Mocked tests asserting SQL text never bind parameters — any raw SQL a route sends needs one real-database execution test with the route's EXACT parameter types.
- Test fixtures that pre-seed the precondition hide the bugs the code should handle — drive the real flow and vary STARTING state (empty dirs, fresh caches, cross-thread).
- A replay harness that FIXES an input production varies is structurally incapable of reproducing the bug — list what it holds constant and verify production varies none of it.
- A test whose COMMENT defends suspicious behavior is a bug reasoned into place — revisit the decision before assuming the test is right.
- Write the regression fence even when confident — it often catches a defect in the fix itself.
- Keep eval datasets/fixtures OUTSIDE the corpus they measure, or the harness scores itself.
- A testability seam (e.g. `_today()`) must cover EVERY reader in the module in the same pass, or a frozen-clock test freezes half the world.
- Run an undefined-name lint (`ruff --select F821`) over production code periodically — latent `NameError`s behind `or`-arms and broad `except`s are untestable any other way.
- Vendored-engine swap audits: discover test fences by grepping every test that imports the engine — never by directory convention.
- Classify a suite's ROLE before counting failures as evidence: definition-of-done suites are expected-red mid-build, and per-unit suites may install traps a batch run lacks.
- A comparison harness must assert the module under test loaded from the tree it claims (`assert mod.__file__.startswith(tree)`); wrong `sys.path` order compares a tree to itself.
- Before fixing review findings in a shared parser or regex helper, freeze its behavior for EVERY caller in a decision-table test so round N+1 never regresses round N.
- Count a test suite's cases per INPUT PATH before trusting it as coverage (60 cases with 0 pasted inputs leaves a broken paste reader green).
- Before reading a harness's pass/fail, check the gate IDs it printed against the ones you expected — a wrong argument or broken checkout can select a different gate set and still exit 0.
- Before a frontend deploy run the whole JS test suite, not just the test files named after the page you changed.
- A surviving mutation may never have applied — read the computed value under it before calling it a coverage hole.
- A harness serving files into a live page shifts request timing: serve both arms identically, and test a late-arriving result by holding its reply back.
- Two builders on a written payload shape need one test running both real halves end to end before the joint is verified.

## Frontend & browser verification
- Mirror the REAL production DOM in harnesses (build from the production render path), not placeholders.
- A layout assertion on a hidden element passes vacuously (`0x0` satisfies every `<=` bound) — assert NONZERO size before any fit/clipping bound.
- Probe `!!window.X` before `page.evaluate` on module state (ESM state is not on `window`; optional chains hide the no-op); prefer real user gestures.
- Positional before/after DOM fingerprints break when the DOM gains/loses a node — align on element identity and exclude animated properties.
- `document.fonts.check()` returns false for declared-but-unrendered webfonts — force-load with `document.fonts.load` and read `FontFace` status first.
- Frontend `toISOString().slice(0,10)` is UTC and names TOMORROW in the evening; headless Chromium defaults to UTC — pin `timezone_id` and derive dates from local components.
- Playwright `inner_text()` returns CSS-transformed text (`text-transform: uppercase`); assert source strings with `text_content().strip()`.
- Before screenshotting async content (map labels, polled lists), poll for the target element with a bounded wait instead of a fixed sleep.
- CSS `zoom`/`transform: scale` is NOT browser zoom — never ship as an app density mode (breaks `100vh` and `position: fixed`); densify with a real token+px pass.
- A global touch-target floor (44px min on `button`) destroys inline text buttons — inline buttons need `min-width/height: 0` plus an `::after` hit area (`display: inline` gets blockified back).
- Lifting a fill under text dims that text: reach a surface step by darkening the ground or sharing the fill, and compare text contrast before/after.
- A CSS custom property alias (`--a: var(--b)`) resolves where it is DECLARED: remapping `--b` on a descendant does not reach `--a`. Re-declare the alias in the zone or keep the theme value under a second name and re-declare on children.
- A surface ladder set by fixed percentages must be modelled against ink contrast as well as step size on EVERY polarity (light and dark); try candidates via injected CSS on the live page first.
- A contrast number needs settled pixels: animations replace backgrounds for seconds and `background-image` gradients are invisible to computed `background-color` — measure after animations end and cross-check painted pixels.
- A field on a stream or stored record is not a screen: before telling the user something "is listed", grep the client for a reader and look at the rendered page.
- Passing depth/contrast numbers is not a visual verdict: inspect old and new side by side at 100% on content rows and write the critique (wash, dim text, disabled-looking buttons) before showing the owner.
- Performance probes minutes after restart measure warm-up — let it settle, re-measure, prefer the second reading.
- Flag CSS scoped to some themes + JS reading only the flag attribute = JS runs everywhere: expose the scope as a custom property the JS reads, and test an uncovered theme.
- Measure a depth/contrast step against the nearest PAINTED ancestor, not `body` — a layer in between hides the change.
- Before changing a shared CSS custom property (or what it MEANS on one theme), grep every rule that paints it and every alias defined from it.
- An element in the DOM can sit below its dialog's fold — assert it is in the viewport and topmost, then look at the screenshot.
- A redraw keyed on a revision hash never fires for fields outside it — check the hash covers everything drawn.

## Git & shell
- Reverting a test mutation with `git checkout`/`restore` discards ALL uncommitted edits in the file — use targeted edits or save a patch first.
- `git add` aborts the entire add on the first bad pathspec (staging nothing); `git commit --only` commits the path's FULL state — verify with `git status`/`git show` and read the diff.
- A benign `git add` advisory can abort an `&&` chain while the add SUCCEEDED — a stale `-F` message file then ships the wrong message; write the message file first and check `git show -s` after.
- `git add` of a tracked file under a `.gitignore`d dir stages it but exits 1, breaking `&&` chains — chain with `;` and check each exit separately.
- A trailing-slash `.gitignore` rule does not match a same-named SYMLINK — stage explicit paths.
- To merge past another session's uncommitted hunk in a shared checkout: save `git diff -- PATH`, stash only those paths under a unique tag, fast-forward, re-apply, diff against the saved patch, drop the stash by SHA.
- In Claude Code's Bash tool `set -e` does NOT stop a chain (it runs inside an `&&` list, where bash ignores `errexit`). Gate every state-changing step explicitly (`if check; then commit; fi` or `|| exit 1`) or use separate tool calls.
- Never pipe a test gate into `tail`/`grep` inside a commit/deploy chain: the pipe returns `tail`'s status, not pytest's, letting red suites ship.
- Before `mv`-ing any directory, run `find <dir> -name .git -type f`: nested worktrees go prunable after a plain `mv`; use `git worktree move` or `git worktree repair <newpath>`.
- A fresh `git worktree` lacks untracked assets — symlink them before reading test failures or 404s as caused by your change.
- "Unpushed" counts from `--not --remotes` are only as fresh as the last fetch — run `git fetch` first.
- Never `open(p, "w").write(f(open(p).read()))`: write-open truncates before read. Read into memory, write a temp file, `os.replace`.
- Never name scratch scripts after stdlib modules (`html.py`, `json.py`) — they shadow stdlib for tools adding that dir to `sys.path`.
- With parallel agents on one box, `pkill -f "<script> <spec>"` kills siblings AND matches its own shell when the pattern is in the command line; stop only captured PIDs, or wait on a PID/done-file rather than `pgrep -f`.
- A probe that deletes its own rows must dump everything it will cite (receipt, log column, token counts) to a file first — never rely on `tail`ed terminal output.
- Shell scripts parsing data files must handle missing/optional fields gracefully; when migrating storage formats, persist the new store durably BEFORE removing/renaming the old file.
- `uv cache prune` hangs silently while any `uv run`/`uvx` holds the cache — wrap it in `timeout` and chain nothing behind it.
- A private-index commit lands on the HEAD of commit time: record `BASE=$(git rev-parse HEAD)` at `read-tree`, commit only if HEAD still equals it, read `git show --stat HEAD`, then `git reset -q HEAD -- <paths>`.

## Deploy, services & time
- Restart != deploy once prod runs from a separate checkout: the served SHA is `git -C <prod-dir> rev-parse HEAD`, never a restart timestamp or dev-tree probe. Always pass an explicit SHA to deploy scripts (`bin/deploy HEAD` resolves HEAD inside the prod clone and re-serves the old SHA).
- `systemctl show` timestamps do NOT move on SIGHUP reload — check worker `ps lstart` to tell if config is live.
- An `include dir/*` glob with no suffix filter makes backups live config — keep backups outside globbed dirs; `nginx -t` exits 0 on duplicate `server_name` warnings, so grep its output.
- Probing a MUTATING endpoint to prove refusal can execute the thing — verify the guard fires at parse time or test the model directly, and check side effects afterward.
- A validator on a shared model does not validate every endpoint — each endpoint has its own request body model; read the exact one.
- A 200 from a health probe proves something is listening, not that YOUR service is — probe identity, not liveness.
- A patch to a derived artifact may never reach what the server serves — confirm through the live endpoint and re-run backfills.
- Truncation repair at the last sentence punctuation can corrupt figures (`"3.5 million"` -> `"3."`) — require a verified boundary or return untrimmed.
- On a branch other sessions deploy, a commit ships at THEIR next deploy — work needing owner approval stays on a side branch until approved.
- Before deploying on a box shared with production, stop your own headless renders so load spikes don't fail post-deploy smoke checks.
- A fix to a live path gets an independent review before deploy and a live browser look after.
- Before writing a kill switch or rollback into a handoff, render the state it leaves — "flag off" plus everything shipped since is usually unseen.
- A browser probe on a live app answers EVERY non-GET locally from the first run (pages send follow-up writes), and reads what a control does before clicking it — "open a form" can create a row.
- A flag gates only the code that reads it: unconditionally loaded static/vendored files reach everyone at deploy — compare the flag-off render against what production serves.

## Data, metrics & measurement
- To measure a gate/validation change, run OLD and NEW logic over the corpus and diff verdicts — never infer the old verdict from row existence; a corpus filtered BY the gate cannot measure it.
- Verify a metric is real before acting (`coverage.py` needs `concurrency=greenlet` under async SQLAlchemy); probe execution directly.
- Verify PAIRING before trusting joined numbers — a NULL join key silently falls back to something plausible and wrong; print joined IDs.
- A measuring tool exiting 0 with zero rows measured is a false pass: read the row count before trusting PASS.
- A metric query returning zero rows proves nothing until a key census (`json_each` over the column) confirms the field path exists.
- A clean score from a PARTIAL checker is not an all-clear — ask what the tool does NOT check.
- Before deleting/evicting on a metric, SPLIT by the dimensions the data carries, scope windows to the ship date, and check how long an integration has been live.
- A score against what the user saved is anchored on whichever system wrote their starting text — add a measure that does not read the saved result before ranking a rival.
- Count leftover defects in the state the user works in (pending items on screen), not whatever state the last run used; name the state for every count.
- Carry qualifiers when quoting computed numbers into docs (`"X (plus damping)"`); when two thresholds are COUPLED, re-measure before applying both; size defects using the implementation's own constants and ship date.

## Safety, PHI & retention
- Never let a control's VISIBILITY be the safety mechanism — guard the action itself (in-progress flag, state check, server-side refusal).
- Fixtures/exemplars derived from production output carry PHI — synthesize every name/facility/MRN and assert on the synthetic value.
- When a mock account lacks data a live-page look needs, answer only that API from a hermetic harness via route interception (keeping HTML/CSS/JS from the deployed process) — never create data on production for a look.
- A durable COPY of data into a new table escapes retention/redaction sweeps — grep retention paths first and match on a durable handle, not a "latest" FK.
- Re-verify any doc claim that a PHI/vendor path is "dormant/gated" at the CALL SITE (flag name, live value, sibling paths).
- `try/except` around a DB write is not fail-open if it poisons the session (`PendingRollbackError`) — wrap risky inserts in `begin_nested()`.
- When a safety guard fires and the owner overrides it every time, the guard's COPY is the defect — rewrite it to name the real risk and read guard logs as a time-series detector.

## Code structure & design
- A fallback/retry/recovery path gated on the PRIMARY succeeding is dead when needed; a fallback that retries the same call is not a fallback.
- A boolean conflating "failed" with "superseded" creates silent dead-ends — separate the signals and cancel superseded debounces.
- A comment claiming a loop is bounded is not a bound — require an explicit attempt/time budget AND a terminal state.
- Prompts/templates/configs often exist in SEVERAL copies with one read at runtime — prove which at the call site, tombstone dead copies, replace duplicate docs with pointers, and audit siblings.
- A bare `from package import Name` can resolve to a different implementation than the sibling file you read — verify by identity (`A is B`).
- Never declare dead code from grepping one symbol — grep every top-level symbol in the file against live call sites; read a document before quantifying it from keyword greps.
- Exclude an actor by the column that NAMES it, never by a nullable proxy column; assert the predicate in tests.
- Before changing an idempotency/identity KEY shape, count rows using the old shape and grep every builder of that key.
- Before building, write done-criteria as "X reaches Y via Z"; if you cannot name Z, it is a wish.
- Investigate root cause before deleting seemingly non-functional UI elements — stubs and force-hidden controls are often intentional WIP.
- Before "fixing" a value that seems to contradict a rule (port, path, flag), grep every consumer for the established convention first.

## Agents & orchestration
- A builder agent implements YOUR spec faithfully, defects included — verify the caller's execution model before naming the attach point; delegation moves typing, not judgement.
- Spawning code-modifying agents: disjoint file ownership + DO-NOT-TOUCH lists; each runs its own build/tests; check `git status` for WIP first; commit shared wire-up files last.
- Contrarian/adversarial reviewers must REPRODUCE the methodology independently; treat any read-only reviewer's verdict and severities as claims until you run its inputs on both trees and inspect every differing row.
- Audit tools scoped to a file SUBSET guess about excluded files — verify each such finding against the real file before implementing.
- Ideation/brainstorm skills are the wrong tool for a settled plan — execute directly.
- A detached async chain started in one REPL script cannot make new tool calls after the script returns — await multi-step work inside the script or run one long command.

## Process & communication
- A user-stated workflow habit ("I always run at 80% zoom") is a PRODUCT signal — propose fixing the app, not just verification.
- Reference documents land as FILES IN THE REPO (same turn, cite the path), not only hosted artifact links.
- "Review this plan" means judge the SUBSTANCE against the codebase — scaffolding defects are a footnote.
- An approved plan executes END-TO-END in one session — pause only at gates whose inputs only the owner holds.
- After shipping user-facing features, update README/docs/changelog in the same session.
- When the user is out of time, stop feature work and write a handoff; test a finished handoff with `/cold-read` before calling it done.
- When two owner rules collide (e.g. never `#000000` vs >= 10 dE), show measured options and let the owner pick; never silently break one.
- A focus/priority ruling is not scope-narrowing; when asked for a slash command, build a slash command; when fixing shared/global config, state the scope explicitly.
- "How do I do X" gets an explanation (teach, don't take over); operational how-tos get paste-ready commands.
- Work approved in scope: commit directly without re-asking after pre-flight checks pass. "Verified" must distinguish unit tests from live reproduction.
- Spec != plan: when pushback says a plan is speculation, do reconnaissance against real data with kill criteria — restructuring only makes tidier speculation.
- "Convince me you did something" wants concrete evidence (counters, probes, before/after), not a diff restatement.
- Copy fragile state (`/tmp` or scratchpads) somewhere durable in the SAME turn.
- Artifacts for a named recipient lead with that recipient's section; when carried elsewhere, amalgamate into ONE self-contained piece. Collaborating-team work is what is SHIPPING — lead with what is unblocked, split by actor, end with a ranked ask.
- Before saying a guard does not exist, grep for it and read its log line — a guard that fired and was overridden is a different defect.
- Before proposing a build, read the code you would change and state in one plain sentence what would differ; coin no shorthand; never re-ask for the build after "I don't understand".
