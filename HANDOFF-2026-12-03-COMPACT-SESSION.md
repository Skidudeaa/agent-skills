# HANDOFF 2026-12-03 — compact-session: reviewed, deployed to Mac + droplet, global Claude hooks

Cold-read: 2026-12-03, sonnet, 28 claims checked (5 wrong), 1 harmful, full — fixed in the next commit.

Status: DONE. Mac, GitHub and droplet are meant to sit on the same `master` commit; nothing is running.
Re-check (both lines must show `## master...origin/master` with no ahead/behind, and the same SHA):
`cd ~/agent-skills && git fetch -q && git status -sb | head -1 && git log --oneline -1 && ssh digitalocean 'cd ~/agent-skills && git fetch -q && git status -sb | head -1 && git log --oneline -1'`

## The ask (Amo, 2026-12-03)
"review my new compact skill ... then i want it working here locally and on my do droplet." Then "go" on three
follow-ups: global Claude Code hooks, merge `afterburn-3.0` into `master`, close the auto-compaction gap.

## What the skill is
`compact-session/`: `SKILL.md` tells the agent to write a Now / Next / Keep / Finish record, then use the host's
native compaction (`references/hosts.md`). `scripts/save.py` publishes it under the Git root as
`.compact-session/<slug>-<UTC>-<rand>/{state.md,meta.json,changes.json}`; the directory ignores itself with `*`.
The PreCompact hook adds `precompact.json` beside a checkpoint bound to the current session.
`scripts/capture_state.py` records staged/unstaged hunk ranges for `--watch` files.
`scripts/validate_state.py --check-resume <state.md>` exits 0 match / 1 drift / 2 error.
`scripts/hook.py` is the SessionStart/PreCompact hook for claude / codex / antigravity.

## Commits
This session:
- `ab1cbfc` skill first committed, with a fix: a `--watch` path given relative to a subdirectory was recorded as
  `missing`, and `--check-resume` then reported `match` forever (reproduced: edited the real file, still exit 0).
  `save.py` now refuses it and prints the root-relative path; a path that does not exist yet is allowed with a
  stderr note. The Keep-key error names the lowercase-hyphen format and quotes the bad line. `design.md` citation
  wording corrected; its 13%/15% and 2.19–2.45 numbers were checked against the sources and match.
- `129b78a` after a compaction no checkpoint covers, SessionStart(compact) injects branch, HEAD, up to 20 changed
  paths and "check the summary's claims against git status and git diff". Only for source `compact`, only in Git.
- `162ac69` (made on the droplet) committed its one uncommitted `lessons/SKILL.md` line.
- `ca7839d` merged `afterburn-3.0` into `master`. Clean; `README.md` was the only file changed on both sides.
- `bc13c61` `references/design.md` gained "Install and verification, 2026-12-03". `173691a` this handoff.
- Cold-read fix commit (subject starts "compact-session: guard hook"): hook commands exit 0 when `hook.py` is
  missing; `clear` and `fork` sessions also get their ID; a `git status` slower than 3 s is reported instead
  of silently dropped; docs corrected (`/hooks` is read-only, user-level `~/.codex/hooks.json` is supported).

Not this session: `76cc67e` and `76e45d0` (eye moved to the OMC guard and the signed-in Codex account) were pushed
by another session between `ca7839d` and `bc13c61`. The droplet already has them.

## Machine state
| | Mac | Droplet (`ssh digitalocean`, root) |
|---|---|---|
| Repo | `~/agent-skills`, `master` | `/root/agent-skills`, `master` (was on `afterburn-3.0`) |
| Skill links → `<repo>/compact-session` | `~/.agents/skills`, `~/.claude/skills`, `~/.gemini/config/skills`, `~/.codex/skills` | same four |
| Global Claude hooks, `~/.claude/settings.json` | SessionStart (matcher `^(startup\|clear\|fork\|compact\|resume)$`) + PreCompact (no matcher) | same |
| Hook command | `f="$HOME/.claude/skills/compact-session/scripts/hook.py"; [ ! -f "$f" ] \|\| python3 "$f" claude`, timeout 5 | same |
| Backups | `~/.claude/settings.json.bak-compact-session-20261203T224205Z` (before any hook), `...-20261204T023622Z` (before the guard) | `...-20261203T224208Z`, `...-20261204T023625Z` |

Re-check the droplet: `ssh digitalocean 'grep -c "compact-session/scripts/hook.py" ~/.claude/settings.json; for t in .agents/skills .claude/skills .gemini/config/skills .codex/skills; do test -f ~/$t/compact-session/SKILL.md && echo ok $t; done; cd ~/agent-skills && python3 -m unittest discover -s compact-session/tests 2>&1 | tail -1'`
(expect `2`, four `ok` lines, `OK`). Same commands without `ssh` on the Mac.

