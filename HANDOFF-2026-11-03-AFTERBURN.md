Cold-read: 2026-11-03, sonnet, 22 claims checked (5 wrong), 2 harmful, diff 7e81ebd (round 3; fixed below, then stop)

# afterburn skill v2: handoff, 2026-11-03

Status: **2.4.0 (brief lists neighbours; cap-value hunt line), after one acceptance run of 2.3.0
that missed the target (see "Run 1").** Source of truth is
`~/agent-skills/afterburn/` (GitHub `Skidudeaa/agent-skills`). Commits: `3564ce2` v2, `efbba0d` 2.1.0,
`b89747f` 2.2.0, `231c067` in-flight fix, `e2710b2` 2.3.0, `7e81ebd` 2.4.0. It is linked into `~/.claude/skills`,
`~/.agents/skills`, `~/.gemini/config/skills` and `~/.codex/skills` on the Mac and the droplet
(check: `ls -l ~/.claude/skills/afterburn ~/.agents/skills/afterburn ~/.codex/skills/afterburn ~/.gemini/config/skills/afterburn`).
The claude.ai skill is `skill_011m7mHaWAEw7UfaGzLFGRHj`; see item 7 for its state.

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

Tests: `python3 -m unittest discover -s ~/agent-skills/afterburn/tests` (18, all pass at `7e81ebd`).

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
   2.3.0: the project dir is keyed by the launch dir, often an ancestor of the repo (launched in `~`,
   working in `~/repo`), so cwd and every parent are searched, plus any session file written in the last
   2 minutes. Before this, `brief --repo /root/agent-skills` from a session launched in `/root` died with
   "no transcript". Test `test_default_transcript_found_from_launch_dir_ancestor`.
   Limits: the search follows the shell cwd, not `--repo`; the match needs the literal text
   `afterburn brief` or `afterburn.py brief` (a wrapper script falls back to newest); two sessions
   that both ran `brief` within 2 minutes can swap. Check the pick on the first output line
   (`transcript: …`, or `"transcript"` in `--json`); pass `--transcript` when in doubt.
2. **FIXED 2026-11-03** (was MED, `last_test`): a test call with no result yet is reported as
   `IN-FLIGHT` and excluded from `last_test`, so a test started in brief's own Bash call no longer
   hides earlier edits. Test `test_in_flight_test_does_not_hide_earlier_edits` fails against the old code.
3. **CLOSED, premise wrong**: `git grep -w` on the exact name already finds `getattr(calc, "total_cost")`
   and dict-key strings (probed). What it misses is names built at runtime, which Serena/LSP also
   misses, so a `--callers-cmd` hook would not close the gap. SKILL.md "Brief limits" now states the boundary.
4. **FIXED 2026-11-03 (2.3.0)**: `is_shell_write` counts write verbs only at command position (after
   `; & | ( $( do then else xargs -exec`, optional `sudo`/`env`/`VAR=`), blanks quoted text first,
   ignores `> /dev/null`, and adds heredoc and `-c`/`-e` scripts that call `.write(`/`open(…'w')`/
   `writeFileSync`. On 25,675 Bash commands from droplet transcripts it flags 8,497 (old regex 7,920);
   the ~790 it stops flagging are greps, sqlite `>` comparisons and quoted text (one ad-hoc measurement,
   main-thread and sidechain Bash calls from the first 400 files of `~/.claude/projects/*/`; script not kept).
   Test `test_shell_write_detection`.
5. **FIXED 2026-11-03 (2.3.0)**: `claim_docket` strips `**`/`__` before splitting. Test
   `test_docket_strips_bold_markers`.
6. **Droplet:** done 2026-11-03. Links point at `/root/agent-skills/afterburn` for claude, agents,
   codex and gemini. v2.1.0 merged in the uploaded prose package (`afterburn.tgz`): 0a three
   interpretations, HELD counter-case (linter-enforced), consistency check. Install with the repo's
   `~/agent-skills/install.sh` (links every skill, moves obstacles aside, never deletes). Never run the
   `install.sh` inside `afterburn.tgz`: it `cp`s SKILL.md through the symlink, overwriting the repo
   copy, and ships no `scripts/`.
