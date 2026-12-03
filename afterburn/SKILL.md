---
name: afterburn
description: Hostile post-completion sweep run in the same session that did the work, before context compacts. Mines the session transcript and git for raw evidence, prosecutes the done-claim with a two-armed revert check, dumps unwritten working context, hunts the blast radius, fixes everything it can prove at any size, takes one structural swing on an isolated branch, and writes a machine-linted record a cold session can act on. Use when the user says /afterburn, "afterburn", or asks for a post-task sweep or hot-context dump right after declaring a task done.
argument-hint: "[scope override — empty = everything the task touched plus one hop] [--no-swing]"
metadata:
  author: "Amo"
  version: "3.0.0"
---

# AFTERBURN

Scope override (empty = everything the task touched, plus one hop out): $ARGUMENTS

`--no-swing` anywhere in the arguments skips Phase 5. Everything else in them is scope.

Every command below runs as `python3 ~/agent-skills/afterburn/scripts/afterburn.py <sub>` (Mac and droplet alike). Type it out in each call: Bash calls do not share shell variables, and zsh does not word-split an unquoted `$VAR`, so an `AB="python3 …"; $AB brief` alias fails with exit 127.

## Premise

The task is *allegedly* done. That claim is now the defendant.

You hold knowledge about this code that no one will have again — not the user, not a future session, not you after the next compaction. It depreciates with a half-life of one context window. This skill liquidates it.

Your memory of the session is also the least reliable witness in the room: it is the same mind that declared done. So every phase starts from **raw evidence the scripts extract** — the session transcript and git — and your recollection only annotates it. Where they disagree, the evidence wins.

Every finding either gets **fixed now** or gets **written down precisely enough that a cold reader fixes it without re-deriving anything**. There is no third bucket. The two are not equals: fixing is the job, and writing down is what you do when something outside you blocks the fix.

## License

This skill used to stop at the easy fruit: five-minute fixes, nothing a caller could notice, everything else filed for later. That left the most valuable thing you hold, the map of what this code ought to be, to die in a note nobody rebuilds from. That limit is gone.

**Reckless in scope. Strict in evidence.** You fix anything you can prove, at any size, without asking. You delete the module, rewrite the parser, change the interface and every caller, on a swing branch nothing depends on. What you never do is claim any of it without the two-armed proof. Bigger moves, never sloppier ones.

Reversibility is what buys the freedom. Everything you do here is a local commit or a local branch, and a commit is an experiment that costs one `git revert`. So the only absolute lines are the things git cannot undo (Rule 7). A reverted commit is a cheap experiment. A hot-context fix filed as a cold-context note is an expensive nothing.

## Rules

