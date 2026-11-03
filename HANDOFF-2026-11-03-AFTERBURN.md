# afterburn skill v2: handoff, 2026-11-03

Status: **shipped, never run on a real task.** Source of truth is `~/agent-skills/afterburn/`
(GitHub `Skidudeaa/agent-skills`). It is linked into `~/.claude/skills`, `~/.agents/skills`,
`~/.gemini/config/skills` and `~/.codex/skills` on the Mac. It is uploaded to claude.ai as v2
(`skill_011m7mHaWAEw7UfaGzLFGRHj`, v1 kept in that skill's version history). The droplet does
not have it yet.

## What it is

A post-completion sweep that runs in the same session that did the work. v1 was prose that asked
the model to grade itself: its finding count, scoreboard and "files I called fine without reading"
were all self-reported. v2 moves those checks into `afterburn/scripts/afterburn.py` (stdlib,
Python 3.10+):

| Command | Does | Exit |
|---|---|---|
| `brief [--transcript] [--repo] [--base] [--json]` | Reads the Claude Code session JSONL and git. Prints: done-claim docket, tool errors, repeated commands, test runs with outcome read from **output** (piped runs exit 0), files edited after the last test (tool log + file mtime), paths cited in prose but never opened, change set vs base, foreign dirty files, callers of changed symbols outside the change set, governing CLAUDE.md/AGENTS.md, record destination | 0 |
| `revert-check --base <sha> --test "<cmd>" [--link .venv] [paths]` | Throwaway detached worktree. Arm A runs tests with the exact working-tree change, arm B with those paths restored to base. Purges `__pycache__` between arms. Always removes the worktree | 0 COVERS, 3 DOES_NOT_COVER, 4 INCONCLUSIVE, 2 usage |
| `lint <record> [--repo]` | Checks the last `### AFTERBURN` entry: sections present, `file:line` exists and is in range, verdicts have reasons, HIGH items have 5 fields, sha is a real commit, banned words and unquoted hedges. Prints the scoreboard it computed | 0 pass, 1 violations |

Tests: `python3 -m unittest discover -s ~/agent-skills/afterburn/tests` (13, all pass).

2.2.0 (2026-11-03, on top of the parallel 2.1.0 merge efbba0d) takes the three rules from the claude.ai-edited
text (`~/Downloads/afterburn.tgz`, v1 plus these three, no scripts) and has the linter check each one:
0a three interpretations (`**Task:**` + `**Interpretations:**`, exactly one `[BUILT]`, a `[GAP]` needs a
HIGH item naming the interpretation), 0c a `counter-case:` clause in every HELD verdict, and a consistency check
the model runs before it lints. The tarball's `install.sh` was not adopted: it copies `SKILL.md` over the
symlinked folder and does not ship `scripts/`.

## Facts learned the hard way (not written anywhere else)

- Claude Code transcript: `tool_result.is_error` reflects exit status only. `pytest | tail` reports
  success with failures in the text. Test outcome has to be read from the output.
- Permission denials arrive as `is_error` results starting `Permission to use`. They are not
  command failures.
- CPython checks a `.pyc` against (mtime, size). `git checkout` of a same-size file within the
  same second reuses stale bytecode, so the revert arm silently runs the changed code. Any revert
  harness must purge `__pycache__`. The test `RevertCheckTests.test_covers` fails if both guards
  are removed (mutation-checked).
- `git diff -U0` never shows the `def` line for a body-only edit. Blast radius walks back from
  the hunk start in the post-image file to find the enclosing definition.
- The tool call that runs `brief` has no result yet when `brief` reads the transcript; anything
  keyed on "last test" must skip calls without `result_ts`.
- The v2 `AB="python3 …"; $AB brief` alias never worked here: zsh does not word-split an unquoted
  `$AB` (exit 127, "no such file or directory: python3 /Users/…"), and Bash calls do not share shell
  variables anyway. SKILL.md now spells out `python3 ~/agent-skills/afterburn/scripts/afterburn.py`.
- `rm -rf` inside a compound Bash command is denied in this environment. Use fresh scratch dir
  names instead of cleaning up.

## Open, in order

1. **FIXED 2026-11-03** (was HIGH, `default_transcript`): picks the JSONL whose last main-thread Bash
   call is `afterburn.py brief`, polling up to 3 s because Claude Code appends the in-flight call 0-50 ms
   after the command starts (measured). No match → newest file plus a stderr warning. Test
   `test_default_transcript_is_the_session_running_brief` fails against the old code.
2. **FIXED 2026-11-03** (was MED, `last_test`): a test call with no result yet is reported as
   `IN-FLIGHT` and excluded from `last_test`, so a test started in brief's own Bash call no longer
   hides earlier edits. Test `test_in_flight_test_does_not_hide_earlier_edits` fails against the old code.
3. **[MED] `afterburn.py:419`**: callers come from `git grep -w` only, so Swift protocol
   conformance, Python `getattr` and JS string routes are missed. Possible fix: a `--callers-cmd`
   hook for Serena/LSP references.
4. `afterburn.py:41`: `SHELL_WRITE_RE` flags `cp`/`rm` inside read-only pipelines.
5. `afterburn.py:219`: the docket keeps markdown fragments (`Safe revert check.**`). Strip `**`
   before splitting.
6. **Droplet:** done 2026-11-03. Links point at `/root/agent-skills/afterburn` for claude, agents,
   codex and gemini. v2.1.0 merged in the uploaded prose package (`afterburn.tgz`): 0a three
   interpretations, HELD counter-case (linter-enforced), consistency check. The package's own
   `install.sh` was not run because it `cp`s SKILL.md through the symlink and would overwrite this repo copy.
7. **Desktop-synced copy** `~/.claude/skills/synced/*/afterburn` on the droplet now holds the
   uploaded prose-only text (no scripts). `anthropic-skills:afterburn` in Claude Code is that
   text until the claude.ai skill is re-uploaded from this repo.
8. `~/jan25/omc/afterburnSKILL.md` is the original v1 draft, untracked. Delete when convenient.

## First real run (the actual acceptance test)

Run `/afterburn` in the intel-pipeline session right after a "done". The answer key: it must
surface the **Reddit-archive gap** and the **Radev propagation** on its own. If it misses Radev,
the "Fidelity ≠ truth" hunt item is still too abstract. Fix open item 1 first.

## Where the earlier commits are

- `agent-skills` `3564ce2`: skill + scripts + tests + README row.
- `~/.claude` `a8b26b3` (local, no remote): tracks the `skills/afterburn` symlink only.
- Pre-move copy of the skill folder:
  `~/.local/share/agent-skills/replaced/20261103T084743Z/Users/thomasamosson/.claude/skills/afterburn`.
