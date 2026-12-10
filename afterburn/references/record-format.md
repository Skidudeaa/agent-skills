# AFTERBURN Record Format, Linter Rules & Maintenance

Reference for Phase 4 and Phase 5f of `afterburn/SKILL.md`.

## Phase 4 record entry (append, never rewrite)

Write to the destination `brief` printed (a handoff file this session touched, else the one the repo `CLAUDE.md` names, else `AFTERBURN.md` at repo root). Write and lint this **before** starting Phase 5.

```markdown
### AFTERBURN <YYYY-MM-DD> — <task name>
**Scope:** <base sha>..<head sha> + <extra files> | warm / cold-RECONSTRUCTED
**Task:** <the original task restated in your own words>
**Interpretations:**
- A: <reading> — assumes <critical assumption> [BUILT]
- B: <reading> — assumes <critical assumption> <tag [GAP] when at least as plausible as the built reading>
- C: <reading> — assumes <critical assumption>
**Done-claim audit:**
- <claim> → HELD (evidence; counter-case: <strongest case> — <why it fails>) / WEAKENED (why) / FALSE (why)
**Fixed now:** <head sha> — <n> commits, <sha before the first>..<head sha> | none
- file:line — what was fixed — how it was proven
**Open — HIGH premium:**
- [SEV] file:line — what — evidence — fix path (blocked: <what stopped the fix now>) — why hot context matters
**Open — LOW premium:**
- file:line — what — fix (blocked: <why not fixed now>)
**Dumped context:**
- <Phase 1 bullets not already captured above>
**Searched:** <files, commands and surfaces actually inspected>
**Next most likely failure:** <one specific prediction + its trigger>
```

Use `- none` for an empty list. Quote the defendant's words in `"..."` or backticks; quoted text is exempt from vocabulary checks. The linter reads the first token after `**Fixed now:**` as the commit SHA, so the head SHA goes first.

## Phase 5f Swing block (append after `Next most likely failure`)

```markdown
**Swing:** LANDED | DEAD | BLOCKED | none — <the move, one sentence>
- class: <the finding class it removes> — <which items above belong to it>
- number: <what is measured>, `<command>` — base <n> → swing <n>
- branch: afterburn/swing-<slug> @ <tip sha> — <git diff --shortstat seed..HEAD> — suite <result>, revert-check <verdict>
- reviewer: <its strongest attack> — <why it failed | what it broke and the fix commit>
- merge: `git merge --no-ff afterburn/swing-<slug>`
```

Last bullet by verdict:
- `LANDED`: `- merge: \`git merge --no-ff afterburn/swing-<slug>\``
- `DEAD`: `- cause of death: <why, and what it rules out>`
- `BLOCKED`: `- blocked by: <the line or the missing thing> — next step: <exact>` (`class` and `blocked-by` are required; include the rest as far as the work got)
- `none`: `- rejected: <candidate> — <why it does not earn a branch>` or `- skipped: --no-swing`

Inside `**Swing:**`, name files **without** line numbers (lines there refer to the swing branch, and the linter resolves every `path:line` against the working tree). Open items the swing resolves stay open and say `"taken in the swing"`; they close when the user merges.

## Linter checks (`afterburn.py lint`)

Fails on:
- Missing section, empty `Task` or `Searched`
- Fewer than 3 interpretations, one without `— assumes`, or not exactly one `[BUILT]`
- A `[GAP]` with no HIGH item saying `"interpretation"`
- A verdict without parenthesized reason, or a `HELD` without `counter-case:`
- A HIGH item without all five fields, or an open item without `file:line`
- A cited path that does not exist or a line beyond EOF
- A `Fixed now` SHA that is not a commit
- Banned vocabulary or an unquoted hedge outside an `UNVERIFIED` line
- Post-swing: missing or `PENDING` swing; missing branch or mismatched tip SHA; `number` missing command in backticks or both arms; `LANDED` with equal arms

`--pre-swing` lets a record without a `**Swing:**` verdict pass; its scoreboard prints `swing: PENDING — pre-swing lint, not a closing scoreboard`, which must never appear in your closing message.

## Banned vocabulary

`"Looks good"`, `"should work"`, `"minor"`, `"nit"`, `"consider"`, `"might want to"`, `"in the future we could"`, `"probably fine"`, `"seems to"`; hedges `"seems"`, `"appears"`, `"should"`, `"likely"`, `"probably"` outside `UNVERIFIED` lines. Each is either a finding in disguise or filler — convert it or delete it.

## Maintenance

`python3 -m unittest discover -s ~/.agents/skills/afterburn/tests` — tests the transcript parser, two-armed revert check (including the stale-bytecode trap and `--keep`), and linter (including git-verified swing verdicts). Transcript format is Claude Code's JSONL; if `brief` returns an empty docket on a session that clearly claimed done, fix the parser rather than the session.
