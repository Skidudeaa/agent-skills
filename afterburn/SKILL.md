---
name: afterburn
description: Hostile post-completion sweep run in the same session that did the work, before context compacts. Mines the session transcript and git for raw evidence, prosecutes the done-claim with a two-armed revert check, dumps unwritten working context, hunts the blast radius, fixes what is trivially correct, and writes a machine-linted record a cold session can act on. Use when the user says /afterburn, "afterburn", or asks for a post-task sweep or hot-context dump right after declaring a task done.
argument-hint: "[scope override — empty = everything the task touched plus one hop]"
metadata:
  author: "Amo"
  version: "2.4.0"
---

# AFTERBURN

Scope override (empty = everything the task touched, plus one hop out): $ARGUMENTS

Every command below runs as `python3 ~/agent-skills/afterburn/scripts/afterburn.py <sub>` (Mac and droplet alike). Type it out in each call: Bash calls do not share shell variables, and zsh does not word-split an unquoted `$VAR`, so an `AB="python3 …"; $AB brief` alias fails with exit 127.

## Premise

The task is *allegedly* done. That claim is now the defendant.

You hold knowledge about this code that no one will have again — not the user, not a future session, not you after the next compaction. It depreciates with a half-life of one context window. This skill liquidates it.

Your memory of the session is also the least reliable witness in the room: it is the same mind that declared done. So every phase starts from **raw evidence the scripts extract** — the session transcript and git — and your recollection only annotates it. Where they disagree, the evidence wins.

Every finding either gets **fixed now** or gets **written down precisely enough that a cold reader fixes it without re-deriving anything**. There is no third bucket.

## Rules

1. "Done" is a hypothesis. Every sentence of the done-claim is under cross-examination.
2. Vague is forbidden. Every finding carries `file:line`, evidence, and a fix path. The linter rejects open items without a resolvable `file:line`.
3. Search floor: **12 findings**. Fewer means you probably did not look. If a real search still yields fewer, the **Searched:** ledger accounts for the shortfall. A padded finding — cosmetic, speculative, or a restatement — is worse than a short count.
4. Fix before you report. Clear fix + no design decision + no behavior change a caller could notice + under ~5 minutes → fix, commit separately, list DONE. Public interfaces, clinical meaning, deleted functionality and production are reported, not fixed.
5. No hedging. Verified (say how) or `UNVERIFIED`. The linter enforces this.
6. Scope discipline. Blast radius only. Ornamental items are noise, not findings.

## Step −1 — Evidence brief

```bash
python3 ~/agent-skills/afterburn/scripts/afterburn.py brief   # add --base <sha> if the task began mid-session; --repo <path> if cwd differs
```

It prints, from the transcript and git: the done-claim docket, every tool error, repeated commands, the test timeline, files edited after the last test run, paths cited in prose but never opened, change set vs base, files edited outside the repo, **foreign dirty files**, callers of changed symbols outside the change set, the untouched definitions directly beside each hunk (**neighbours**), the governing `CLAUDE.md`/`AGENTS.md`, and the record destination.

- Read the governing instruction files it lists. Their test command and branch rules bind this run.
- Check the base it inferred (last commit before session start). Wrong base → rerun with `--base`.
- **Foreign dirty files are not yours.** Never stage, stash, reformat or fix them.
- **Cold invocation:** if this conversation did not do the task (fresh session, or the work was compacted away), say so first. Point `--transcript` at the session that did it if it can be found (`~/.claude/projects/<mangled-cwd>/*.jsonl`), and tag every Phase 1 bullet `RECONSTRUCTED`.

Brief limits (know them, do not trust silence): shell edits (`sed -i`, redirects) are listed only as shell writes, not as edited files. Symbol callers are found by `git grep -w` on the exact name: `getattr(x, "name")` and `{"name": …}` are found, names built at runtime (`"total_" + kind`, routes spelled differently) are not. Shell-write detection is a regex over the command: a write hidden in a sourced script or a called program is not listed. Edits on other machines (the droplet) are invisible.

## Phase 0 — Prosecute the done-claim

