---
name: code-soak
description: "Manual warm-context harvest after a coding task is already stable. In the same session, convert newly learned causal knowledge into one or more tightly bounded, proven adjacent fixes or regression guards. Not for cold review, broad cleanup, planning, commits, documentation, audits, or unrelated work."
argument-hint: "[quick|performance|<narrow-focus>]"
disable-model-invocation: true
compatibility: "Claude Code and Codex CLI in a Git repository. Prefer Serena for semantic navigation when available; otherwise use exact Git and language-native search. Never use ChunkHound."
metadata:
  author: "Amo"
  version: "2.1.0"
---

# Code Soak

Spend the context, not the codebase.

## Contract

Run only in the same session that just implemented, debugged, or deeply investigated the relevant code, and only after the primary task is demonstrably stable. The current agent owns the soak because its temporary causal knowledge is the asset. Do not hand discovery to a cold agent.

Code Soak may edit qualifying production code and tests. It is not a review report, cleanup pass, handoff, memory artifact, backlog, or recommendation generator.

Invocation text changes admission, not scope:

- `quick`: take the strongest fully admitted candidate only, then stop;
- `performance`: admit only measured cost defects after correctness is stable;
- any other text: narrow the warm cone to that focus;
- no argument: continue until the next candidate costs more cold discovery than the warm context saves.

## Hard invariants

- No fixed finding, patch, test, lane, or pass quota. Zero kept changes is valid.
- Preserve unrelated working-tree changes. Inspect Git state; do not manage history, stage, commit, reset, clean, checkout, or restore other work.
- Do not run while another agent or process is editing the same worktree. A concurrent-writer signal ends the soak.
- Search only through a continuous evidence chain rooted in session-acquired knowledge. Never imply repository-wide coverage.
- Implement a qualifying correction instead of returning a catalog.
- Do not add style cleanup, generic hardening, logging, documentation, comments, abstractions, configuration, compatibility layers, or future-proofing unless it is the smallest correction for a demonstrated defect.
- Ask once before a breaking public interface, architectural pivot, migration, deletion of behavior, irreversible action, clinical-meaning change, or materially different product behavior. Do not accumulate an approval queue.
- Never persist the warm capsule as memory, a handoff, backlog, `SOAK.md`, `CLAUDE.md`, or `AGENTS.md`.

## 1. Stabilize the primary task

Recover the original user-visible intent and the smallest decisive acceptance check from the current session. Run that check when stability was only asserted, inferred, or described as likely.

Stop with `UNSTABLE` when any of these is true:

- the primary behavior still fails;
- the mechanism remains materially unknown;
- no independent oracle can distinguish correct from broken behavior;
- the worktree is changing outside this agent's allowed paths;
- preserving the primary fix would require an owner decision not yet made.

Do not bury unfinished primary work under adjacent edits.

## 2. Produce a private warmth receipt

Before any new repository search, the current session must already supply all three:

1. **Concrete locations:** exact symbols, routes, schemas, tests, runtime paths, or state owners recently changed or deeply inspected.
2. **Non-obvious mechanism:** at least one corrected premise, failure mechanism, lifecycle rule, producer-consumer relationship, or governing invariant learned during the task.
3. **Decisive state:** a known passing baseline, reproducible failure, or exact unresolved uncertainty with an available discriminator.

Write the receipt privately as:

```text
LOCATIONS: <exact warmed nodes>
MECHANISM: <trigger -> transition -> invariant -> required behavior>
ORACLE: <independent discriminator and current result>
```

If any field would require broad rediscovery, output `COLD` and stop. A long transcript is not warmth. Familiar filenames without causal knowledge are not warmth.

## 3. Fence the transaction

Before candidate discovery:

1. Record `git status --short` and the relevant diff.
2. Separate current-task edits from unrelated pre-existing edits using the conversation and tool history.
3. Record hashes or exact pre-candidate diffs for every path the candidate may touch.
4. Record the primary acceptance command and result.