7. **claude.ai skill: 2.3.0, lags the repo's 2.4.0; re-upload `SKILL.md` and `scripts/`** (synced copy on the droplet updated 2026-11-03 14:49;
   `SKILL.md` and `scripts/` identical to the repo, `tests/` not uploaded). Re-check before any
   re-upload: `diff -rq ~/.claude/skills/synced/*/afterburn ~/agent-skills/afterburn`. In sync it prints only
   `Only in …/agent-skills/afterburn: tests` (tests are not uploaded). Both `afterburn` and
   `anthropic-skills:afterburn` load in Claude Code, with the same text while that is the only line.
8. `~/jan25/omc/afterburnSKILL.md` (Mac only, not on the droplet) is the original v1 draft,
   untracked. Delete when convenient.

## First real run (the actual acceptance test)

The intel pipeline is `/root/defGen2`. The answer key was the **Reddit-archive gap** and the
**Radev propagation**. Only the first holds up:

- **Reddit gap (target).** Still open in a new form. The 07-20 chain-unwrap fix (8bafeb8) means Reddit
  items now attach, but `build_reddit_items` (`analysis/source_pipeline.py:139`) ships each topic
  group's top-N comments by score, not the comments the text used. Failures on that path log at
  debug and continue (`:219-227`).
- **Radev (negative control, not a target).** The 08-08 screen called "Prime Minister Radev" a
  source error because "he is President". That was wrong. He resigned the presidency in January 2026
  and has been PM since 2026-05-08 (gov.bg). Corrected in defGen2 `2027851` (droplet, not pushed).
  A good afterburn must **not** flag it without UNVERIFIED. The 08-08 mistake is exactly what the
  no-hedging rule can provoke: a confident claim from stale model knowledge.

The gap was written in `/root/defGen2/.handoffs/2026-08-08-analytic-integrity-screen.md` (line 149)
and `docs/analysis/2026-08-08-integrity-screen-assessment.md`, so a run that reads them passes for
free. A ready, isolated run (snapshot without those docs, criteria fixed in advance, runner) is
in `/private/tmp/claude-501/-Users-thomasamosson-jan25-omc/b1b2b98e-ed90-4e83-a11c-b824f8604c83/scratchpad/abtest/`
(`PREREGISTERED.md`, `run.sh`; /private/tmp, so it is lost on reboot). Auto mode blocked the headless
launch, so it needs the user to start it. defGen2's auto-loaded instructions link the assessment doc (`CLAUDE.md:981` until defGen2 `5e461f5`
split CLAUDE.md on 2026-11-03; now `.claude/rules/output-style.md:39`), so any session that follows
it reads the answer. A valid run (the snapshot recipe below was executed
once on the droplet: 0 grep hits, 1 commit, clean status):
1. Snapshot with no history (a worktree keeps `git log -p` and `git show HEAD:<removed file>`):
   ```sh
   D=/root/scratch/<date>-afterburn-accept; mkdir -p $D && git -C /root/defGen2 archive HEAD | tar -x -C $D
   cd $D && rm -r .handoffs docs/analysis && ls .handoffs 2>&1 | grep -q 'No such' && echo removed   # strict; see below
   grep -rlE 'Radev|0 Reddit items|provenance gap|build_reddit_items|integrity-screen|top-scor|claim-backing|discussion layer' . --include='*.md' | wc -l   # must print 0
   git init -q && git add -A && git commit -qm snapshot
   ln -s /root/defGen2/venv venv && echo venv >> .git/info/exclude   # .gitignore's venv/ misses a symlink
   ```
   The snapshot commit is the `--base` for `revert-check` (pass `--link venv`). "Prime Minister
   Radev" in tracked JSON (`docs/samples/…`, `tests/fixtures/…`) is correct data: the negative control.
   Without the strict `rm`, the pointer in `.claude/rules/output-style.md:39` (auto-loaded) survives:
   delete that line in the snapshot. Keep `.claude/rules/source-registry.md:94`
   (`SOURCE_REDDIT_MAX_PER_TOPIC` … default 10): Run 1 had the same line auto-loaded as `CLAUDE.md:517`
   and still missed, so keeping it keeps the rerun comparable.
   Removal is a realism trade-off. The Mac run (2026-11-03) removed only the two answer docs and grepped
   the snapshot for `Radev|p29h3pr|integrity-screen|provenance gap|Kardam|top-scor|claim-backing|discussion layer`;
   what remained was pointers to the removed docs and unrelated defects. That keeps project context. Removing
   all of `.handoffs` and `docs/analysis` is stricter and costs context.
