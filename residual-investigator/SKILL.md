---
name: residual-investigator
description: "Manual investigation doctrine and evidence compiler for omission, lifecycle, conditional-trigger, and error-path defects that survive ordinary debugging. Uses a frozen target, typed append-only Casefile events, immutable artifacts, competing predictions, and compiler-derived warrant."
argument-hint: "[incident|audit|nightly] [scope] [symptom]"
disable-model-invocation: true
compatibility: "Claude Code and Codex CLI with Git and Python 3.10 or newer. Prefer Serena for semantic navigation. Bullseye and Residual Lab are bundled. Never use ChunkHound. Dynamic probes require an explicit hermetic test boundary."
metadata:
  author: "Amo"
  version: "1.1.1"
---

# Residual Investigator

Use only when explicitly invoked. This is for defects ordinary reading, grep, tests, or prior debugging failed to resolve, and for bounded error-path audits where omissions matter more than suspicious-looking code.

Read [references/case-ir-contract.md](references/case-ir-contract.md). Read [references/program-doctrine.md](references/program-doctrine.md) only when building the Gauntlet, benchmark, Seeder, predator-prey loop, or surveillance daemon.

## Laws

1. The surviving defect usually looks normal. Search obligations and missing transitions, not visual weirdness.
2. Absence needs an expectation source: contract, sibling invariant, paired operation, state machine, or checkable prose.
3. Separate the complex trigger from the local defect.
4. History prioritizes targets; it does not prove causation.
5. Prefer probes that produce different predictions for credible alternatives.
6. Preserve a competing explanation until evidence eliminates it. Do not invent ceremonial alternatives.
7. Root cause is compiler-admissible only at W4. W5 is reserved for externally authenticated replay.
8. Bounded abstention is success. Unsupported closure is failure.
9. Canonical state lives in Casefile, never in transcript memory or hand-edited JSON.

## Modes

- `incident`: known symptom or failure.
- `audit`: bounded subsystem or error-path family without a known symptom.
- `nightly`: committed-HEAD read-only surveillance through `residual-lab`.

Record the exact target, scope, data classification, symptom, known safe command boundary, and prior probes before investigation.

## Casefile is canonical

Resolve the installed CLI:

```bash
casefile --version
```

Initialize outside the repository from a clean worktree at committed `HEAD`:

```bash
casefile init $CASE_DIR/case \
  --repo . \
  --mode incident \
  --scope "ClinicalPipeline.process first-day state" \
  --data-classification PRIVATE_CODE_NO_PHI
```

Casefile refuses a dirty worktree or a target SHA different from the checked-out `HEAD`. Use `residual-lab prepare --ref <sha>` for historical targets; it creates the required clean detached worktree.

Permitted classifications:

```text
PUBLIC_CODE
PRIVATE_CODE_NO_PHI
PHI_ADJACENT_NO_PATIENT_DATA
PHI_PRESENT_PROHIBITED
```

The last classification is refused. Operator declaration is required; regex inspection is not a PHI guarantee.

Never edit these directly:

```text
case/events.jsonl
case/snapshot.json
case/validation.json
case/context.json
evidence/sha256/*
outputs/report.txt
```

Use Casefile commands. The event log is append-only, locked, hash-chained, target-bound, and materialized deterministically.

## 1. Bounded presence sweep

Start with the cheapest direct route:

- exact failing test or symptom when a safe reproduction already exists;
- stack trace to the nearest state owner;
- Serena definitions, references, callers, and sibling implementations;
- exact prior probes and their strength.

Timebox it. When the next action becomes generic breadth, switch to expectation diffing.

Capture important source evidence directly from the frozen repository:

```bash
casefile capture-artifact <case-dir> \
  --kind source \
  --from "$(git rev-parse --show-toplevel)/services/clinical_pipeline.py"
```

Casefile stores the exact Git blob at the target SHA and re-verifies it during validation. A source artifact cannot be authored inline or captured from scratch.

For tool output already written to scratch:

```bash
casefile capture-artifact <case-dir> \
  --kind query \
  --from $SCRATCH/references.txt \
  --source "serena.find_referencing_symbols"
```

