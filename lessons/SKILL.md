---
name: lessons
description: "Full distilled catalog of hard-won lessons from past sessions: testing traps, verification discipline, git/shell/deploy pitfalls, data & metrics errors, PHI/safety rules, agent orchestration, and user-communication norms. Consult when debugging, writing tests, verifying a fix, auditing, doing git surgery, deploying, measuring anything, or before shipping. Full dated war stories live in ~/.claude/lessons-archive.md."
---

# Lessons Catalog (distilled)
Top-tier rules are inlined in `~/.claude/CLAUDE.md`; this is the complete catalog. Original entries with full dated incident write-ups: `~/.claude/lessons-archive.md`. New lessons: append a one-liner to the right section here; war story to the archive.

## Evidence & diagnosis
- Read a log line's own fields (tier/limit/ids) before citing it as evidence — a limit that doesn't match the user's tier means the line is someone else's request.
- Ruling a component out of TODAY'S symptom is not ruling it healthy — keep brittle components on the fix list when narrowing a diagnosis.
- A prior fix's commit message usually says whether it ever REPRODUCED the bug — read it before treating a report as already-addressed; hardening a class without reproducing the symptom is not a fix.
- When the user says they uploaded a screenshot/file, FIND IT in the working tree before continuing (find by -newermt + git status; .heic needs pillow-heif). The user's evidence outranks your instrumentation.
- When two users see different UI, enumerate ENVIRONMENT differences (viewport width, zoom, cached bundle) before hunting role/permission gating; reproduce at the reporter's width.
- "Perpetually loading"/hang reports: read the logs (/tmp/*.log, journalctl, stderr) before guessing at root cause.
- Absence observed in a window is not absence in the corpus — grep the whole corpus before asserting a field is never written.
- A background task's output file EXISTING is not completion — 0-byte output + "started" journal records = still running; wait or read transcripts.
- A route in app.routes is not reachable — flags/middleware can 410 it; verify with one authenticated request. A 404 on /openapi.json means schema disabled, not route missing.
- Before concluding an external service is broken, probe through the transport the APP uses (its session/proxy/UA/retries) — a hand-rolled client's failure says nothing; or label the reading provisional.
- Time-filtering logs with string comparison leaks untimestamped lines (tracebacks); filter on parsed timestamps and resolve continuation lines via the next timestamped line.
- journalctl --since/--until parse LOCAL time while apps may stamp UTC — convert or use --utc before concluding absence.
- A wrong STOP costs more than a wrong fact: verify a blocking condition holds NOW before recording it, and re-verify inherited blockers instead of trusting them; check whether an artifact you already hold answers the question.
- When handed someone else's analysis of your output, judge the output on your OWN terms first, then reconcile — reading their conclusion first anchors you.
- Failing test in a file your diff never touched: `git diff HEAD --stat -- <path>` empty proves it pre-existing — but read the failure before leaving it red; a "pre-existing" red can be a clock time bomb, not a standing defect.

## Testing traps
- A verification check must not RE-DERIVE the rule it verifies — read the implementation's own constant, replay the check against its founding bug, and fail loudly if the constant can't be read.
- A working defensive guard on a degenerate input looks identical to a broken fix — probe refuse-to-empty safeguards with REALISTIC inputs.
- Truncation lies both directions: build fixtures from saved artifacts (never terminal output), and read the FULL source (check length) before calling LLM output fabricated.
- A test file that hangs or throws at import provides zero coverage, including its regression guards; fixing it surfaces masked failures that are not new breakage.
- node:test async bodies need `async` on the it() callback directly — an inner async IIFE swallows failures after the test passes.
- Mocked tests asserting SQL text never bind parameters — any raw SQL a route sends needs one real-database execution test with the route's EXACT parameter types.
- Test fixtures that pre-seed the precondition hide the bugs the code should handle — drive the real flow and vary the STARTING state (empty dirs, fresh caches, cross-thread).
- A replay harness that FIXES an input production varies is structurally incapable of reproducing the bug — list what it holds constant and check production varies none of it.
- A test whose COMMENT defends suspicious behavior is a bug reasoned into place — a decision to revisit, not a typo; read the comment before assuming the test is right.
- Write the regression fence even when confident — it can catch a defect in the fix itself.
- Keep eval datasets/fixtures OUTSIDE the corpus they measure, or the harness scores itself.
- A testability seam (e.g. _today()) must cover EVERY reader in the module in the same pass, or a frozen-clock test freezes half the world.
- Run an undefined-name lint (ruff --select F821) over production code periodically — latent NameErrors behind `or`-arms and broad excepts are untestable any other way.
- Vendored-engine swap audits: discover the test fences by grepping every test that imports the engine — never by directory convention; run everything that hits.
- Classify a suite's ROLE before counting failures as evidence: definition-of-done suites are expected-red mid-build, and per-unit suites may install per-run provider traps a batch run lacks.

## Frontend & browser verification
- Mirror the REAL production DOM in harnesses (build from the production render path), not placeholders.
- A layout assertion on a hidden element passes vacuously (0x0 satisfies every <=-bound) — assert NONZERO size before any fit/clipping bound.
- Probe `!!window.X` before page.evaluate on module state (ESM state is not on window; optional chains hide the no-op); prefer real user gestures.
- Positional before/after DOM fingerprints break when the DOM gains/loses a node — align on element identity, exclude animated properties.
- document.fonts.check() returns false for declared-but-unrendered webfonts — force-load with document.fonts.load and read FontFace status first.
- Frontend toISOString().slice(0,10) is UTC and names TOMORROW in the evening; headless Chromium defaults to UTC — pin timezone_id and derive dates from local components.
- CSS `zoom`/`transform: scale` is NOT browser zoom — never ship as an app density mode (breaks 100vh math and position: fixed); a real densify is a token+px pass.
- A global touch-target floor (44px min on `button`) destroys inline text buttons — inline buttons need min-width/height 0 + an ::after hit area; `display: inline` gets blockified back.
- Performance probes minutes after a restart measure warm-up — let it settle, re-measure, prefer the second reading.
- Passing depth/contrast numbers is not a visual verdict: put old and new side by side on content rows and write the critique (wash, dim text, disabled-looking buttons) before showing; the owner caught a brown wash the metrics passed (somaNotes 2026-11-02).

## Git & shell
- Reverting a test mutation with git checkout/restore discards ALL uncommitted edits in the file — use targeted edits or save a patch first.
- git add aborts the entire add on the first bad pathspec (staging nothing); git commit --only commits the path's FULL state — verify with git status/git show and read the diff.
- A benign git add advisory can abort an && chain while the add SUCCEEDED — a stale -F message file then ships the wrong message; write the message file first, read git show -s after.
- A trailing-slash gitignore rule does not match a same-named SYMLINK — stage explicit paths.
- Shell scripts parsing data files must handle missing/optional fields gracefully.
- When migrating storage formats, persist the new store durably BEFORE removing/renaming the old file.
- To merge past another session's uncommitted hunk in a shared checkout: save `git diff -- PATH` as a patch, stash only those paths under a unique tag, fast-forward, re-apply, diff against the saved patch, drop the stash by sha. `git commit -- PATH` commits the whole file, other sessions' hunks included.
- In Claude Code's Bash tool `set -e` does NOT stop a chain (measured 2026-11-03: `set -e; false; echo after` prints after; the command runs inside an `&&` list, where bash ignores errexit). Gate every state-changing step explicitly (`if check; then commit; fi`, or `|| exit 1` after each step) or use separate tool calls; this let conflict markers get pushed to agent-skills.

## Deploy, services & time
- systemctl show timestamps do NOT move on a reload (SIGHUP keeps the master PID) — read ps lstart of workers to tell if a config change is live.
- An `include dir/*` glob with no suffix filter makes every file live config — keep backups OUTSIDE globbed dirs; nginx -t exits 0 on conflicting-server-name warnings, so grep its output.
- Probing a MUTATING endpoint to prove it refuses something can execute the thing — confirm the guard fires at request-parse or test the model directly; check what the probe started afterwards.
- A validator on a shared model does not validate every endpoint — each endpoint has its OWN request body model; read the one you're describing.
- A 200 from a health probe proves something is listening, not that YOUR service is — probe identity (a field only your app returns), not liveness.
- A patch to a derived/human-readable artifact may never reach the file the server serves — confirm through the live endpoint, and re-run backfills for derived fields.
- Truncation repair by cutting at the last sentence punctuation can silently alter figures ("3.5 million" -> "3.") — require a verified boundary or return untrimmed.

## Data, metrics & measurement
- To measure a gate/validation change, run OLD and NEW logic over the corpus and diff verdicts — never infer the old verdict from row existence; a corpus filtered BY the thing under review cannot measure it.
- Verify a metric is real before acting on it (coverage tooling can systematically under-report, e.g. coverage.py needs concurrency=greenlet under async SQLAlchemy); probe execution directly.
- Verify the PAIRING before trusting any joined number — a NULL join key silently falls back to something plausible and wrong; print the ids you joined.
- A clean score from a PARTIAL checker is not a clean verdict — ask what the tool does NOT check before reporting green as all-clear.
- Before deleting/evicting on a metric, SPLIT it by a dimension the data carries — aggregates average best-in-class signal with anti-signal.
- Scope metric windows to the change's ship date — all-time aggregates mix pre- and post-fix eras.
- Before evicting an integration on low usage, check how LONG it has been in use — a week-old integration earns enablement + re-measure, not removal.
- When quoting a computed number into a doc others build against, carry the qualifier it was printed with ("X (plus damping)" quoted bare becomes their error).
- When two thresholds are COUPLED, a ruling on one invalidates the measurement behind the other — re-measure and re-present before applying both.
- Diagnostic measurements that size a defect must use the implementation's own constants and the guard's ship date — an invented threshold manufactures a backlog item.

## Safety, PHI & retention
- Never let a control's VISIBILITY be the safety mechanism — guard the action itself (in-progress flag, state check, server-side refusal); visibility is presentation only.
- Fixtures/exemplars derived from real production output carry PHI — synthesize every name/facility/MRN and assert on the synthetic value.
- A durable COPY of data into a new table escapes every retention/redaction sweep — grep the retention path before persisting anywhere new; match on a durable handle, not a "latest" FK.
- A doc's claim that a PHI/data path is "dormant/gated" must be re-verified at the CALL SITE — name the flag that wraps the send, read its live value, grep for sibling paths to the same vendor.
- try/except around a DB write is not fail-open if the write poisons the session (PendingRollbackError takes the caller down) — confine risky inserts in begin_nested().
- When a safety guard fires and the owner overrides it EVERY time, the guard's COPY is the defect — rewrite it to name the actual risk, and read guard logs as a time-series detector before hunting the underlying bug.

## Code structure & design
- A fallback/retry/recovery path gated on the PRIMARY succeeding is dead exactly when needed — read what gates salvage code; a fallback that retries the same call is not a fallback.
- A boolean conflating "failed" with "superseded" turns callers into silent dead-ends — separate the signals, and make explicit operations cancel the debounce they supersede.
- A comment claiming a loop is bounded is not a bound — retry paths need an explicit attempt/time budget AND a terminal state on exhaustion.
- Prompts/templates/configs exist in SEVERAL copies with one read at runtime — prove which via the call site before editing; tombstone dead copies; in DOCS delete duplicates and leave a pointer; treat a reported defect as a sample and audit siblings.
- A bare `from package import Name` can resolve to a different implementation than the sibling module you read — verify by IDENTITY (`A is B`), not by reading.
- A dead-code verdict from grepping ONE symbol is unsafe — grep every top-level symbol the file declares and confirm against a live call site; read a document before quantifying its contents from keyword greps.
- Exclude an actor by the column that NAMES it, never by a nullable column that correlates — a NULL as a category proxy is the tell; assert the predicate in the test.
- Before changing an idempotency/identity KEY shape, COUNT rows using the old shape (often 0 = free change) and grep every other builder of that key.
- Before building, verify every acceptance criterion is structurally REACHABLE — write done-criteria as "X reaches Y via Z"; if you cannot name Z it is a wish.
- UI elements that appear non-functional: investigate root cause before deleting — stubs and force-hidden features are intentional WIP.

## Agents & orchestration
- A builder agent implements YOUR spec faithfully, defects included — verify the CALLER's execution model (e.g. serial schedulers) before naming the attach point; delegation moves the typing, not the judgement.
- Spawning code-modifying agents: disjoint file ownership + DO-NOT-TOUCH lists; each runs its own build/tests before reporting; check git status for in-flight WIP first; commit shared wire-up files last.
- Contrarian/adversarial review agents must REPRODUCE the methodology independently, not reframe findings.
- Audit tools scoped to a file SUBSET produce unverified guesses about excluded files — verify each such finding against the real file before implementing.
- Ideation/brainstorm skills are the wrong tool for a settled plan — execute directly instead of dispatching divergent agents.

## Process & communication
- A user-stated workflow habit ("I always run at 80% zoom") is a PRODUCT signal — propose changing the app, not just your verification practice.
- Reference documents land as FILES IN THE REPO (same turn, cite the path), not only as hosted artifact links.
- "Review this plan" means judge the SUBSTANCE against the codebase — scaffolding defects are a footnote.
- An approved plan executes END-TO-END in one session — pause only at gates whose inputs only the owner holds.
- After shipping user-facing features, update README/docs/changelog in the same session.
- When the user is out of time, stop feature work and write a handoff capturing state, gotchas, next steps.
- A focus/priority ruling is not scope-narrowing — picking a front does not license dropping the other workstreams.
- When asked for a slash command, make a slash command — no CLI workarounds as substitutes.
- When fixing shared/global config, state the scope of the fix explicitly.
- "How do I do X" gets an explanation (teach, don't take over); operational how-tos get paste-ready command sequences.
- Work approved in scope: commit directly without re-asking; pre-flight (lint/build/tests) still runs and failures get fixed. "Ready to ship" means verified-clean.
- "Verified" must distinguish code-in-place + unit tests from behavior reproduced in the running system — say "race path not reproduced" explicitly.
- Spec != plan: when pushback says a plan is speculation, do reconnaissance against real data (rows, labels, distributions) with kill criteria — restructuring produces tidier speculation.
- "Convince me you did something" wants concrete evidence (counters, probes, before/after) — not a restatement of the diff.
- Fragile state (work only in /tmp or a scratchpad) gets copied somewhere durable in the SAME turn — a warning without the copy is useless.
- Artifacts for a named recipient lead with that recipient's section; when carried elsewhere, amalgamate into ONE self-contained piece — cut filler, never detail or emphasis.
- Collaborating-team work is what is SHIPPING, not homework to grade — lead with what is unblocked, split findings by who can act, end with a ranked ask.
- somaNotes pre-commit fingerprints and `fracture-review capture-command -- python` must run with `PATH=/root/somaNotes/venv/bin:$PATH` — bare `python` is a different interpreter (3.12) and spuriously fails a dozen corpus surfaces.
- A `preexec_fn`/pty fix must be verified under the PRODUCTION event loop: uvloop runs preexec_fn BEFORE dup2/setsid (fd 0 is still systemd's /dev/null → ENOTTY), asyncio runs it after — a green pytest under asyncio proves nothing about the served process.
- The vm-based JS suites strip `import` lines, so a wrong relative path in a template-rooted module blanks the page with every suite green; `tests/js/static-imports-resolve-2026-08-27.test.mjs` is the fence — run it after any import edit.
- Restart ≠ deploy once prod runs from a separate checkout: the served sha is `git -C <prod-dir> rev-parse HEAD`, never the restart timestamp or a probe against the dev tree — a fix was "restarted + live-verified" twice and never deployed (somaNotes, 2026-09-01).
- `bin/deploy HEAD` resolves HEAD inside the PROD clone and re-serves the old sha while printing OK — always pass the explicit sha, then `rev-parse` the clone (2026-09-02).
- Never pipe a test gate into tail/grep inside a commit/deploy chain: the pipe returns tail's status, not pytest's, and a red suite ships (2026-09-13, twice). Run the gate as its own command, check $?, then commit.
- Before `mv`-ing any directory, `find <dir> -name .git -type f` at every depth: a nested worktree (e.g. `tc_work/somaNotes`) goes prunable after a plain mv; use `git worktree move`, or `git worktree repair <newpath>` right after (2026-09-26).
- "Unpushed" counts from `--not --remotes` are only as fresh as the last fetch: `git fetch` before reporting how many commits a push will publish (2026-09-26, reported 11, was 2).
- A comparison harness must assert the module under test loaded from the tree it claims (`assert mod.__file__.startswith(tree)`): a helper that put the dev tree first on sys.path made a whole day of "production vs pending" oracle runs compare the tree to itself (2026-10-13).
- Never `open(p, "w").write(f(open(p).read()))`: the write-open truncates before the read. Read into a variable, write to a temp file, `os.replace` (2026-10-13, emptied a shared JOURNAL.md holding another session's uncommitted line; recovered from that session's transcript).
- A read-only reviewer's verdict and severity labels are claims: run its inputs on both trees and read every differing row before acting. A "GO with minors" was ten lost labels and two new false ones (2026-10-13).
- Count Placemarks before shipping a KML for Google My Maps: an import takes at most 2,000 features and 5 MB per layer (2026-10-23, the first file sent had 2,142).
- After a Vercel deploy the edge can serve a static file stale for minutes: probe with a cache-busting query (`?v=1`) before calling the deploy broken (2026-10-23).
- Before fixing review findings in a shared parser or regex helper, freeze its behavior for EVERY caller in a decision-table test; patching findings one round at a time regressed the previous round's cases twice.
- `git add` of a tracked file under a .gitignore'd dir (somaNotes `data/`) stages it but exits 1, so a following `&&` step never runs; chain such adds with `;` and check each step's own exit.
- With parallel agents on one box, `pkill -f "<script> <spec>"` kills a sibling running the same command (2026-10-26: one builder killed another); stop only PIDs you captured at launch.
- Before `bin/deploy` on a box shared with production, stop your own headless SwiftShader renders: at load average 45 the headless census smoke failed and auto-rolled back a good commit.
- A fresh `git worktree` lacks the repo's untracked assets (physioTheater `public/anatomy`): symlink them before reading test failures or capture 404s as caused by your change.
- somaNotes repo root has an `__init__.py`: a scratch worktree whose directory name is not a Python identifier (e.g. `20261026-lab`) fails every pytest with "attempted relative import with no known parent package"; name it `<date>/lab`.
- `pkill -f PATTERN` also matches the shell running it when the pattern appears in your own command line; kill by PID from `pgrep -f` filtered against the current shell, or use a pattern the parent command does not contain.
- A probe that deletes its own rows afterwards must first dump everything it will want to cite (receipt, log column, token counts) to a file; piping a long run's output through `tail` threw away the only copy of a measured run.
- Before screenshotting a surface whose content arrives asynchronously (map labels, polled lists), poll for the element you are judging with a bounded wait instead of a fixed sleep; a fixed wait that races the load makes a slow feature look like a missing one.
- A metric query that returns zero rows has not measured anything until a key census (`json_each` over the column) proves the field path exists; a todo's documented path can be wrong (somaNotes 2026-10-30: `generation_metadata.generation_payload` was empty, the box lives in `input_data.generation_payload`).
- Playwright `inner_text()` returns CSS-transformed text (`text-transform: uppercase` turns "unit unclear" into "UNIT UNCLEAR"); assert source strings with `text_content().strip()`.
- When two owner rules collide (e.g. never `#000000` vs >= 10 dE between surfaces), show the measured options and let the owner pick; never silently break one.
- Test a finished handoff with `/cold-read` before calling it done; checking its numbers is not enough, the gaps are in procedures and in state that moves within minutes (somaNotes 2026-11-03).
- Before "fixing" a value that contradicts a rule (a port, a path, a flag), grep every consumer for the established convention first: in somaNotes, tests default to 8080 because they run against production on purpose, and only the start-a-server-on-8080 hints were wrong.
- Count a test suite's cases per INPUT PATH before trusting it as coverage: the ddx attack suite had 60 cases and 0 pasted ones, so a reader that skipped every paste stayed green (somaNotes 2026-11-09).
- Before reading a harness's pass/fail, check the gate ids it printed against the ones you expected: a run can pick a different gate set from an argument's NAME and a broken checkout, and still exit 0 (somaNotes 2026-11-09).
- A score against what the user saved is anchored on whichever system wrote their starting text: before ranking a rival on it, add a measure that does not read the saved result (somaNotes 2026-11-23, one-call amend writer).
- A field on a stream or in a stored record is not a screen: before telling the user something "is listed", grep the client for a reader of that field and look at the page (2026-11-24: `unmatched_fragments` was stored for eleven weeks and drawn nowhere).
- A fix to a live path gets its own independent review before it deploys, and a live look after: on 2026-11-24 the review caught my fix splitting a problem at a `PLAN:` label, and the first browser look caught three ranking faults no test had.
- Lifting a fill that sits under text dims that text: reach a surface step by darkening the ground or sharing the fill, and let the measuring tool compare text contrast before/after. (2026-11-24)
- A CSS custom property that aliases another (`--a: var(--b)`) resolves where it is DECLARED: remapping `--b` on a descendant does not reach `--a`. Re-declare the alias in the zone or set the property directly. (2026-11-24)
- A scratch script named like a stdlib module (`html.py`, `json.py`) shadows it for every tool that puts that directory on sys.path. Never name scratch scripts after stdlib modules. (2026-11-24)
- A detached async chain started in one REPL script cannot make new tool calls after that script returns: await long multi-step work inside the script, or start ONE long command. (2026-11-24)
- On a branch other sessions deploy, a commit ships at THEIR next deploy: work that needs the owner's go lives on a side branch (worktree commit) until he says so. (2026-11-24)
- A measuring tool's exit 0 with zero rows measured is a false pass: read the row count before trusting a PASS. (2026-11-24)
- Count leftover defects in the state the user works in (pending items on screen), not the state the last run happened to use; say which state every count came from. (2026-11-24)
- A wait loop that uses `pgrep -f <command text>` matches its own shell when that text is in the loop's command line and never ends: wait on a PID or a done-file. (2026-11-25)
- A check that passes alone and fails under load with the SAME values every time is reading a different state, not noise: sample the value over time (and list running animations) before calling it a flake. (2026-11-25)
- Before a frontend deploy run the whole JS test suite, not the files named after the page you changed. (2026-11-25)
- `node --test --test-timeout` also limits each FILE: a file whose tests all pass but whose total runs past it is `cancelled`, with `# fail 0` and exit 1. Read `# cancelled`, and share one browser page across cases before adding a launch per case. (2026-11-25)
- A contrast number needs the settled surface and painted pixels: an animation can replace a background for seconds, and a gradient (`background-image`) is invisible to computed `background-color`. Measure after animations end and cross-check the mode pixel behind the text. (2026-11-25)
- When the mock account lacks the data a live-page look needs, answer only that API from the hermetic test harness by route interception and keep HTML, CSS and JS from the deployed process; do not create data on production for a look. (2026-11-25)
- A surface ladder set by fixed percentages must be modelled against ink contrast as well as step size, on every polarity: on a light theme the same percentage lands a mid-tone no ink can reach, and lightening only the card collapses the wells inside it. Try candidates by injected CSS on the live page before editing. (2026-11-26)
- To re-derive a theme token for one page (CSS), keep the theme value under a second name on the element that receives it and re-declare the token on its children: a custom property cannot read its own inherited value. Then assert on every text run in a browser test, not on a list of selectors, because each page state renders labels the others do not.
- Files under `data/` are served from the dev tree with no deploy: the What's New feed is loaded on the first request after a restart and cached in-process for an hour (`services/changelog_service.py`). Write a feed entry into the WORKING file only after its change is deployed; keep it staged or in scratch until then, and do not curl the feed in between (that request is what caches it).
- Before promising to read something back from logs or a table later, grep that a line or row records it; a promised follow-up with no telemetry behind it is a claim you cannot keep (2026-12-01).
