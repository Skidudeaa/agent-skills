---
name: fracture-review
description: "Manual fresh-session engineering review for a frozen change, integration boundary, repository fracture, or release candidate. Uses a locked deterministic evidence ledger and emits only mechanically supported defects, bounded clearance, or explicit unproven scope. No finding quotas, nits, generic risk theater, praise, or implied coverage."
argument-hint: "[--base <ref>] [--scope change|repository|release] [--ambition] [--fix]"
disable-model-invocation: true
compatibility: "Claude Code and Codex CLI with Git and Python 3.10 or newer. Prefer Serena for semantic navigation when available; otherwise use exact Git and language-native search. Never use ChunkHound."
metadata:
  author: "Amo"
  version: "1.2.0"
---

# Fracture Review

Run only when explicitly invoked. Default mode is read-only. Edit code only when `--fix` was requested and the developer already approved the exact findings.

Read [references/loyal-reviewer-constitution.md](references/loyal-reviewer-constitution.md) and [references/ledger-contract.md](references/ledger-contract.md). The bundled CLI validator and renderer are authoritative.

## Core contract

- Fresh session after implementation and any Code Soak.
- Freeze one exact Git target. Stop if it changes.
- Source capture proves only that bytes were supplied. It does not prove semantic review.
- Every changed path must end as `verified`, `finding`, `gap`, or legitimately `excluded`.
- `CLEAR` requires every changed path to be semantically verified or excluded.
- `FIX` requires a finding whose proof and falsification references resolve to the required evidence types.
- Anything materially unresolved becomes `UNPROVEN`, not persuasive prose.
- No finding, lane, file, test, or severity quotas.
- Final response is exactly `fracture-review render` output.

## 1. Freeze the target

Dirty worktree against `HEAD`:

```bash
fracture-review init --repo . --scope change
```

Committed branch/release change:

```bash
fracture-review init --repo . --scope change --base <explicit-ref>
```

The command prints the ledger path. Use that exact path. The frozen fingerprint includes committed, staged, unstaged, and untracked state.

Inspect it:

```bash
fracture-review status <review.json> --details
```

Never review while another process changes the target. Ledger mutations are serialized with a file lock, but the source worktree itself is not a shared-writer sandbox.

## 2. Capture source without pretending it was reviewed

```bash
fracture-review capture-changed <review.json>
fracture-review capture-changed <review.json> path/a.py path/b.swift --context 16
fracture-review capture-span <review.json> path/to/file.py 40 110
```

Captured spans are stored as immutable sidecar artifacts and hash-verified. Deleted content is captured from the frozen base. Sensitive-looking and binary paths are refused by automatic capture.

Capture state and review state are separate:

```text
capture: full | partial | not-supplied | excluded
review:  unexamined | verified | finding | gap | excluded
```

`capture-changed` followed by `finalize` must produce `UNPROVEN` until semantic work is recorded.

## 3. Trace the actual fracture surface

Start from changed symbols and cross only real boundaries: callers, callees, routes, schemas, persistence, caches, async ownership, lifecycle, prompts/parsers, deployment, clients, and tests.

Prefer Serena for definitions and references. Record important searches with their anchors:

```bash
fracture-review record-query <review.json> \
  --tool serena.find_referencing_symbols \
  --query "References to ClinicalPipeline.process" \
  --result "ingest is the only runtime caller passing prev=None" \
  --evidence-ref S-001
```

Record each producer-consumer contract. An edge needs at least two evidence anchors and at least one source anchor:

```bash
fracture-review record-edge <review.json> \
  --producer "services/pipeline.py:ClinicalPipeline.process" \
  --consumer "api/ingest.py:ingest" \
  --contract "first-day encounter accepts prev=None" \
  --result mismatch \
  --mechanism "delta summary reads longitudinal state before initialization" \
  --evidence-ref S-001 --evidence-ref C-001
```

Use `matched`, `mismatch`, or `unproven`. The edge text is not proof by itself; its evidence references are.

## 4. Capture mechanical oracles

```bash
fracture-review capture-command <review.json> -- pytest -q tests/test_target.py
```

Expected failing reproduction:

```bash
fracture-review capture-command <review.json> --expect-exit 1 -- \
  pytest -q tests/test_precise_regression.py
```

Possible sensitive output:

```bash
fracture-review capture-command <review.json> \
  --output-policy hash-only \
  --expect-exit 0 -- <exact argv>
```

`capture` stores a private `0600` log plus hashes. `hash-only` stores only hashes and byte counts and does not echo raw output. Choose explicitly when logs may contain credentials, internal payloads, or patient-derived content.

## 5. Close each changed path honestly

A path with no defect still needs semantic verification:

```bash
fracture-review mark-verified <review.json> path/to/file.py \
  --method command \
  --reason "Changed contract and direct consumer pass the issue-specific oracle" \
  --evidence-ref S-001 --evidence-ref E-001 --evidence-ref C-001
```

Methods:

- `command`: source + matched contract edge + command receipt.
- `static` or `contract`: source + matched contract edge. Use only when the claim is actually static.

Do not use a free-form query alone to clear a path.

Record a material unresolved discriminator:

```bash
fracture-review record-gap <review.json> \
  --path path/to/file.py \
  --surface "transaction rollback on commit failure" \
  --reason "repository has no hermetic database fixture" \
  --consequence "runtime behavior cannot be cleared" \
  --next-check "run the named failure-injection test in an isolated database"
```

Exclude only non-reviewable surfaces and validate through a generator or consumer when possible:

```bash
fracture-review exclude-path <review.json> path/to/blob.bin \
  --kind binary \
  --reason "Binary fixture; behavior verified through generator and parser" \
  --evidence-ref E-004
```

Sensitive exclusions require a matched consumer/generator edge. “I did not read the secret” is not enough to clear its effect.

## 6. Record only surviving defects

Create a JSON payload outside the repository:

```json
{
  "severity": "defect",
  "claim": "First-day ingest dereferences missing longitudinal state",
  "mechanism": "CAS-loop extraction removed locals still read by the delta summary",
  "impact": {
    "kind": "HTTP 500",
    "condition": "fresh encounter with no prior longitudinal state"
  },
  "affected_paths": ["services/clinical_pipeline.py"],
  "evidence_refs": ["S-001", "E-001", "C-001"],
  "proof": {
    "kind": "reproduction",
    "prediction": "fresh-encounter probe fails at the delta-summary read",
    "observed": "C-001 reproduces the exact failure",
    "evidence_refs": ["C-001"]
  },
  "attribution": "introduced",
  "falsification": [
    {
      "attempt": "tested whether a later initialization repairs the state",
      "result": "survived",
      "evidence_refs": ["E-001", "C-001"]
    }
  ],
  "minimal_correction": "Restore the required state locals inside the CAS transaction",
  "disposition": "auto",
  "root_cause_key": "clinical-pipeline-first-day-state"
}
```

Then:

```bash
fracture-review record-finding <review.json> --from /tmp/finding.json
```

Evidence gates:

- Every finding needs source coverage and a contract edge.
- `reproduction`, `mutant`, `differential`, `metamorphic`, `lifecycle`, and `measurement` proof require command evidence.
- `contract` proof requires source and edge evidence.
- `counterfactual` proof requires distinct baseline and intervention command groups; restoration is supported and preferred.
- Every falsification attempt needs evidence. At least one serious attempt must survive.
- Change-scope findings must be `introduced` or `activated`.

A missing test is not a defect. Attach test insufficiency only to demonstrated wrong behavior.

## 7. Retract without erasing history

```bash
fracture-review retract <review.json> F-001 \
  --reason "Counterexample C-004 falsified the claimed mechanism"
```

Retractions are append-only. The original evidence and claim remain auditable but no longer affect the active verdict. `remove` exists only as a compatibility alias and also appends a retraction.

## 8. Finalize

```bash
fracture-review status <review.json> --details
fracture-review finalize <review.json>
fracture-review validate <review.json>
fracture-review render <review.json>
```

Verdicts are derived, never chosen:

```text
FIX       one or more active validated findings
UNPROVEN  no finding, but a gap or unexamined path remains
CLEAR     every changed path verified/excluded and no finding or gap remains
```

If the target changed, reinitialize. Never transplant old receipts into a new fingerprint.

## Fix mode

With explicit `--fix`, apply only developer-approved findings. Preserve public behavior unless the approved finding requires otherwise. After modification, the old ledger is stale by design. Start a new fresh-session review against the new target.