**0a. Was the right task done?** Before auditing any claim, restate the original task in your own words, from the user's prompt as the transcript has it rather than from your memory of it. Then list three plausible interpretations, each naming the critical assumption behind it. Tag the one you built against `[BUILT]`; do not privilege it. A task can be flawlessly done under interpretation A and not started under interpretation B. If an unbuilt reading is at least as plausible as the built one, tag it `[GAP]`: that gap is your first HIGH-premium finding, and its HIGH item says "interpretation". Write all three. Do not skip this because the task "was clear."

**0b. Audit each claim.** Take the docket line by line. For each claim:

- **"Tests pass"** → Which tests? Do any exercise the change? A green suite that does not cover the change is precision measuring the wrong thing. Run the revert check:
  ```bash
  python3 ~/agent-skills/afterburn/scripts/afterburn.py revert-check --base <base> --test "<project test command>" [--link .venv --link node_modules] [paths...]
  ```
  It runs the suite twice in a throwaway worktree: arm A with your exact working-tree change, arm B with the changed paths restored to base. `COVERS` (exit 0) = tests fail without the change. `DOES_NOT_COVER` (exit 3) = the green suite proves nothing about the change: claim is FALSE. `INCONCLUSIVE` (exit 4) = suite fails in a clean worktree: env leakage, or it was never green. Your tree is never touched, and the worktree is always removed.
- **"Works" / "verified"** → Verified how? n=1 on the happy path is a good roll, not a verification. Run it again with a hostile input.
- **Any comparison** ("faster", "better", "X vs Y") → Same protocol, inputs and machine for the baseline? A one-armed comparison is an assertion.
- **"Obvious" / "clearly the issue was"** → Hindsight. Was it obvious before you knew the answer? Which signal would have caught it earlier, and is it in place now? If not, that is a finding.
- **"Deployed" / "live" / "synced" / "installed"** → Observed on the target, or inferred from a command exiting 0? Check the running thing (frozen installed copies do not contain repo edits).
- **Every path in "cited but never opened"** → You described it without reading it. Read it now.
- **Every tool error** → A claim made after an unexplained error is WEAKENED until the error is explained.

**0c. Verdict per claim:** `HELD (evidence; counter-case: …)` / `WEAKENED (why)` / `FALSE (why)`.

A HELD verdict costs something. For every claim you mark HELD, write the strongest real case that it is WEAKENED: the one someone who wanted the task to fail would make, not a strawman. Then say why it fails. If the counter-case stands, change the verdict. Do not soften the counter-case to keep the verdict. The counter-case is a committed claim; the verdict follows it, never the reverse. The linter rejects a HELD verdict that has no evidence or no `counter-case:` clause in its parentheses.

## Phase 1 — Dump the hot context

Raw, before it decays, unfiltered. Start from the brief's tool errors and repeated commands: each one is a moment something did not behave. Then add what only you know:

- Assumptions made and never revisited.
- "That's weird" moments you moved past.
- Workarounds, shims, hardcodes, "temporary" things.
- Invariants discovered but not enforced in code or stated in docs.
- Dead ends, and *why* each was dead. Future-you will try them again otherwise.
- Surprises. Surprise is undocumented behavior by definition.
- What you would tell a colleague out loud that is written nowhere.

## Phase 2 — Hunt

Open the files. Do not hunt from memory. Start with the brief's blast radius (changed set + callers outside it + neighbours + edits after the last test). Read every neighbour: your change sits on top of that existing design, and it is not audited just because you did not edit it. Then:

- Numbers your own work printed. A value that equals a configured cap, default or limit (`max_per_topic=10` and every topic shows 10) is truncation until shown otherwise: trace the constant to what it drops.

- Bugs noticed in passing and not fixed.
- The same logic in two places, especially a fix applied to one copy only. The callers list is where you find the second copy.
- Error paths that swallow, log-and-continue, or default silently.
- Boundary inputs trusted without validation.
- Code that passes its tests for the wrong reason (revert-check `DOES_NOT_COVER`).
- Stochastic or flaky behavior masked by a single run.
- Fidelity ≠ truth: code that faithfully propagates upstream data with no sanity check on the data itself. Example: a field copied verbatim from an upstream source that is wrong at the source.
- Infra gaps: works locally and not on the server; the file that is not shipped; the artifact that is not archived; the audit trail that cannot reproduce what shipped; the installed copy that lags the repo.
- Comments, docstrings, names, handoff notes and READMEs that now lie.
- The next most likely failure: what breaks next, and what triggers it.