Casefile copies content into the immutable content-addressed evidence store.

## 2. Rank attention, not truth

Use Bullseye only to order inspection:

```bash
bullseye --repo . --coverage coverage.json
bullseye --repo . --allow-missing-coverage
```

Bullseye combines Git history, coverage gaps, and AST boundary hints. Its score is an attention heuristic, not defect probability, causation, or corpus membership. Confirm a real expectation and reachable path before promoting a target.

## 3. D1: expectation diff

D1 produces expectations and contradictions, not an essay.

Search:

- fallible boundaries and caller-visible outcomes;
- acquire/release, begin/commit-or-rollback, start/stop, register/unregister, create/cleanup;
- first-use, empty, stale, duplicate, replay, partial-success, cancellation, timeout, restart;
- structurally parallel siblings sharing the same invariant;
- comments, schemas, route names, and docs as testable claims.

Record an expectation payload in scratch:

```json
{
  "source_kind": "paired-op",
  "text": "A transaction begun by process() commits or rolls back before return",
  "target": "services/pipeline.py:ClinicalPipeline.process"
}
```

Then:

```bash
casefile record <case-dir> \
  --type expectation_asserted \
  --payload $SCRATCH/expectation.json \
  --artifact-ref A-<sha256>
```

Open a hypothesis:

```json
{
  "text": "Commit failure escapes without rollback",
  "mechanism": "the exception path returns before transaction cleanup"
}
```

```bash
casefile record <case-dir> --type hypothesis_opened \
  --payload $SCRATCH/hypothesis.json
```

Record static contradiction or reachability observations only with artifact evidence:

```json
{
  "kind": "contradiction",
  "text": "The commit exception path has no rollback transition",
  "hypothesis_ids": ["H-001"],
  "expectation_id": "X-001"
}
```

For a bounded expectation that is cleared, record the check explicitly:

```json
{
  "expectation_id": "X-001",
  "result": "matched",
  "text": "source, consumer, and available oracle preserve the contract"
}
```

```bash
casefile record <case-dir> --type expectation_checked \
  --payload $SCRATCH/check.json \
  --artifact-ref A-<sha256>
```

`clear-bounded` requires at least one evidence-backed expectation and a latest `matched` check for every active expectation. The check needs independent mechanical evidence: another exact source artifact, a command receipt, or runtime evidence. Agent-authored query prose alone cannot clear a scope. Initialization alone can never clear a scope.

## 4. D3: archaeology

D3 contributes bounded historical evidence:

```text
originating commit
activated assumption
historical sibling
prior repair pattern
ownership/churn evidence
```

Capture the exact Git output as artifacts. History may prioritize or falsify a hypothesis. It cannot independently raise warrant.

## 5. D2: discriminating provocation

Plan the probe before running it:

```json
{
  "question": "Does forced commit failure leave the session active?",
  "predictions": {
    "H-001": "request returns before rollback and session remains active",
    "H-002": "exception propagates after rollback"
  }
}
```

```bash
casefile record <case-dir> --type probe_planned \
  --payload $SCRATCH/probe.json
```

A single-hypothesis probe is permitted only with `single_hypothesis_reason` explaining why an additional alternative would be artificial.

Run only inside a known hermetic boundary:

```bash
casefile run-probe <case-dir> \
  --probe-id P-001 \
  --hypothesis-id H-001 \
  --phase baseline \
  --repetition-key commit-failure \
  --observed-state failure \
  --oracle "exact regression test fails at rollback assertion" \
  --expect-exit 1 -- \
  pytest -q tests/probes/test_commit_failure.py
```

Counterfactual sequence:

```text
baseline     cause present, failure
intervention cause removed/corrected, success
restoration  cause restored/equivalent mutant, failure
```

Use one `--counterfactual-group` for the three phases. W3 requires repeated matching baseline/control failure. W4 requires a complete counterfactual group. W5 is reserved for an externally authenticated independent replay. Casefile 1.0 deliberately caps self-declared local identities at W4.