Before and after each patch, recheck Git state. If an unrelated path changes unexpectedly, or an allowed path changes outside this agent's patch, stop with `UNSTABLE`. Never paper over concurrent edits.

## 4. Build the warm causal cone

Expand from warmed nodes only when every hop is justified by a concrete relationship such as:

- caller, callee, interface implementation, serializer, parser, schema, route, state owner, cache invalidator, persistence boundary, async lifecycle, platform adapter, deployment consumer, or existing targeted test;
- producer-to-consumer contract traversed during the primary task;
- duplicated mechanism that shares the exact invariant or fault line;
- runtime branch exposed by the same trigger or transition.

A hop is admissible only when it reuses a non-obvious fact in the warmth receipt. Stop when the next hop is merely “nearby,” aesthetically similar, or would require cold architectural discovery.

Do not use Git archaeology, broad TODO/dead-code searches, dependency sweeps, generic security scans, or repository-wide fan-out to manufacture candidates.

## 5. Admit candidates through all gates

A candidate survives only when every gate is satisfied:

1. **Why now:** the session's warm mechanism materially reduces discovery cost.
2. **Contract:** a real requirement, invariant, schema, public behavior, or measured resource bound says what must happen.
3. **Reachability:** an actual input, state, lifecycle, or call path reaches the behavior.
4. **Materiality:** the consequence affects correctness, reliability, data integrity, security, clinical meaning, user-visible behavior, or measured cost.
5. **Locality:** the smallest correction remains inside the warm cone.
6. **Proof:** a decisive before/after oracle exists.
7. **Authorization:** the patch does not require an unapproved owner decision.

Resolve one uncertain gate with one bounded probe when that probe is cheaper than killing the candidate. Otherwise kill it silently. Do not downgrade rejected candidates into warnings or suggestions.

Prioritize material impact, evidence strength, context dividend, verification quality, then patch size. Correctness and reliability outrank performance. Measured performance outranks aesthetic refactoring.

## 6. Classify the candidate correctly

Use only these kept classes:

### CATCH

A live defect exists after the primary task. Before editing production code, reproduce the wrong behavior through the nearest real entry point or establish an exact static contract contradiction when execution is unavailable or unsafe.

Do not call the resolved primary defect a `CATCH`. Do not phrase historical failure as current.

### HARDEN

The current behavior is correct, but the exact demonstrated fault line lacks a discriminating regression guard. A test-only hardening change qualifies only when:

1. an issue-specific mutant or equivalent controlled regression survives the existing affected tests;
2. the new guard fails against that mutant;
3. the guard passes against the real implementation;
4. the guard asserts behavior, not implementation trivia.

A missing test by itself is not a candidate. Coverage percentage, snapshots, call counts, and mocks are not enough.

### PERFORMANCE

Admit only after correctness is stable and a repeatable measurement shows material waste. Compare the same workload and environment before and after, use enough repetition to separate the effect from noise, and retain a correctness holdout. No benchmark, no performance patch.

## 7. Prove before editing

Choose the cheapest decisive oracle:

1. an existing precise reproduction or real-boundary contract check;
2. an issue-specific mutant derived from the demonstrated mechanism;
3. a contract-grounded metamorphic or differential relation;
4. a controlled lifecycle or fault perturbation;
5. a before/after structural or scale measurement.

Reach the mechanism through the nearest public or real boundary when practical. The expected result must not come from the same implementation under judgment. A mock, snapshot, call count, duplicated agent-authored algorithm, or broad coverage percentage cannot be the sole oracle.

Read [references/probe-catalog.md](references/probe-catalog.md) only when a live candidate needs a non-obvious mutant, metamorphic relation, fault perturbation, holdout, or performance probe. Do not load it preemptively.

If the proof cannot discriminate, kill the candidate before touching production code.

## 8. Run one patch transaction at a time

For each admitted candidate:

1. Freeze the exact allowed paths and their pre-candidate state.
2. Run and record the decisive proof against the current implementation.
3. Change one root mechanism with the smallest defensible patch.
4. Run the same decisive proof again.
5. Run affected checks selected from direct symbol, caller, consumer, boundary, state, and test relationships.
6. Rerun the primary task's decisive acceptance check.
7. When cheap and material, run an orthogonal holdout not used to shape the patch.
8. Recheck Git state and inspect the resulting diff for accidental edits, behavior expansion, and damage to unrelated dirty work.

If the primary acceptance check regresses, remove only this candidate's exact edits, preserve all other work, and stop unless the cause is immediately established inside the same mechanism. Never rerun commands blindly until green.

A fresh subagent may falsify a high-impact ambiguous candidate only from a sealed packet containing the claim, governing contract, exact source, raw evidence, proposed patch, and verifier. It may challenge the candidate; it may not rediscover the repository or broaden scope.

## 9. Stop at marginal-yield inversion

Stop when any of these occurs:

- no remaining delta-linked candidate clears every gate;
- the next hop requires more cold context acquisition than the current session saves;
- the evidence chain breaks;
- only generic hygiene, taste, or speculative resilience remains;
- validation cannot discriminate;
- an owner decision is required;
- repeated probes or patches indicate a bad premise;
- concurrent edits make the transaction unsafe;
- retained causal context is no longer reliable.

Unused context is cheaper than an unjustified patch.

## Relationship to Fracture Review and Afterburn

Code Soak and Fracture Review are independent stages:

- Code Soak runs in the warm implementation/debugging session and makes tight, bounded, non-committing fixes inside the warm causal cone (use `afterburn` instead when you want a full hostile transcript/git prosecution, revert-check, and isolated structural swing branch).
- Fracture Review runs afterward in a fresh session against the exact resulting repository state.
- Never run both concurrently against the same worktree.
- Never pass the private warmth receipt, rejected candidates, or implementation narrative into Fracture Review.
- Any kept Code Soak edit invalidates an earlier Fracture Review target.
- Fracture Review findings do not authorize Code Soak to escape its warmth gate or causal cone.

## Hard exclusions

Do not perform ordinary code review, plan review, broad cleanup, handoff, memory capture, commit work, Git-history archaeology, documentation sweep, secret scan, dependency/license audit, generic security/compliance audit, formatting, dead-code/TODO/naming sweep, speculative backlog generation, architecture rewrite, dependency upgrade, or single-use abstraction/configuration work.

A concrete security, dependency, or clinical-semantic defect directly exposed inside the warm cone may qualify under the normal gates. Do not turn it into an audit.

## Final response

Be terse and coverage-honest. Omit empty sections. Never print rejected candidates merely to look thorough.

- `PRIMARY TASK` reports the current acceptance state. `CHANGED` may mean only that a discriminating regression guard was added.
- Label a resolved mechanism `PRE-FIX CAUSE`. Use `CURRENT DEFECT` only for a live `CATCH` demonstrated before the soak patch.
- `BOUNDARY` is neutral scope. Do not rename unexplored code as risk, debt, concern, or issue.
- `OWNER BLOCKED` appears only when a fully admitted candidate requires one exact owner decision.

```text
CODE SOAK: CHANGED | NO CHANGE | COLD | UNSTABLE | OWNER BLOCKED
PRIMARY TASK: VERIFIED | UNSTABLE — <decisive current-state check>
SOAKED: <exact symbols> | <PRE-FIX CAUSE | CURRENT DEFECT | CONTRACT>: <session-acquired mechanism>
KEPT:
- CATCH | HARDEN | PERFORMANCE: <demonstrated mechanism> -> <paths changed> | PROOF: <decisive before/after, mutant, or measurement result>
VERIFIED: <additional affected checks only>
OWNER BLOCKED: <single exact decision required>
BOUNDARY: <neutral material scope not explored>
STOP: <specific marginal-yield, evidence, coldness, concurrency, or authorization reason>
FRACTURE REVIEW: REQUIRED FRESH if changed; otherwise NOT INVALIDATED
```

No praise, diff recap, generic advice, rejected-candidate dump, or `NEXT` section.
