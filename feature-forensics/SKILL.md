---
name: feature-forensics
description: Use when starting work that modifies, debugs, restores, extends, or reviews an existing feature, especially when its behavior, output, architecture, location, or intent may have drifted across commits, branches, merges, rewrites, or prior coding-agent sessions.
---

# Feature Forensics

## Purpose

Reconstruct an existing feature's lineage before changing it. Find where **intent** and **implementation** last agreed, identify the drift, and forward-port the smallest correct behavior into the current architecture.

This is recovery, not prevention. Do not add manifests, hooks, checkpoints, permanent documentation, or process scaffolding unless the user asks.

## Operating contract

- Existing feature: run the fast pass before editing. Greenfield feature: this skill does not apply.
- First pass is read-only. Do not checkout, reset, revert, cherry-pick, or edit until the dossier identifies a repair baseline.
- Search the repository's actual history and available session history. Do not ask the user to reconstruct history that the tools can recover.
- Do not stop at the current branch, current worktree, current path, current name, recent commits, or main-agent transcript.
- Separate fact from inference. Unknown rationale stays `UNKNOWN`.
- A commit message or agent claim is not proof that a state worked.
- Record author, committer, agent, model, tool version, and architecture only when explicit in evidence. Never infer a model from date or provider.
- Do not restore an old tree wholesale. Preserve unrelated current behavior and port only what the recovered contract requires.

## Core loop: Anchor → Pivots → Alignment → Drift → Repair

### 1. Anchor the feature

Trace the live entry point through callers, state/data flow, outputs, and tests. Build 3–8 high-signal anchors:

- exact symbols, routes, commands, schema fields, config keys, prompt/model IDs;
- stable user-visible strings, output fragments, snapshot names, fixture values;
- current paths plus aliases and prior names discovered during history search.

Prefer short greppable anchors over broad concepts. Every discovered rename or old identifier goes back into the anchor set.

### 2. Find pivotal states

Read existing project memory first: `JOURNAL.md`, instructions, specs, changelogs, issue/PR references, tests, fixtures, and snapshots. Then search Git across all available refs and search coding-agent sessions using the anchors.

Select only pivots that can change the diagnosis:

1. introduction or earliest recoverable form;
2. last state explicitly shown or reported to work;
3. moves, rewrites, architecture changes, model/prompt changes, and contract changes;
4. failed, reverted, abandoned, branch-only, stashed, or orphaned attempts;
5. first state where intent and implementation diverged;
6. current state.

Do not read history linearly. Search anchors, inspect the surrounding commits and session turns, add newly discovered aliases, and expand only around meaningful pivots.

### 3. Reconstruct two timelines

Keep these separate until the evidence joins them:

- **Intent lineage:** what the user requested, corrected, accepted, rejected, or changed; expected inputs/outputs and constraints.
- **Implementation lineage:** where the feature lived, architecture/data flow, dependencies, defaults, prompts/models, tests, branches, and commits.

Identify:

- **Latest intended contract:** newest explicit intent not later superseded.
- **Last verified working state:** newest implementation with credible working evidence.
- **Last alignment:** newest point where implementation satisfied the intent then in force.
- **Repair baseline:** the best-supported behavior to forward-port into today's architecture. This is not automatically the last working commit.

### 4. Isolate the drift

Compare the repair baseline with current behavior using targeted diffs, historical files, outputs, and executable predicates. Inspect high-frequency **co-change satellites** from feature-related commits—config, serializers, schemas, prompts, model selection, tests, migrations, caches, build files, and callers that may no longer look feature-related.

Classify the mechanism, not merely the changed line. Common mechanisms are listed in `references/evidence-playbook.md`.

### 5. Repair forward

Recover or create the smallest executable predicate for the intended behavior. Demonstrate the current failure, apply the narrowest forward-compatible change, and verify the repaired behavior plus relevant current behavior.

- Preserve unrelated changes.
- Port behavior, not obsolete architecture.
- Reuse a historical test/fixture only after confirming it still represents the latest intended contract.
- If two materially different contracts remain equally plausible after exhausting evidence, ask once. Otherwise use the best-supported contract and label the residual uncertainty.

## Fast pass vs. deep pass

The fast pass answers four questions: current surface, latest intent, last alignment, and unexplained delta. Stop there when evidence converges.

Escalate to the deep pass only when a material ambiguity remains: renamed/deleted code, multiple implementations, merge/rebase history, branch-only work, missing commits, changed tests, session disagreement, model/prompt/config drift, or a historical state that must be executed.

Read `references/evidence-playbook.md` for the command sequence and platform-specific session sources.

## Evidence labels

| Label | Meaning |
|---|---|
| `[executed]` | Reproduced now from a named commit/current tree with recorded command and result |
| `[observed]` | Directly visible in code, Git objects, diffs, metadata, tests, or artifacts |
| `[recorded]` | Explicitly stated in a user message, session, issue, PR, commit message, or historical test output |
| `[inferred]` | Best explanation joining evidence; state alternatives and confidence |
| `[missing]` | Expected source unavailable, expired, uncommitted, or not recoverable |

Call a state **verified working** only with `[executed]`, or strong contemporaneous `[recorded]` evidence such as explicit user acceptance plus passing output tied to that state. Otherwise call it **claimed working** or **candidate working**.

## Required output

Keep the result in the session unless the user asks to save it.

```text
FEATURE DOSSIER — <feature>
CURRENT SURFACE
- behavior/output:
- live entry points, callers, state/data flow:

LINEAGE — pivotal states only
- <date> <commit/ref/session> — intent; implementation/placement; outcome; author/agent/model if explicit; evidence

LATEST INTENDED CONTRACT
- inputs/outputs/invariants:
- superseded behavior:

LAST VERIFIED WORKING STATE
- commit/ref/session:
- architecture/placement:
- evidence and confidence:

LAST ALIGNMENT / REPAIR BASELINE
- state selected and why:

DRIFT
- exact delta:
- first suspect state:
- mechanism:
- co-change satellites:
- unrelated current behavior to preserve:

REPAIR
- smallest forward-compatible change:
- executable predicate and verification:

GAPS
- missing history, unknown rationale, or unresolved uncertainty:
```

After the dossier, continue with the requested feature work; do not turn the dossier into a separate ceremony.

## Stop rule

Stop digging when the latest intended contract, repair baseline, drift mechanism, and verification predicate are evidence-backed and additional older history would not change the repair. Exhaustiveness is not the goal; a defensible repair is.

## Rationalizations to reject

| Shortcut | Why it fails |
|---|---|
| “The current code is clear.” | Current code cannot show deleted behavior, superseded intent, branch-only fixes, or why a choice existed. |
| “Recent commits are enough.” | Long-lived features cross renames, rewrites, merges, and agent sessions. |
| “Blame found the author.” | Blame misses deleted/replaced lines and does not establish rationale or working behavior. |
| “Tests pass, so there is no regression.” | Tests, snapshots, defaults, or fixtures may have drifted with the implementation. |
| “The old version worked; restore it.” | Old behavior may be superseded and old architecture may be incompatible. |
