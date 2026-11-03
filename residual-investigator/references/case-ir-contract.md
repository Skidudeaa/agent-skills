# Casefile IR contract 1.0

Casefile is the canonical investigation state for Residual Investigator 1.1.

## Storage

```text
run/
├── case/
│   ├── manifest.json
│   ├── events.jsonl
│   ├── snapshot.json
│   ├── validation.json
│   └── context.json
├── evidence/sha256/<digest>
├── outputs/report.txt
└── scratch/
```

`events.jsonl` is append-only. Every event includes a strict sequence, previous-event hash, event hash, target SHA, actor/session/model/harness identity, typed payload, and immutable artifact refs. An exclusive `flock` covers ID allocation and append.

## Mutation

Agents invoke `casefile`; they never edit case state directly. Retractions append new events. Artifacts are content-addressed, copied into the evidence store, and digest-verified during validation.

Initialization requires a clean worktree at the exact checked-out `HEAD`. Historical targets must use a detached worktree, normally created by `residual-lab`. Source artifacts are read from the frozen Git object, not trusted from mutable worktree bytes, and are rechecked against `<target_sha>:<path>` during validation.

## Event vocabulary

```text
case_initialized
scope_declared
symptom_recorded
artifact_captured
expectation_asserted
expectation_checked
hypothesis_opened
probe_planned
probe_executed
observation_recorded
claim_supported
claim_falsified
exclusion_asserted
gap_opened
gap_closed
claim_retracted
finalization_requested
```

Graph relationships are compiler-derived from typed IDs and fields. Agents do not invent arbitrary edge labels.

## Object IDs

```text
SYM symptom
X   expectation
H   hypothesis
P   probe
O   observation
CL  supported claim
CF  falsification
EX  exclusion
G   gap
A-<sha256> artifact
EV-###### event
```

## Evidence rules

- Expectations require artifact evidence.
- Expectation checks require an existing expectation, `matched|mismatch|unproven`, and artifact evidence.
- `clear-bounded` checks require independent exact source, command-receipt, or runtime evidence; query prose alone is insufficient.
- Contradiction, reachability, and behavior observations require artifact evidence.
- Supported and falsified claims require artifact evidence.
- Exclusions require artifact evidence plus strength and caveats.
- Probe execution is created only by `run-probe` and points to a command receipt artifact.
- Gap closure requires artifact evidence.

## Probe planning

A probe records a question and predictions keyed by existing hypothesis IDs. One-hypothesis probes require `single_hypothesis_reason`.

Execution records:

```text
probe_id
hypothesis_id
phase
counterfactual_group when applicable
repetition_key
observed_state
oracle
execution_ok
command receipt artifact
```

## Derived warrant

```text
W1 contradiction
W2 contradiction + reachability
W3 at least two matching baseline/control failures under one repetition key
W4 complete baseline failure + intervention success + restoration failure
W5 externally authenticated independent replay; reserved and not emitted by Casefile 1.0
```

Agents cannot directly set warrant.

## Finalization gates

`confirmed` requires W4 for the named hypothesis in Casefile 1.0. W5 is reserved for a future harness that authenticates independent replay outside agent-supplied identity fields.

`abstained` requires a surviving hypothesis or open gap and is rejected when a W4 hypothesis already answers the case.

`clear-bounded` requires no active hypotheses, unresolved contradiction, or blocking gap. It also requires at least one active expectation and a latest `matched` expectation check for every active expectation. An empty initialized case cannot clear itself.

The active finalization must be the final active semantic event. Any later semantic mutation invalidates closure until the finalization is retracted and reissued.

## Projections

`materialize` deterministically writes snapshot, validation, context, and plain-text report. These are generated projections. The event log and immutable artifacts are authoritative.

Archify, if added later, consumes `snapshot.json` through a one-way adapter. Archify IR and rendered HTML never become canonical investigation state.
