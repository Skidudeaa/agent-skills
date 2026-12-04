# HANDOFF 2026-12-03 — compact-session: reviewed, deployed to Mac + droplet, global Claude hooks

Cold-read: 2026-12-03, sonnet, 39 claims checked (5 wrong), 2 harmful, diff ada614c — fixed in the next commit; stop rule hit (2 rounds), no round 3.
(round 1: 28 claims, 5 wrong, 1 harmful, full — fixed in ada614c)

Status: DONE. Mac, GitHub and droplet are meant to sit on the same `master` commit with a clean `compact-session/`.
Re-check: both `status` lines must read `## master...origin/master` (no ahead/behind), both SHAs must match, and
both `--short` lists must be empty (the skill links run the working tree, not the commit):
`cd ~/agent-skills && git fetch -q && git status -sb | head -1 && git log --oneline -1 && git status --short compact-session && ssh digitalocean 'cd ~/agent-skills && git fetch -q && git status -sb | head -1 && git log --oneline -1 && git status --short compact-session'`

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
  Pushing it marked GitHub PR #1 (head `afterburn-3.0`, base `master`) MERGED at 2026-12-03T22:40:56Z.
- `bc13c61` `references/design.md` gained "Install and verification, 2026-12-03". `173691a` this handoff.
- `ada614c` cold-read round 1: hook commands exit 0 when `hook.py` is missing; `clear` and `fork` sessions also
  get their ID; docs corrected (Claude's `/hooks` is read-only; user-level `~/.codex/hooks.json` is supported).
- Round 2 fix commit (subject starts "compact-session: cold-read round 2"): a failed or slower-than-2 s
  `git status` after an uncovered compaction is reported instead of dropped (the hook's 5 s limit can still kill
  it in a pathological repo); `design.md` stale lines corrected; this handoff corrected.

Not this session: `76cc67e` and `76e45d0` (eye moved to the OMC guard and the signed-in Codex account) were pushed
by another session between `ca7839d` and `bc13c61`. The droplet already has them.

## Machine state
| | Mac | Droplet (`ssh digitalocean`, root) |
|---|---|---|
| Repo | `~/agent-skills`, `master` | `/root/agent-skills`, `master` (was on `afterburn-3.0`) |
| Skill links → `<repo>/compact-session` | `~/.agents/skills`, `~/.claude/skills`, `~/.gemini/config/skills`, `~/.codex/skills` | same four |
| Global Claude hooks, `~/.claude/settings.json` | SessionStart (matcher `^(startup\|clear\|fork\|compact\|resume)$`) + PreCompact (no matcher) | same |
| Hook command | `f="$HOME/.claude/skills/compact-session/scripts/hook.py"; [ ! -f "$f" ] \|\| python3 "$f" claude`, timeout 5 | same |
| Backups | `~/.claude/settings.json.bak-compact-session-20261203T224205Z` (no compact-session hooks), `...-20261204T023622Z` (unguarded hooks) | `...-20261203T224208Z`, `...-20261204T023625Z`, same meaning |
| Codex hooks | `~/.codex/hooks.json` exists (two PostToolUse entries, not ours) | no `~/.codex/hooks.json` |

Re-check either machine (prefix with `ssh digitalocean '...'` for the droplet): `grep -c "compact-session/scripts/hook.py" ~/.claude/settings.json; for t in .agents/skills .claude/skills .gemini/config/skills .codex/skills; do test -f ~/$t/compact-session/SKILL.md && echo ok $t; done; ls ~/.claude/settings.json.bak-compact-session-*; ls ~/.codex/hooks.json; cd ~/agent-skills && python3 -m unittest discover -s compact-session/tests 2>&1 | tail -1`
(expect `2`, four `ok` lines, two backups, the Codex file present on the Mac only, `OK`).

Live evidence (2026-12-03, before the guard): `claude -p --model haiku` in a fresh temp Git repo on each machine
returned the `--session-id claude:<uuid>` the startup hook injected. The guarded command was then run by hand:
exit 0 with `HOME` pointing nowhere, normal JSON output with the file present.

Blast radius: the hooks run at every SessionStart and PreCompact of every Claude session on both machines, in
any project, including `claude -p` children. The links point into the working tree, so on the Mac a saved edit to
`hook.py` is live immediately, before any test or commit; stray stdout from it lands in every session's context.
On the droplet, `git pull --ff-only` is the deploy. Run the unittest command before `./sync.sh`.

## Open queue, in order
1. **Covering-checkpoint path through a real `/compact`, never observed live.** Needs Amo at an interactive
   terminal. Make a fresh dir under `$HOME` (not `/tmp`, which is a symlink on macOS), `git init`, commit one
   file, start `claude` there, edit the file, run `/compact-session`, then the `/compact ...` line it prints.
   Before `/compact`, open the new checkpoint's `meta.json`: `"watch"` must list the edited file (with no watch
   list, `validate_state.py` reports "0 watched path(s) match", so drift can never show) and `"session_id"` must
   be `claude:<uuid>` (`null` means the agent ignored the hook's ID; `SKILL.md` then needs a firmer instruction).
   Proof the hooks fired, since the path alone proves nothing (the `/compact` focus text carries it):
   `precompact.json` appears beside `state.md` (written by PreCompact), and the model, asked to quote the
   compact-session hook message it received after compaction, quotes `Checkpoint evidence check: match`.
   UNVERIFIED whether that hook text is also stored in the transcript
   (`grep -l "Checkpoint evidence check" ~/.claude/projects/*/*.jsonl`). Repeat with an edit to the watched file
   between save and `/compact` to see `drift`. Left behind: the scratch repo, its `.compact-session/`, the
   transcript under `~/.claude/projects`, and whatever custodian / project-control hooks record for any session.
2. **Codex hooks are not installed.** Codex reads a user-level `~/.codex/hooks.json`: the Mac's existing one is
   trusted under `[hooks.state]` in `~/.codex/config.toml`, with keys like `<file>:post_tool_use:0:0` that
   depend on position. To install on the Mac: back up `hooks.json` and `config.toml`; add the `SessionStart` and
   `PreCompact` events from `references/harness-hooks.md` as new keys, without inserting into or reordering the
   existing `PostToolUse` list (that would shift its keys and drop its trust); validate with
   `python3 -m json.tool ~/.codex/hooks.json >/dev/null`; then trust the new entries in Codex's own `/hooks`
   (its trust UI, unlike Claude's read-only `/hooks`). It then runs in every Codex session on the Mac, including
   OMC workers and `codex exec`. UNVERIFIED: Codex PreCompact exit-code semantics (the guard covers a missing
   file) and how untrusted hooks behave in `codex exec`. Undo: remove the two event keys from `hooks.json` and
   their `[hooks.state]` entries from `config.toml`. The droplet has no `hooks.json`; create one there.
   Antigravity hooks are not installed either.
3. **Optional: delete the merged branch.** First re-check, because the branch came from a cloud session and more
   commits could land on it: `cd ~/agent-skills && git fetch -q && git ls-remote origin afterburn-3.0 && git merge-base --is-ancestor origin/afterburn-3.0 master && echo contained && gh pr view 1 --json state,mergedAt && ssh digitalocean 'git -C ~/agent-skills branch --show-current'`
   (expect tip `162ac69…`, `contained`, `MERGED`, `master`). Then, as two separate commands so a retry can run
   either half alone: `git -C ~/agent-skills push origin --delete afterburn-3.0` and
   `ssh digitalocean 'cd ~/agent-skills && git branch -d afterburn-3.0 && git fetch -q --prune'`.
   The Mac has no local `afterburn-3.0` (`git -C ~/agent-skills branch --list afterburn-3.0` prints nothing).
4. **no-mud tests were not run after the merge** (they need uv, Playwright 1.57.0 and its Chromium):
   `cd ~/agent-skills && uv run --python 3.12 --with pytest --with playwright==1.57.0 pytest no-mud/tests -q`.
   eye was rewritten after the merge by the other session above; its tests (`eye/test/test_check.py`,
   `eye/test/test_eye.py`, `eye/test/test_local_review.py`) belong to that work, not to this handoff.

## Rollback
- Hooks: never restore a backup to roll back. `...-20261204T0236*Z` still holds the hooks, unguarded, which
  reintroduces the compaction block; `...-20261203T2242*Z` is hook-free but discards every later change to that
  shared file (custodian, OMC and project-control hooks edit it too). Instead, on each machine delete the two
  group objects (`{ "matcher"...`, `"hooks": [...] }`) whose command contains `compact-session/scripts/hook.py`.
  `grep -n compact-session ~/.claude/settings.json` gives the command lines; the groups surround them. Remove the
  comma that preceded a deleted last group; an empty `"PreCompact": []` is valid. Then
  `python3 -m json.tool ~/.claude/settings.json >/dev/null && echo valid`. Claude's `/hooks` is read-only.
  This removes session-ID injection, the resume check and the uncovered-compaction report; the skill, its links
  and existing `.compact-session/` records stay.
- A detached checkout of a commit before `ab1cbfc` (for example `162ac69`) removes `compact-session/`: the links
  dangle, both hooks exit 0 and do nothing, and `/compact-session` disappears on all four hosts, all silently.
  A checkout from `ab1cbfc` onward silently runs that commit's older `hook.py`. Either way: `git switch master`.

## Known limitations, not fixed
- A `## ` line inside a code fence in the record is rejected (loud error; the agent can rewrite).
- `.compact-session/` cuts are never pruned (ignored by Git, so only clutter).
- The startup hook adds one sentence (measured once: about 140 ms; about 25 tokens) to every Claude session.

## Commands
- Tests: `cd ~/agent-skills && python3 -m unittest discover -s compact-session/tests -v`
- Publish: `git branch --show-current` must print `master`, and check `git status --short` (`./sync.sh` runs
  `git add -A` with no branch check). Then `./sync.sh "msg"` on the Mac (commit, `pull --rebase`, push; prints
  `in sync with GitHub: <sha>`). Droplet: `ssh digitalocean 'cd ~/agent-skills && git pull --ff-only'`
- Manual resume check, run from inside the checkpoint's own repository (elsewhere it reports "workspace moved"
  as drift): `python3 ~/.claude/skills/compact-session/scripts/validate_state.py --check-resume <state.md>`
