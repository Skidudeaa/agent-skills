---
name: adjudicate
description: Paid, asynchronous deep review via the `adjudicate` CLI (Claude Fable over the Anthropic Batch API, 50% cost, minutes to ~1h latency). Use when the user names adjudicate, asks for a deep/thorough/batch/Fable review of a diff, branch, commit range, PR, files, or a plan/spec, or asks it to draft an implementation plan. Do NOT use for an ordinary "review this" the user expects answered inline in this conversation — do that yourself, or offer adjudicate as an option.
---

# adjudicate — batch-backed review & plan adjudication

adjudicate reviews code changes, standing code, or plan documents with Claude Fable 5.1,
entirely through the Message Batches API (50% token cost). A run is fire-and-forget:
submit it, do other work, advance it later. It synthesizes findings, triages them
A (must fix) / B will-fix / B won't-fix / C (ask the operator), runs a skeptical
demotion pass, and emits `report.md` plus a `fix-brief.md` you can implement.

## Locating the CLI

Use `adjudicate` on PATH (installed at `~/.local/bin/adjudicate` on the Mac and `/root/.local/bin/adjudicate` on the droplet). If it is not on PATH, look for `<adjudicate-repo>/.venv/bin/adjudicate` where the `adjudicate` CLI repo is checked out (e.g. `~/jan25/fableBatch/.venv/bin/adjudicate` on the Mac).

Requires `ANTHROPIC_API_KEY` (or an `ant auth login` profile) in the environment.

## When to use / not use

USE for: substantive review of a diff, branch, commit range, or PR; bug hunts over
files/directories; reviewing a plan or spec document; drafting an implementation plan.
A run costs roughly $1–5 in API tokens and takes minutes to ~an hour (batch latency).
Submitting spends money: unless the operator explicitly asked for adjudicate, state the
expected cost/latency and get a yes BEFORE running `run`.

DO NOT use for: quick questions about code, single-file glances you can do yourself,
or anything the operator needs in the next sixty seconds (unless they accept `--now`,
which is synchronous at ~2x cost).

## The three recipes

```sh
# 1) Review changes in a git repo (merge-base diff + working tree + untracked)
adjudicate run -C <repo>                         # submit lanes wave, return immediately
adjudicate run -C <repo> --base REF --head REF   # any committed range (worktree ignored)

# 2) Pointed review — a question, a lane subset, a file region (cheapest: ~$1-2)
adjudicate run -C <dir> --paths src/ \
  --focus "the exact question or concern, phrased like you'd ask a colleague" \
  --lanes correctness                            # optional: single-lane cheap pass
adjudicate run -C <dir> --paths file.py:120-240   # line-range targeting; no git needed
cat blob.py | adjudicate run -C <dir> --stdin --name blob.py   # review a blob

# 3) Plan work (no git required; --paths adds code context)
adjudicate run -C <dir> --mode plan-review --plan plan.md --paths src/
adjudicate run -C <dir> --mode plan-help --focus "goal statement" --paths src/
```

Code-mode lanes (auto-selected from the diff, or via --lanes):
correctness, tests, security, concurrency, performance, compatibility.
plan-review lanes: feasibility, completeness, risk, sequencing, simplicity.
plan-help perspectives: mvp-first, robust-architecture, risk-and-testing.

## Advancing a run (the stage machine)

A run moves through three batch waves: reviewer lanes → synthesis → skeptical.
`step` idempotently advances whatever is pending. On a machine running the
`adjudicate sweep` cron (the DO droplet does, every 10 min) runs also advance on
their own — check `status` before stepping.

```sh
adjudicate status <run-id> -C <dir>          # stage, in-flight batch, cost so far
adjudicate step <run-id> -C <dir>            # advance once (collect ended wave, submit next)
adjudicate step <run-id> -C <dir> --wait     # poll every 30s until the report exists
adjudicate report <run-id> -C <dir>          # print report.md (or plan-draft.md)
```

ALWAYS pass `-C <dir>` pointing at the reviewed directory — runs resolve from the
target, not your cwd. ALWAYS pass the run id (printed as `Run <id>: ...` on submit):
without it these commands pick the newest submitted run, which may be a different
concurrent run.

After submitting, report the run id and batch id to the operator, then either run
`step <run-id> --wait` as a background command or check back later with `step`; do
not block on it silently. A batch can outlive a background-command timeout — if the
wait is killed, nothing is lost; just `step` again. A second stepper on the same
run (e.g. the cron sweep) is refused with "locked by another adjudicate process" —
that is not an error, the other process is advancing it.

Escape hatches when minutes matter (full price): `run --now` (whole pipeline sync),
`triage --now` (sync tail after batched lanes).

## Reading the results

Artifacts live in `<target>/.adjudicate/runs/<run-id>/`:

- `report.md` — lane table, summary, a `## Focus` section directly answering any
  `--focus` question, then findings grouped by disposition with evidence, repair
  requirement, and a regression test each, and the run's actual cost. Surface the
  Focus answer and the A findings to the operator first.
- `fix-brief.md` — exists only when there are will-fix findings. It is a contract
  for an implementing agent: implement ONLY the listed findings, add the specified
  regression tests, NEVER touch items under "Deliberately not fixing".
- `plan-draft.md` (plan-help mode) — the merged plan with key decisions and open
  questions.

## The closed loop

1. Submit the review; report cost/latency; advance with `step`.
2. Summarize the report for the operator: Focus answer, A findings, notable Bs,
   and any C questions (C items are decisions only the operator can make — relay
   them verbatim and wait).
3. Implement `fix-brief.md` ONLY after the operator approves. Honor its scope
   rules strictly; run the target repo's tests after.
4. Won't-fix decisions persist in `<target>/.adjudicate/ledger.json` and are fed
   back into future runs so they are not re-litigated. Do not edit the ledger by
   hand, and do not re-raise items it suppresses.

## Gotchas

- Add `.adjudicate/` to the target repo's `.gitignore` after the first run.
- A `ledger.json` inside a directory that has never been reviewed on this machine
  is ignored with a warning (it could pre-suppress findings about the target's own
  code); pass `--trust-ledger` only when the operator says the target is theirs.
- `--paths` never follows symlinks and refuses paths outside the target.
- Failed lanes are retried synchronously at full price automatically by `step`
  (and by `collect`); sync fallbacks are capped at 2 attempts per stage, and a
  `max_tokens` truncation is never retried. Either case marks the run `failed`
  (terminal — `status` shows the reason). Tell the operator; resubmitting with
  narrower `--paths`/`--lanes` is the remedy for truncation.
- On the droplet, Claude Code runs with `ANTHROPIC_API_KEY` stripped from its
  environment; the `adjudicate` on PATH there (`/root/.local/bin/adjudicate`) is a
  launcher that loads the key itself. Always call it by that name — the
  `.venv/bin/adjudicate` fallback path bypasses the launcher and fails preflight
  with "no valid Anthropic credentials".
- `adjudicate runs` lists every run on the machine with stage and cost;
  `adjudicate prune` (dry run unless `--yes`) removes never-submitted orphans.
- `Preflight request ... failed (400)` on an org with zero data retention: Fable
  requires 30-day retention; there is no flag to work around it.
- Packet budget is ~120k tokens; oversized inputs are trimmed loudly (the submit
  line prints the packet token estimate — sanity-check it before proceeding).