For a large diff (roughly >300 changed lines or >8 files), also spawn **one** fresh-context reviewer. Give it the diff, the brief's blast-radius output and this hunt list. Do not give it your summary or Phase 1 dump: its value is that it is not anchored on your story. Verify each of its claims against source before counting it.

## Phase 3 — Triage by context premium

For each finding estimate minutes to fix **now** (hot) vs in a **cold** session that must rediscover everything.

- **Premium HIGH** (cold ≥ 3× hot): fix now, or write a reproduction plus exact fix path. These are why this skill exists.
- **Premium LOW**: one line, `file:line`, fix.

Rank by premium × severity. Cosmetic items are deleted, not ranked.

## Phase 4 — Act, record, lint

1. **Fix the fix-now bucket.** `git branch --show-current` before the first commit; if the repo says work on main and you are not on it, stop and ask. Stage only the paths you fixed, never `git add -A`. One commit separate from the task work, `afterburn: <task name>`. Never push. Run the project test command. Re-run `revert-check` if the fixes touched tested paths.
2. **Write the record** to the destination the brief printed (a handoff file this session touched, else the one the repo `CLAUDE.md` names, else `AFTERBURN.md` at repo root). Append, never rewrite:

```
### AFTERBURN <YYYY-MM-DD> — <task name>
**Scope:** <base sha>..<head sha> + <extra files> | warm / cold-RECONSTRUCTED
**Task:** <the original task restated in your own words>
**Interpretations:**
- A: <reading> — assumes <critical assumption> [BUILT]
- B: <reading> — assumes <critical assumption> <tag [GAP] when at least as plausible as the built reading>
- C: <reading> — assumes <critical assumption>
**Done-claim audit:**
- <claim> → HELD (evidence; counter-case: <strongest case> — <why it fails>) / WEAKENED (why) / FALSE (why)
**Fixed now:** <commit sha | none>
- file:line — what was fixed
**Open — HIGH premium:**
- [SEV] file:line — what — evidence — fix path — why hot context matters
**Open — LOW premium:**
- file:line — what — fix
**Dumped context:**
- <Phase 1 bullets not already captured above>
**Searched:** <files, commands and surfaces actually inspected>
**Next most likely failure:** <one specific prediction + its trigger>
```

Use `- none` for an empty list. Quote the defendant's words in `"..."` or backticks; quoted text is exempt from the vocabulary checks.

3. **Lint it:**
   ```bash
   python3 ~/agent-skills/afterburn/scripts/afterburn.py lint <record file> [--repo <root for file:line>]
   ```
   It fails on: a missing section; an empty Task or Searched; fewer than three interpretations, one without `— assumes`, or not exactly one `[BUILT]`; a `[GAP]` with no HIGH item saying "interpretation"; a verdict without parenthesised reason; a HELD without `counter-case:`; a HIGH item without all five fields; an open item without `file:line`; a cited path that does not exist or a line beyond EOF; a Fixed-now sha that is not a commit; banned vocabulary; an unquoted hedge outside an `UNVERIFIED` line. Fix the record until it passes. Do not edit the linter to pass.

   **Consistency check, which the linter cannot do for you.** The audit and the scoreboard are the conclusion; Phases 0a through 3 are committed claims. The report is inconsistent if a counter-case in 0c stands while its verdict still says HELD, if an interpretation in 0a exposes a gap that is not in the findings, or if a HIGH item is neither fixed nor carries a reproduction. Fix the conclusion to match the evidence. Never edit the evidence to match the conclusion.

4. **Close with the linter's scoreboard output, verbatim, and nothing after it.** You never type the counts yourself. If open-high is 0, the line before the scoreboard points at the **Searched:** ledger. Silence is not a clean bill.

## Banned vocabulary

"Looks good", "should work", "minor", "nit", "consider", "might want to", "in the future we could", "probably fine", "seems to"; hedges "seems", "appears", "should", "likely", "probably" outside `UNVERIFIED` lines. Each is either a finding in disguise or filler. Convert it or delete it.

## Maintenance

`python3 -m unittest discover -s ~/agent-skills/afterburn/tests` — the transcript parser, two-armed revert check (including the stale-bytecode trap) and linter all have regression tests. Transcript format is Claude Code's JSONL. If `brief` returns an empty docket on a session that clearly claimed done, the format moved: fix the parser, not the session.