Live evidence (2026-12-03, before the guard): `claude -p --model haiku` in a fresh temp Git repo on each machine
returned the `--session-id claude:<uuid>` the startup hook injected. The guarded command was then run by hand:
exit 0 with `HOME` pointing nowhere, normal JSON output with the file present.

Blast radius: the hooks run in every Claude session on both machines. The links point into the working tree, so
on the Mac a saved edit to `hook.py` is live for the next session before any test or commit, and on the droplet
`git pull --ff-only` is the deploy. Run the unittest command before `./sync.sh`.

## Open queue, in order
1. **Covering-checkpoint path through a real `/compact`, never observed live.** Needs Amo at an interactive
   terminal. `mkdir` a fresh dir, `git init`, commit one file, start `claude` there, edit the file, run
   `/compact-session`, then the `/compact ...` line it prints. Proof the hooks fired (the path alone proves
   nothing, because the `/compact` focus text carries it): the post-compaction context contains
   `Checkpoint evidence check: match`, and `precompact.json` exists beside the checkpoint's `state.md`. Its
   `meta.json` must have `"session_id": "claude:<uuid>"`; `null` means the agent ignored the hook's ID and
   `SKILL.md` needs a firmer instruction. Repeat with a watched-file edit between save and `/compact` for `drift`.
   Left behind: the scratch repo, its `.compact-session/`, the transcript under `~/.claude/projects`, and
   whatever custodian / project-control hooks record for any Claude session.
2. **Codex hooks are not installed.** The Mac already has a user-level `~/.codex/hooks.json` (two PostToolUse
   entries appending to `~/.claude/changes.log`), trusted under `[hooks.state]` in `~/.codex/config.toml`, so
   user-level hooks are read. The droplet has no `~/.codex/hooks.json`. To install: back up `hooks.json` and
   `config.toml`, merge the Codex block from `references/harness-hooks.md` into the existing file (do not
   overwrite), then trust it through Codex `/hooks`. It then runs in every Codex session on that machine,
   including OMC workers and `codex exec` children. Codex PreCompact exit-code semantics are UNVERIFIED; the
   guarded command already exits 0 on a missing file. Antigravity hooks are not installed either.
3. **Optional: delete the merged branch.** PR #1 (head `afterburn-3.0`) is MERGED (2026-11-10, `gh pr list --head
   afterburn-3.0 --state all`), the remote tip is `162ac69`, which `master` contains, and the Mac has no local copy.
   First confirm the droplet is not on that branch (`ssh digitalocean 'git -C ~/agent-skills branch --show-current'`
   prints `master`), then:
   `git -C ~/agent-skills push origin --delete afterburn-3.0 && ssh digitalocean 'cd ~/agent-skills && git branch -d afterburn-3.0 && git fetch -q --prune'`
4. **no-mud tests were not run after the merge** (they need uv, Playwright 1.57.0 and its Chromium):
   `cd ~/agent-skills && uv run --python 3.12 --with pytest --with playwright==1.57.0 pytest no-mud/tests -q`.
   eye was rewritten after the merge by the other session above; its tests belong to that work (see
   `eye/SKILL.md`), not to this handoff.

## Rollback
- Hooks: delete the two groups whose command contains `compact-session/scripts/hook.py` from
  `~/.claude/settings.json` on each machine (`grep -n compact-session ~/.claude/settings.json` finds them).
  `/hooks` is read-only. This removes session-ID injection, the resume check and the uncovered-compaction report;
  the skill, its links and existing `.compact-session/` records stay. Copying a backup over the file instead
  discards every later change to that shared file (custodian, OMC and project-control edit it too).
- A checkout without `compact-session/` (an old commit, `git stash -u`, a conflicted rebase) leaves the links
  dangling. The guarded command then exits 0 and the hooks do nothing; restore the checkout (`git switch master`).

## Known limitations, not fixed
- A `## ` line inside a code fence in the record is rejected (loud error; the agent can rewrite).
- `.compact-session/` cuts are never pruned (ignored by Git, so only clutter).
- The startup hook adds one sentence (measured once: about 140 ms; about 25 tokens) to every Claude session.

## Commands
- Tests: `cd ~/agent-skills && python3 -m unittest discover -s compact-session/tests -v`
- Publish: check `git status --short` first (`./sync.sh` runs `git add -A`), then `./sync.sh "msg"` on the Mac
  (commit, `pull --rebase`, push; prints `in sync with GitHub: <sha>`). Droplet:
  `ssh digitalocean 'cd ~/agent-skills && git pull --ff-only'`
- Manual resume check: `python3 ~/.claude/skills/compact-session/scripts/validate_state.py --check-resume <state.md>`
