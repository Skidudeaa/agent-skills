---
name: cold-read
description: "Test a finished handoff before calling it done: a read-only sonnet reader resumes its work on paper and spot-checks its claims. Use when a handoff for a later session (HANDOFF*.md, .handoffs/...) is finished, and again with --diff after fixing what a cold read found. Not for a short status note (no work queue and no commands to run)."
argument-hint: "<handoff-path> [--diff <fix-commit>]"
---

# Cold read

A handoff with every number checked still carried three instructions that would have hurt users (2026-11-03): gating new CSS under a flag that was already on, a rollback that silently dropped fixes, and a deploy check that printed nothing on failure. Only a fresh reader trying to do the work found them. The reader's instructions live in `cold-reader.md` next to this file; do not restate them.

1. **Commit the handoff** (or save it), then from the repo collect GIT FACTS:
   ```sh
   H=<handoff>; grep -oE '\b[0-9a-f]{7,40}\b' "$H" | grep '[a-f]' | sort -u | while read -r s; do git cat-file -e "$s^{commit}" 2>/dev/null && git log -1 --format='ok %h %s' "$s" || echo "MISSING $s"; done
   ```
   With `--diff <fix-commit>`, also collect DIFF: `git show <fix-commit> -- <handoff> | grep '^+[^+]'`.
2. **Write up to 5 SCENARIOS** for the riskiest steps (deploys, flag flips, anything users see, rollbacks, account or data changes), one line each: "You are about to <step> / the owner says <X>: what exactly do you do, who is affected, what else changes?" Point at where the risk is, never at what you think the answer is. Measured 2026-11-03 on the same pre-fix handoff: the reader's own questions surfaced 0 of 3 known harmful instructions (1.5 with its generic safety checks); a run with scenario questions surfaced 3 of 3.
3. **Spawn the reader** with a message holding the handoff path, GIT FACTS, SCENARIOS and DIFF:
   `Agent(subagent_type: "cold-reader", ...)`. Agent files load at session start, so if that type is missing run it headless instead, in the background, from the repo: write the message to a file and pass it on stdin, `claude -p --agent cold-reader < msg.md > <scratch>/cold-read-<date>.md`. Never put the message inside double quotes on the command line: backticks and `$(` in scenario text would run as shell commands. A failed run shows only on stderr and an empty or short output file.
   Never substitute `general-purpose`: it can write and run commands, and `Bash(...)` patterns in an agent's tool list are not enforced (measured 2026-11-03). Read-only comes from the reader having only Read, Grep and Glob.
4. **Fix HARMFUL IF FOLLOWED and WRONG OR STALE first**, then the rest. For live state, add the command that re-checks it rather than a newer value. Put the reader's `Cold-read:` line at the top of the handoff, replacing any older one.
5. **Stop rule.** If the round found anything wrong or harmful, commit the fixes and run again with `--diff <that commit>`. Done when a round finds 0 wrong and 0 harmful. After two rounds, stop and tell the owner what is left.
6. **Report** to the owner: the stamp line and what was fixed. The next session that resumes from the handoff appends `resumed <date>: wrong/missing: ...` (or `none`), which is the real measure.

A deterministic hook (`hook.sh`, self-test `test-hook.sh`) reminds the writer after any edit to a file named `handoff*.md`. Install on a new machine: `./install.sh` links the skill and the reader; merge this into the `hooks.PostToolUse` array of `~/.claude/settings.json` (do not replace existing hooks):
```json
{"matcher": "Write|Edit|MultiEdit", "hooks": [{"type": "command", "command": "f=\"$HOME/.agents/skills/cold-read/hook.sh\"; [ ! -f \"$f\" ] || \"$f\"", "timeout": 10}]}
```
Check it is there with `jq -e '.hooks.PostToolUse[] | select(.matcher=="Write|Edit|MultiEdit")' ~/.claude/settings.json`, run `test-hook.sh`, then prove it live: in a new session write a file named `handoff-x.md` and look for "Handoff edited" in context.
