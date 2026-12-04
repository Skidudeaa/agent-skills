# HANDOFF 2026-12-03 — compact-session: reviewed, deployed to Mac + droplet, global Claude hooks

Status: DONE and in sync. Mac, GitHub and droplet are all on `master` at the commit that added this file.
Nothing is running. Re-check sync:
`cd ~/agent-skills && git fetch -q && git status -sb | head -1 && ssh digitalocean 'cd ~/agent-skills && git fetch -q && git status -sb | head -1 && git log --oneline -1'`

## The ask (Amo, 2026-12-03)
"review my new compact skill ... then i want it working here locally and on my do droplet." Then "go" on three
follow-ups: global Claude Code hooks, merge `afterburn-3.0` into `master`, close the auto-compaction gap.

## What the skill is
`compact-session/`: `SKILL.md` tells the agent to write a Now / Next / Keep / Finish record, then use the host's
native compaction (`references/hosts.md`). `scripts/save.py` publishes it under the Git root as
`.compact-session/<slug>-<UTC>-<rand>/{state.md,meta.json,changes.json}` (dir ignores itself with `*`).
`scripts/capture_state.py` records staged/unstaged hunk ranges for `--watch` files.
`scripts/validate_state.py --check-resume <state.md>` exits 0 match / 1 drift / 2 error.
`scripts/hook.py` is the SessionStart/PreCompact hook for claude / codex / antigravity.

## Commits this session
- `ab1cbfc` skill first committed, with a fix: a `--watch` path given relative to a subdirectory was recorded as
  `missing`, and `--check-resume` then reported `match` forever (reproduced: edited the real file, still exit 0).
  `save.py` now refuses it and prints the root-relative path; a path that does not exist yet is allowed with a
  stderr note. The Keep-key error names the required lowercase-hyphen format and quotes the bad line.
  `references/design.md` citation wording corrected to the source; the 13%/15% and 2.19–2.45 numbers were
  checked against arxiv.org/html/2508.21433v3 and factory.com/news/evaluating-compression and match.
- `129b78a` after a compaction no checkpoint covers, SessionStart(compact) injects branch, HEAD, up to 20 changed
  paths and "check the summary's claims against git status and git diff". Only for source `compact`, only in Git.
  Computed at SessionStart, no state file: nothing runs between PreCompact and SessionStart(compact).
- `162ac69` (made on the droplet) committed its one uncommitted `lessons/SKILL.md` line.
- `ca7839d` merged `afterburn-3.0` into `master`. Clean; `README.md` was the only file changed on both sides.
- `bc13c61` `references/design.md` gained "Install and verification, 2026-12-03".

## Machine state
| | Mac | Droplet (`ssh digitalocean`, root) |
|---|---|---|
| Repo | `~/agent-skills`, `master` | `/root/agent-skills`, `master` (was on `afterburn-3.0`) |
| Skill links → `<repo>/compact-session` | `~/.agents/skills`, `~/.claude/skills`, `~/.gemini/config/skills`, `~/.codex/skills` | same four |
| Global Claude hooks in `~/.claude/settings.json` | SessionStart (matcher `^(startup\|compact\|resume)$`) + PreCompact | same |
| Hook command | `python3 "$HOME/.claude/skills/compact-session/scripts/hook.py" claude`, timeout 5 | same |
| Pre-hook backup | `~/.claude/settings.json.bak-compact-session-20261203T224205Z` | `/root/.claude/settings.json.bak-compact-session-20261203T224208Z` |
| compact-session tests | 19/19 | 19/19 |

Live evidence: `claude -p --model haiku` in a fresh temp Git repo on each machine returned the `--session-id
claude:<uuid>` the startup hook injected. Other suites passing after the merge: afterburn, fracture-review, relay,
residual-investigator.

## Open queue, in order
1. **Covering-checkpoint path through a real `/compact` (never observed live).** In a scratch Git repo run
   `claude`, edit a tracked file, run `/compact-session`, then the `/compact ...` line it prints. Ask: "What
   checkpoint path and evidence-check result were you given after compaction?" Expect the `state.md` path and
   `match`. Also open that checkpoint's `meta.json`: `session_id` must be `claude:<uuid>`. If it is `null`, the
   agent ignored the hook's ID and `SKILL.md` needs a firmer instruction to pass `--session-id`.
   Repeat with a watched-file edit between the save and `/compact` to see `drift`.
2. **Codex hooks are not installed.** UNVERIFIED whether Codex reads a user-level `~/.codex/hooks.json`; the
   documented setup is a project `.codex/hooks.json` trusted through `/hooks`
   (developers.openai.com/codex/hooks). Confirm before installing. Antigravity hooks are not installed either.
3. **Optional: delete the merged branch** (loses nothing; the Mac has no local copy):
   `git -C ~/agent-skills push origin --delete afterburn-3.0 && ssh digitalocean 'cd ~/agent-skills && git branch -d afterburn-3.0 && git fetch -q --prune'`
4. **no-mud and eye tests were not run after the merge** (they need uv + Playwright; their commits arrived
   unchanged from the droplet branch). no-mud:
   `cd ~/agent-skills && uv run --python 3.12 --with pytest --with playwright==1.57.0 pytest no-mud/tests -q`.
   eye: the run command was not confirmed; read `eye/test/test_check.py` and `eye/test/test_eye.py` first.

## Rollback
- Hooks: prefer deleting the two compact-session entries in `/hooks` or `~/.claude/settings.json`. Copying the
  backup over the file also discards any settings changed after 2026-12-03 22:42 UTC.
- If the skill link disappears, the hook command fails at every session start; it does not block the session
  (UNVERIFIED how Claude Code displays it).

## Known limitations, not fixed
- A `## ` line inside a code fence in the record is rejected (loud error, agent can rewrite).
- `.compact-session/` cuts are never pruned (they are ignored by Git, so only clutter).
- The startup hook adds one sentence (about 25 tokens, about 140 ms) to every Claude session on both machines.

## Commands
- Tests: `cd ~/agent-skills && python3 -m unittest discover -s compact-session/tests -v`
- Sync: `./sync.sh "msg"` on the Mac (adds everything, commits, `pull --rebase`, pushes); droplet:
  `ssh digitalocean 'cd ~/agent-skills && git pull --ff-only'`
- Manual resume check: `python3 ~/.claude/skills/compact-session/scripts/validate_state.py --check-resume <state.md>`