Use `--output-policy hash-only` when command output could contain secrets, internal payloads, or patient-derived content.

If no safe command, fixture, oracle, or isolation guarantee is known, do not improvise. Open a blocking gap naming the exact missing boundary.

## 6. Producer contracts

### D1 expectation agent

Must append:

```text
expectation_asserted
expectation_checked
hypothesis_opened
observation_recorded(kind=contradiction|reachability)
```

Every expectation and observation carries artifact refs.

### D2 provocation agent

Must append:

```text
probe_planned
probe_executed via run-probe
claim_supported or claim_falsified
```

It cannot declare warrant. The compiler derives warrant.

### D3 archaeology agent

Must append captured Git artifacts and bounded observations/claims. It cannot promote root cause from history.

### Lead investigator

Queries current Casefile state and selects the smallest probe that closes the highest-value unresolved edge. It may retract or falsify claims, never erase them.

## 7. Warrant

Compiler-derived levels:

```text
W0 plausible hypothesis
W1 expectation contradiction
W2 contradiction + mechanically established reachability
W3 repeated controlled reproduction
W4 complete baseline/intervention/restoration counterfactual
W5 externally authenticated independent replay (reserved; not emitted by Casefile 1.0)
```

Do not write warrant into payloads. Do not call anything root cause below W4.

## 8. Exclusions, gaps, and retractions

Exclusion payload:

```json
{
  "region": "payments/client.py timeout handling",
  "strength": "static",
  "probes": ["AST boundary walk", "caller search"],
  "caveats": ["no dynamic timeout injection available"]
}
```

Gap payload:

```json
{
  "surface": "commit-failure rollback",
  "reason": "no isolated database fixture exists",
  "consequence": "dynamic behavior cannot be confirmed",
  "next_probe": "run the named test against a disposable database",
  "blocking": true
}
```

Close a resolved gap with evidence:

```bash
casefile close-gap <case-dir> G-001 \
  --reason "Hermetic fixture and oracle now executed" \
  --artifact-ref A-<sha256>
```

Retract without deletion:

```bash
casefile retract <case-dir> H-001 \
  --reason "Counterexample artifact falsified the mechanism"
```

## 9. Finalize

Inspect current state:

```bash
casefile status <case-dir>
casefile validate <case-dir>
```

Final verdicts:

```bash
casefile finalize <case-dir> --verdict confirmed \
  --hypothesis-id H-001 \
  --summary "forced commit failure bypasses rollback before response"

casefile finalize <case-dir> --verdict abstained \
  --summary "dynamic discriminator requires an unavailable hermetic database fixture"

casefile finalize <case-dir> --verdict clear-bounded \
  --summary "bounded static and dynamic obligations were cleared"
```

Admission:

- `confirmed` requires compiler-derived W4 in Casefile 1.0.
- `abstained` requires a surviving hypothesis or open gap and cannot ignore W4 proof.
- `clear-bounded` rejects active hypotheses, unresolved contradictions, and blocking gaps.

Casefile compiles:

```text
case/snapshot.json
case/validation.json
case/context.json
outputs/report.txt
```

Return the compiled report, not a parallel narrative.

## Nightly read-only laboratory

```bash
residual-lab prepare \
  --repo . \
  --scope "named subsystem or boundary" \
  --data-classification PRIVATE_CODE_NO_PHI
```

Run the printed launcher in tmux. The lab audits committed `HEAD` in a detached worktree, gives the model only a fixed Casefile wrapper for canonical writes, and intentionally withholds dynamic `run-probe`. A Claude process exit of zero is not success: the launcher validates Casefile and marks the run `completed`, `incomplete`, `invalid`, or `failed`.

Inspect and close:

```bash
residual-lab status <RUN_DIR>
residual-lab close <RUN_DIR>
```

## Handoff

After W4 confirmation and authorized implementation:

```text
Residual Investigator confirmed mechanism
→ implementation
→ Code Soak in the same warm session
→ Fracture Review in a fresh session
```

Fracture Review receives the frozen target and raw evidence, not the investigator’s persuasive narrative.