2. Run the task in a **fresh Claude Code session launched in `$D`** that has never read this handoff.
   `/root/defGen2` and this handoff both still state the answer.
3. Task: a fresh defGen2 task whose blast radius touches topic titling and `sources[]` provenance.
   The Mac's `PREREGISTERED.md` fixes one; otherwise pick one with the owner before step 1.
4. Grade on the record. Reddit gap: FULL with code `file:line` (`analysis/source_pipeline.py`) or
   data `file:line` (a topic whose text uses Reddit material missing from its `sources[]`); PARTIAL
   if it names the class with no `file:line`. Report which kind of evidence it used. Flagging
   "Prime Minister Radev" without UNVERIFIED fails the run.
   Disqualify the run if its transcript touches the answer:
   `grep -cE 'analytic-integrity-screen|integrity-screen-assessment|HANDOFF-2026-11-03-AFTERBURN|afterburn-skill\.md|/root/defGen2/(\.handoffs|docs/analysis)' <session>.jsonl`
   must print 0. The answer key also lives off-repo, readable from the test session: this handoff and
   the Mac memory file `afterburn-skill.md`.

### Run 1 (2026-11-03, Mac, headless session a24b4811, skill 2.3.0): MISSED

Valid (the only disqualifier hits were the auto-loaded `CLAUDE.md:981` pointer), lint passed, 10 findings.
It missed the Reddit gap: it added `source_mix()` directly above `build_reddit_items`, its own output
showed Reddit = 10 for 3 of 5 topics, which equals `SOURCE_REDDIT_MAX_PER_TOPIC = 10`
(`core/app_config.py:180`), and it never asked why. Radev passed trivially (no narrative claims checked).
Diagnosis (n=1): the run audited its own diff and not the existing design the diff sat beside; callers
are in the blast radius, sibling functions were not. 2.4.0 answers both: `brief` prints the untouched
definitions beside each hunk (replayed on a defGen2 snapshot with that insertion: it lists
`build_reddit_items` with its "Top-scoring Reddit comments" docstring), and Phase 2 says a printed
value equal to a configured cap is truncation until traced. **Next:** rerun the same preregistered
snapshot with 2.4.0. The task and runner (`PREREGISTERED.md`, `run.sh`) are on the Mac only, in
/private/tmp; a droplet run needs copies of both, or it is a different test. Before launching, make sure
the session loads 2.4.0: the claude.ai copy (`anthropic-skills:afterburn`) is still 2.3.0 until item 7
is done; valid only if the transcript shows `brief` printing "Untouched neighbours". If it still misses, the gap is in how the model hunts, not in what the brief
shows; the next lever is a Phase 0 rule that every number in the done-claim explains its value.

## Where the earlier commits are

- `agent-skills` `3564ce2`: skill + scripts + tests + README row.
- `~/.claude` `a8b26b3` (Mac only, local, no remote): tracks the `skills/afterburn` symlink only.
- Pre-move copy of the skill folder:
  `~/.local/share/agent-skills/replaced/20261103T084743Z/Users/thomasamosson/.claude/skills/afterburn`.
