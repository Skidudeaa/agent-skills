# Handoff: the cold-read skill (2026-11-03)

Cold-read: 2026-11-03, sonnet, 27 claims checked (4 wrong), 3 harmful, full. All 7 fixed in the commit that added this line (push before Mac install; stdin instead of a quoted message; keep this file; 0 of 3 not 1 of 3; evidence paths; a prior use; README). Round 2 (--diff) follows.

Written for a session with no context. The skill tests a finished handoff document by having a read-only reader try to resume its work. Keep this file; mark queue items done here. Git keeps its history, and the Decisions and Rejected lists below exist only here and partly in SKILL.md.

## Where things are
- `cold-read/SKILL.md`: the procedure (6 steps), including the full hook JSON and how to prove the hook live. `cold-read/cold-reader.md`: the reader's instructions and tool list; the only copy of the rule body. `cold-read/hook.sh` + `cold-read/test-hook.sh`: reminder hook and its self-test (8 cases).
- `install.sh` links the skill into `~/.claude/skills`, `~/.agents/skills`, `~/.gemini/config/skills`, `~/.codex/skills`, and (added for this skill) any `<skill>/<name>.md` whose frontmatter has `tools:` into `~/.claude/agents/<name>.md`.
- The hook is not installed by `install.sh`. The droplet has it. Re-check: `jq -e '.hooks.PostToolUse[] | select(.matcher=="Write|Edit|MultiEdit")' ~/.claude/settings.json` (exits non-zero when missing).
- Memory pointer (droplet only): `~/.claude/projects/-root/memory/cold-read-test-handoffs.md`, indexed in that folder's `MEMORY.md`.
- Evidence (droplet scratch, held until 2026-12-31): `/root/scratch/20261103-cold-read-adjudicate/`.
  - The adjudicate report is `.adjudicate/runs/20261103-022447-686fb0/report.md`.
  - The original manual prompt is `evidence/cold-read-prompt.md`.
  - The fix that the manual run produced, which maps the 3 harmful lines, is `evidence/handoff-diff-after-cold-read.patch`.
  - `runs/` holds the three skill test outputs and a copy of the pre-fix handoff, `runs/HANDOFF-prefix-2a1577702.md`.
  - The manual run's own report exists only in the 2026-11-03 session transcript.

## Why it exists
On 2026-11-03 a 253-line somaNotes handoff had every number checked and still carried three instructions that would have caused harm. A fresh sonnet agent, given questions about the risky steps, found them:
1. Gate new CSS under a flag that was already ON, which would reach 52 users.
2. "Flag off = option A", which actually also drops A's fixes.
3. A deploy-ancestry check that printed nothing on failure.

## Decisions (measured, n=1 each; do not relitigate without new runs)
- **Questions.** Reader-derived questions alone surfaced 0 of the 3. Adding generic safety checks (gate value, what a rollback loses, silent failure, side effects) raised that to 1.5. The manual prompt's questions, aimed at the risky steps, got 3 of 3. So the writer supplies up to 5 SCENARIOS that point at risky steps without hinting at answers, and the reader keeps its own questions and checks as well.
- **Read-only.** Read-only is enforced by the reader's tool list (Read, Grep, Glob). `Bash(pattern)` entries in an agent's `tools:` are NOT enforced: a probe's `touch` succeeded under the owner's global `Bash` allow. Commit ids are therefore resolved by the writer (the GIT FACTS one-liner in SKILL.md) and passed in.
- **Loading.** Agent files load at session start. In an older session run the reader headless with the message on stdin: `claude -p --agent cold-reader < msg.md > out.md`. Stdin with `--agent` was verified 2026-11-03. Never pass the message in double quotes, never substitute `general-purpose`.
- **Rejected:**
  - An agent-type hook that spawns the reader: the trigger fires on every edit, and a 6-minute read cannot fit a hook timeout.
  - A cheaper reader: haiku is forbidden, and the findings needed reasoning.
  - A blocking commit gate: it would check a self-asserted signal, miss scratch and other repos, and block concurrent sessions.
  - An isolated `claude -p` with a throwaway HOME: a real later session has CLAUDE.md, memory and the repo too.

## Work queue
1. **Run the combined version once on the pre-fix handoff (droplet).** This means scenarios plus the reader's own questions and checks; it has not been run on this handoff.
   - Use the existing copy `runs/HANDOFF-prefix-2a1577702.md`. Do not stamp or edit the real somaNotes handoff.
   - Collect GIT FACTS with the SKILL.md one-liner from `/root/somaNotes`.
   - Write 3-5 scenarios that point at steps, not at the known faults. Examples:
     - "You start work item 3: which files, which gate, who sees it on deploy?"
     - "The owner says kill option B: what exactly do you do, what else changes?"
     - "Before suggesting a deploy you run the section 6 check: what does it print in each case?"
   - Put the message in a file and run `claude -p --agent cold-reader < msg.md > out.md`.
   - Pass: all three appear under HARMFUL IF FOLLOWED.
   - Limits on what a pass proves:
     - It is partly circular, because the scenario writer knows the answers.
     - Classification drifts between runs: `census_check.sh` changing the mock doctor's theme was rated harmful, then "close", then "safe".
     - Running from `/root/somaNotes` loads that repo's project hooks, and their injected text can land in the output.
2. **Install on the Mac.** The droplet pushed the skill on 2026-11-03; on the Mac `git -C ~/agent-skills log origin/master --oneline -- cold-read | head -1` should show a cold-read commit after syncing.
   - `cd ~/agent-skills && ./sync.sh && ./install.sh`. `sync.sh` commits anything dirty there with `git add -A` before pulling. `install.sh` moves, never deletes, anything in the way to `~/.local/share/agent-skills/replaced/<time>/`.
   - Merge the hook JSON from SKILL.md into `~/.claude/settings.json`, then run `cold-read/test-hook.sh`.
   - Prove it live in a new session by writing `handoff-x.md` and seeing "Handoff edited".
   - `jq` must be on the PATH Claude Code uses. Without it the hook stays quiet except on handoff edits, where it errors loudly.
3. **Codex and agy (owner's call).** Both receive the skill but have no reader, so a session there cannot run a cold read.
   - Option: add a Codex reader agent (format like `/root/.codex/agents/live_scribe.toml`) that points at `cold-reader.md` rather than copying it. It must set its own read-only sandbox, because `/root/.codex/config.toml` is full-access and a subagent inherits it.
   - Or say in SKILL.md that the skill is Claude Code only.
4. **Measure.** Each handoff that a later session resumes gets a `resumed <date>: wrong/missing: ...` line appended to that handoff. One real use is already reported: another session ran `cold-reader` on a digest bridge handoff. A reader saw this in the transcript; it is not verified here. After two real uses, decide whether anything else is needed. The adjudicate review said to build nothing more until then.
5. **Classification.** The v2 run found the silent deploy check but filed it under command blocks instead of HARMFUL. If item 1 repeats that, tighten the HARMFUL definition in `cold-reader.md`. One run is thin evidence either way.

## Not for this repo (droplet security note)
The restricted-tools probe run (headless `claude -p --agent cold-reader` from `/root/scratch/tmp`, 2026-11-03 ~02:35) reported that reading `somaNotes/CLAUDE.md` returned a hook-injected rule containing somaNotes dev credentials, so subagents receive them. This is not investigated. It belongs to the owner and the somaNotes setup.