1. "Done" is a hypothesis. Every sentence of the done-claim is under cross-examination.
2. Vague is forbidden. Every finding carries `file:line`, evidence, and a fix path. The linter rejects open items without a resolvable `file:line`.
3. Search floor: **12 findings**. Fewer means you probably did not look. If a real search still yields fewer, the **Searched:** ledger accounts for the shortfall. A padded finding — cosmetic, speculative, or a restatement — is worse than a short count.
4. **Fix is the default; the record is the fallback.** The gate is proof, not size and not minutes. A fix lands on the working branch when a test fails without it and passes with it. When no such test exists, write it, then run `revert-check --keep <that test>`. No asking. An item left open is an admission, and it names its blocker: a decision only the user can make, a contract that has to break (that goes to the swing), an absolute line, or evidence out of reach. Appetite is not a blocker.
5. No hedging. Verified (say how) or `UNVERIFIED`. The linter enforces this. `UNVERIFIED` is for evidence beyond your reach, not evidence you did not go get. If the harness does not exist, build it.
6. Scope. The sweep stays in the blast radius, and ornamental items are noise, not findings. The swing goes wherever its class lives.
7. **Absolute lines: what git cannot undo.** Never push. Never deploy or touch production (tree, service, data). Never run a migration against, or delete from, a live data store. Never stage, stash, reformat or fix foreign dirty files. Never write on another machine. Never edit the linter or bend a test to get a pass. Hooks and gates the repo installs are the sheriff: when one stops you, you are stopped, and you do not route around it. Everything not on this list is yours.
8. **Contracts break only on the swing branch.** The working branch takes fixes where the old behavior was the bug. Changing what a public interface promises, deleting a feature, or changing clinical meaning (a threshold, a dose, a rule a clinician reads) happens in Phase 5, where the user merges it deliberately.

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
  python3 ~/agent-skills/afterburn/scripts/afterburn.py revert-check --base <base> --test "<project test command>" [--keep <test path>] [--link .venv --link node_modules] [paths...]
  ```
  It runs the suite twice in a throwaway worktree: arm A with your exact working-tree change, arm B with the changed paths restored to base. `COVERS` (exit 0) = tests fail without the change. `DOES_NOT_COVER` (exit 3) = the green suite proves nothing about the change: claim is FALSE. `INCONCLUSIVE` (exit 4) = suite fails in a clean worktree: env leakage, or it was never green. Your tree is never touched, and the worktree is always removed. The test command runs under `sh`, so no bashisms in it.
  **A test written or edited this session goes in `--keep`.** Without it arm B reverts the test file along with the source, the new test vanishes, the old tests pass alone, and the verdict is `DOES_NOT_COVER` however good the test is. `--keep tests/test_calc.py` (file or directory, repeatable) holds it at its changed state in both arms and reverts everything else. It corrupts `COVERS` too: a test command that names the new file fails arm B on the missing file. The script prints a note whenever reverted paths look like tests; a verdict carrying that note is about the missing tests, not the change. Re-run with `--keep`.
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
- The thing you kept working around: the module, layer or file that made every step of the task harder than it had to be. This is a swing candidate.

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

## Phase 3 — Triage by context premium, then name the class

For each finding estimate minutes to fix **now** (hot) vs in a **cold** session that must rediscover everything.

- **Premium HIGH** (cold ≥ 3× hot): these are why this skill exists. Fix them now. A reproduction plus exact fix path is the fallback for a named blocker only.
- **Premium LOW**: fix it, or one line, `file:line`, fix.

Rank by premium × severity. Cosmetic items are deleted, not ranked.

**Name the class.** Group the findings by root cause. Two or more findings with one root are a class: a missing validation layer, a duplicated engine, a contract nobody wrote down. Instances get fixed in Phase 4. The top class is the Phase 5 target, because fixing its instances one by one guarantees the next session finds three more.

## Phase 4 — Act, record, lint

1. **Fix everything Rule 4 lets through, HIGH premium first.** `git branch --show-current` before the first commit; if the repo says work on main and you are not on it, stop and ask. Stage only the paths you fixed, never `git add -A`. Commits are separate from the task work and named `afterburn: <what>`. One commit per behavior-changing fix, so each one reverts alone; trivial fixes may share a commit. Never push. Run the project test command after the last commit. Run `revert-check` (new tests in `--keep`) for every fix that touched tested code.
2. **Write the record** to the destination the brief printed (a handoff file this session touched, else the one the repo `CLAUDE.md` names, else `AFTERBURN.md` at repo root). Append, never rewrite. The record is written and linted **before** the swing starts: the liquidation is the asset that cannot be lost, and a swing can eat the rest of the context window.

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

Use `- none` for an empty list. Quote the defendant's words in `"..."` or backticks; quoted text is exempt from the vocabulary checks. The linter reads the first token after **Fixed now:** as the commit sha, so the head sha goes first.

3. **Lint it, pre-swing:**
   ```bash
   python3 ~/agent-skills/afterburn/scripts/afterburn.py lint <record file> --pre-swing [--repo <root for file:line>]
   ```
   It fails on: a missing section; an empty Task or Searched; fewer than three interpretations, one without `— assumes`, or not exactly one `[BUILT]`; a `[GAP]` with no HIGH item saying "interpretation"; a verdict without parenthesised reason; a HELD without `counter-case:`; a HIGH item without all five fields; an open item without `file:line`; a cited path that does not exist or a line beyond EOF; a Fixed-now sha that is not a commit; banned vocabulary; an unquoted hedge outside an `UNVERIFIED` line. Fix the record until it passes. Do not edit the linter to pass.

   `--pre-swing` is the only thing that lets a record without a **Swing:** verdict through, and its scoreboard says `swing: PENDING — pre-swing lint, not a closing scoreboard`. That line never appears in your closing message.

   **Consistency check, which the linter cannot do for you.** The audit and the scoreboard are the conclusion; Phases 0a through 3 are committed claims. The report is inconsistent if a counter-case in 0c stands while its verdict still says HELD, if an interpretation in 0a exposes a gap that is not in the findings, if a HIGH item is neither fixed nor carries a reproduction and a named blocker, or if an open item's blocker is one you could have removed yourself. Fix the conclusion to match the evidence. Never edit the evidence to match the conclusion.

## Phase 5 — The swing

The sweep is defense: it finds instances. The swing is offense: one structural move that makes the top class of findings impossible to write again. Right now it costs a fraction of what it will cost cold, because you already hold the map. A "next most likely failure" you could have removed and predicted instead is a debt you chose to issue.

Skip only for `--no-swing`, or when the directory is not a git repository (no isolation, no swing). Either way the record still gets a `**Swing:** none` section saying so.

**5a. Target.** One target, the largest that is real:

- the top class from Phase 3;
- a `[GAP]` reading (build it);
- the next most likely failure (remove its trigger);
- the thing you kept working around.

Before touching anything, write three lines: what the best practitioner in this codebase would do here; the rawest material that move starts from (the brief, the failing inputs, the callers list, never your own summary); and what, other than your say-so, proves it right. That third line is **the number**: one measurement, one command, run on the base first. No number, no swing.

A manufactured swing is padding at subsystem scale. If no candidate survives, **Swing:** is `none` and names the candidate you rejected and why. "The move is large" is never the reason. Large is the point.

**5b. Isolate.** The swing happens in its own worktree on its own branch. The user's working tree is not touched again.

```bash
git worktree add -b afterburn/swing-<slug> ../<repo>-swing-<slug> HEAD
# only when task work is still uncommitted: carry the session's own paths across, never the brief's foreign dirty files
git diff --binary HEAD -- <session paths> | git -C ../<repo>-swing-<slug> apply --index
# copy the session's untracked files to the same relative paths, git add them, then:
git -C ../<repo>-swing-<slug> commit -m "swing: seed (task working tree)"
```

The seed commit (or the HEAD the branch started from, when there was nothing to seed) is the swing's base. A fresh worktree has no ignored directories: symlink in what the suite needs (`.venv`, `node_modules`) and pass the same names to `revert-check --link`.

**5c. Swing.** Inside that worktree there is no size limit and nothing to ask. Delete the module. Rewrite the parser. Replace the engine. Change the interface and every caller the brief lists. Break contracts on purpose: this is where interface changes, deletions and clinical-meaning changes live, because nothing here reaches the working branch until the user merges it. Never patch a function in a file that should not exist. Commit as you go, `swing: <what>`.

Rule 7 still holds in here. The branch is local. It is never pushed, never deployed, never pointed at live data.

**5d. Prove.** Bigger is not the point; proven is.

- The project suite, green, run in the swing worktree.
- `revert-check --repo ../<repo>-swing-<slug> --base <seed sha> --test "<cmd>" --keep <the tests the swing wrote>`.
- The number: the same command, same inputs, run on the swing. Base and swing side by side.
- One fresh-context reviewer. Give it only the swing diff (`git diff <seed sha>..HEAD`), the number, and one instruction: break it. No summary from you, no story. Verify each claim against source; fix what is real with a commit.

**5e. Verdict.**

- **LANDED** — the number moved, the suite is green, and the reviewer's strongest attack failed or was fixed.
- **DEAD** — the number will not move, or the suite cannot be made green without bending a test. Stop. Write the cause of death and what it rules out. A dead swing with a cause of death is a finding: no future session retries it. A swing never taken is a guess.
- **BLOCKED** — an absolute line stands between you and the proof, or the context window ran out. Name which. The branch carries the work; the record carries the exact next step.

Never merge the swing yourself, whatever the verdict: the isolation is what paid for the freedom. Commit everything, then `git worktree remove --force ../<repo>-swing-<slug>` (force only clears build debris; the branch keeps every commit).

**5f. Append to the same record entry, after Next most likely failure:**

```
**Swing:** LANDED | DEAD | BLOCKED | none — <the move, one sentence>
- class: <the finding class it removes> — <which items above belong to it>
- number: <what is measured>, `<command>` — base <n> → swing <n>
- branch: afterburn/swing-<slug> @ <tip sha> — <git diff --shortstat seed..HEAD> — suite <result>, revert-check <verdict>
- reviewer: <its strongest attack> — <why it failed | what it broke and the fix commit>
- merge: `git merge --no-ff afterburn/swing-<slug>`
```

The last bullet depends on the verdict: `merge:` for LANDED; `- cause of death: <why, and what it rules out>` for DEAD; `- blocked by: <the line or the missing thing> — next step: <exact>` for BLOCKED (class and blocked-by are required, the rest as far as the work got). For `none`: one bullet, `- rejected: <candidate> — <why it does not earn a branch>` or `- skipped: --no-swing`.

The linter checks this section against git, not against your word: the branch must exist, its tip must be the sha you wrote, the number needs its command in backticks and both arms, and a LANDED number whose arms are equal is rejected. Inside the Swing section name files **without** a line number: lines there refer to the swing branch, and the linter resolves every `path:line` against the working tree. Open items the swing resolves stay open and say "taken in the swing"; they close when the user merges.

## Close

```bash
python3 ~/agent-skills/afterburn/scripts/afterburn.py lint <record file> [--repo <root for file:line>]
```

No `--pre-swing` this time: a missing or PENDING swing fails. Close with the linter's scoreboard output, verbatim, and nothing after it. You never type the counts yourself, and the third line is the swing as git confirmed it. Directly above the scoreboard, one line: the merge command, the cause of death, or the blocker. If open-high is 0, the line above that points at the **Searched:** ledger. Silence is not a clean bill.

## Banned vocabulary

"Looks good", "should work", "minor", "nit", "consider", "might want to", "in the future we could", "probably fine", "seems to"; hedges "seems", "appears", "should", "likely", "probably" outside `UNVERIFIED` lines. Each is either a finding in disguise or filler. Convert it or delete it.

## Maintenance

`python3 -m unittest discover -s ~/agent-skills/afterburn/tests` — the transcript parser, two-armed revert check (including the stale-bytecode trap and `--keep`), and linter (including the swing verdict checked against git) all have regression tests. Transcript format is Claude Code's JSONL. If `brief` returns an empty docket on a session that clearly claimed done, the format moved: fix the parser, not the session.
