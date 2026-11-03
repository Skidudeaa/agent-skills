# Fracture Review ledger contract 1.2

The CLI owns the ledger. Do not hand-edit it.

## Target identity

`init` freezes repository root, `HEAD`, base/merge-base, committed/staged/unstaged diff hashes, untracked manifest hash, changed paths, and one combined fingerprint. Every mutation rechecks it.

## Transaction model

Every mutation holds an exclusive sidecar `flock`, reloads current state, allocates IDs, writes a `0600` temporary file, fsyncs, and atomically replaces the ledger. This prevents lost updates between parallel evidence producers. It does not make simultaneous source-worktree writers safe.

## Evidence classes

```text
S-### source span and immutable source artifact
C-### command receipt and optional private output artifact
Q-### semantic/search query tied to existing evidence
E-### producer-consumer contract edge tied to existing evidence
```

Source capture is byte evidence only. It cannot independently clear a path.

For command output:

```text
capture    raw private log + hashes
hash-only  hashes and byte counts only
```

## Changed-path states

Capture state:

```text
full | partial | not-supplied | excluded
```

Semantic review state:

```text
unexamined | verified | finding | gap | excluded
```

`CLEAR` requires semantic state `verified` or `excluded` for every changed path.

## Verification admission

`mark-verified` requires:

```text
command method  S + matched E + C
static method   S + matched E
contract method S + matched E
```

A structural rename with no content delta may use matched edge/query evidence without a new source span when the validator identifies it as structural-only.

## Finding admission

A finding requires:

```text
affected_paths
source coverage for every affected path
producer-consumer contract edge
proof-specific evidence
concrete impact and condition
attribution
survived evidence-backed falsification
minimal correction
disposition
stable root-cause key
```

Proof requirements:

```text
contract        S + E
reproduction    C
mutant          C
differential    C
metamorphic     C
lifecycle       C
measurement     C
counterfactual  distinct baseline C group + intervention C group
```

Proof and falsification references must be included in the finding’s top-level evidence set.

## Gaps and exclusions

A gap names one or more frozen changed paths, the unresolved surface, consequence, and exact next check. It forces `UNPROVEN` unless a validated finding already forces `FIX`.

Binary/generated/vendor/sensitive exclusions require a reason. Sensitive exclusions require matched consumer or generator evidence so downstream behavior is not silently ignored.

## Retractions

`retract` appends `R-###` and never deletes the target object or sidecar evidence. Retracted objects are ignored by active verdict derivation. Referenced objects must be retracted from the leaves inward.

## Verdict derivation

```text
active finding                     -> FIX
no finding + active gap/open path -> UNPROVEN
all paths verified/excluded       -> CLEAR
```

The renderer is the only final human output.
