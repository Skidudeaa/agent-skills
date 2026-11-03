# Residual Laboratory Program

Use this reference for the research and automation program, not routine bug hunts.

## Claims that must remain bounded

Do not publish or encode these claims as facts without direct evidence:

- “first corpus in existence” — **UNVERIFIED novelty claim**;
- “survival-defined benchmarks cannot be contaminated” — false as an absolute;
- “a generated mutant that survives the harness is representative of natural residual defects” — not established;
- “self-play on bug hiding versus finding has never been attempted” — **UNVERIFIED novelty claim**.

The stronger defensible formulations are below.

## Operational definition

A residual is not an intrinsic property of a bug. It is relative to a frozen evaluation harness:

```text
H = model + model version + prompt/skill + tools + repository state + symptom packet
    + budget + attempt count + randomness policy + environment + success oracle
```

An item is `residual(H, t)` only when it survives the declared localization or repair criterion at evaluation time `t` across the required independent attempts. Every result must preserve `H` and raw transcripts.

One failed attempt is noise, not membership. Record survival rate and uncertainty across multiple attempts and seeds.

## Gauntlet

Input: real post-release fixes with a reconstructable pre-fix tree, issue/symptom packet, patch, tests, and license-compatible provenance.

For each item:

1. reconstruct and verify the pre-fix failure;
2. seal the patch and post-fix implementation from the investigator;
3. run each harness under a fixed token/time/tool budget;
4. score localization, causal explanation, reproduction, and repair separately;
5. repeat attempts with independent sessions;
6. retain raw commands, transcripts, diffs, costs, and oracles;
7. classify survivor status per harness, not globally.

A model that memorized the patch can solve an item. Periodic survival re-testing removes solved items, but this is adaptive maintenance, not contamination immunity. Keep sealed private holdouts and newly mined items to measure generalization.

## Survival-selected benchmark

The benchmark is a versioned view, not one immortal set:

```text
benchmark_version
harness_version
item_version
eligibility_proof
survival_attempts
success_attempts
survival_rate
oracle_version
last_verified_at
retirement_reason
```

Separate public development items from sealed evaluation items. Re-evaluate after model, tool, prompt, or budget changes. Retired items remain in history for capability curves.

## Seeder

Generate omission-shaped candidates only in disposable worktrees:

- delete a validation, rollback, cleanup, timeout, cancellation, idempotency, or invalidation action;
- weaken a condition or exception boundary;
- reorder a lifecycle transition;
- remove a retry terminal condition;
- corrupt a producer-consumer assumption.

Every mutant must first pass a validity gate:

1. source parses/builds;
2. baseline tests do not trivially identify the mutation unless that is the target regime;
3. a hidden oracle demonstrates real behavioral divergence;
4. the change is localized and reversible;
5. the mutant is not equivalent to baseline.

Then run the Gauntlet. Survivors are **harness-hard mutants**. That does not establish representativeness. Test representativeness through transfer:

- does training on survivors improve performance on held-out natural residuals?
- do trigger, omission, lifecycle, subsystem, and impact distributions resemble natural residuals?
- do investigators learn harness artifacts rather than general mechanisms?

## Predator-prey loop

The Seeder maximizes validated survival; the Investigator maximizes validated kills. Prevent collapse and Goodharting:

- immutable natural-residual holdout;
- rotating hidden oracles;
- multiple investigator harnesses;
- mutation diversity constraints based on mechanism, not syntax;
- cost-normalized rewards;
- duplicate and equivalent-mutant detection;
- promotion only when gains transfer to holdouts;
- periodic reset against fresh real fixes.

Never let the Seeder inspect investigator transcripts or hidden oracle implementation. Never let the Investigator inspect post-fix patches.

## Surveillance daemon

Start as read-only surveillance, not an autonomous patcher:

1. freeze each committed target;
2. ingest existing branch coverage and test metadata;
3. run Bullseye and expectation diffing;
4. queue bounded static investigations;
5. run dynamic provocations only in a hermetic worktree/container with explicit safe commands;
6. persist hypotheses, probes, exclusions, and warrant;
7. open an owner-gated finding only at W3+;
8. propose or implement patches only after W4 and explicit authorization;
9. send final changes through Fracture Review.

The daemon’s first success metric is not “bugs found.” Track confirmed findings per compute-dollar, false-positive adjudication cost, time-to-W4, escaped-defect recall on known holdouts, and production incidents avoided.

## Minimal artifact schema

```json
{
  "item_id": "uuid",
  "source": {"repo": "...", "pre_fix_sha": "...", "post_fix_sha": "sealed"},
  "symptom_packet": {"text": "...", "visible_tests": []},
  "oracle": {"type": "hidden_test", "version": "..."},
  "mechanism": {"class": "omission", "subclass": "missing_rollback"},
  "harness": {"id": "...", "model": "...", "budget": {}},
  "attempts": [],
  "survival": {"criterion": "...", "rate": 0.8, "n": 10},
  "provenance": {"license": "...", "fix_reference": "sealed"}
}
```

## Build order

1. Stabilize Casefile, evidence admission, and fresh-session replay.
2. Calibrate on at least three known pre-fix cases with different defect shapes.
3. Run a small natural-fix Gauntlet pilot and repair evaluator failures.
4. Calibrate Bullseye and other proposers against the pilot corpus.
5. Create a versioned survival-selected benchmark with sealed holdouts.
6. Add the Seeder with equivalent-mutant rejection and natural-residual transfer tests.
7. Run predator-prey only after the evaluator resists reward hacking.
8. Deploy read-only surveillance only after false-positive adjudication cost is known.

Archify remains an optional one-way projection after Casefile proves the ontology. Each stage must remain useful if the next stage never ships.
