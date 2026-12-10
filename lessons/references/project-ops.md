# Project-Specific Operational Lessons

Repo- and service-specific lessons split out of `lessons/SKILL.md` so they stay available without loading into unrelated projects.

## somaNotes
- **Python environment:** Pre-commit fingerprints and `fracture-review capture-command -- python` must run with `PATH=/root/somaNotes/venv/bin:$PATH` — bare `python` resolves to system Python 3.12 and spuriously fails a dozen corpus surfaces.
- **Worktree naming:** somaNotes repo root contains an `__init__.py`; a scratch worktree whose directory name is not a valid Python identifier (e.g. `20261026-lab`) breaks every pytest with `attempted relative import with no known parent package`. Name it `<date>/lab`.
- **JS static-import fence:** The vm-based JS suites strip `import` lines, so a bad relative path in a template-rooted module blanks the page while every suite stays green. Run `tests/js/static-imports-resolve-2026-08-27.test.mjs` after any import edit.
- **Test default port 8080:** Tests default to port 8080 intentionally because they target production; only "start a server on 8080" hints are wrong.
- **Mock-patient login:** Production login is fine for live renders using the mock-patient `dr_smith` account in `data/config/smoke_ne_login.json`.
- **Tracked files under `data/`:** `data/` is `.gitignore`d, so `git add` on a tracked file under `data/` stages it while exiting 1 (breaking `&&` chains).
- **What's New feed cache:** Files under `data/` are served directly from the dev tree without deploy. The What's New feed loads on the first request after restart and caches in-process for an hour (`services/changelog_service.py`). Write a feed entry into the working file only after its change is deployed; keep it staged or in scratch until then, and do not `curl` the feed in between (that request caches it).
- **Generation payload path:** In somaNotes SQLite telemetry, the payload box lives in `input_data.generation_payload`, not `generation_metadata.generation_payload` (always run a `json_each` key census before trusting zero-row metric queries).
- **Production event loop (`uvloop` vs `asyncio`):** A `preexec_fn`/pty fix must be verified under the production `uvloop` event loop: `uvloop` runs `preexec_fn` BEFORE `dup2`/`setsid` (fd 0 is still systemd's `/dev/null` → `ENOTTY`), whereas `asyncio` runs it after.
- **Journal/feed script:** Run the script that writes the journal and feed entry as its own command and confirm it printed ok before `git add`; a failed assert inside a chained command commits the code without them.

## physioTheater
- **Untracked assets in worktrees:** A fresh `git worktree` lacks untracked `public/anatomy` assets — symlink them before reading test failures or capture 404s as caused by your change.

## External platforms (Google My Maps, Vercel)
- **Google My Maps KML limits:** Count Placemarks before shipping a KML — Google My Maps caps imports at 2,000 features and 5 MB per layer.
- **Vercel edge staleness:** After a Vercel deploy, the edge can serve a static file stale for minutes — probe with a cache-busting query (`?v=1`) before calling the deploy broken.
