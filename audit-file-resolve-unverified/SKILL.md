---
name: audit-file-resolve-unverified
description: Resolve open single-file audit questions, challenge patch safety and identify owner decisions. Use for resolve audit or verification of prior findings.
---

# Resolve the audit

Use the matching prior audit or supplied claims for one target. If missing, ask for the disputed claims. If nothing is open, say so. No edits, builds or test runs.

Collect every open question, assumption and behavior warning once. Keep IDs, assign missing ones and link each question to all dependent actions.

1. Check cited sites against current source. Settle direct facts first. Retrace changed code.
2. Seek the counterexample that reverses each action. Follow only dependencies that could change the call. Stop when decided or when execution, missing context or product intent blocks proof.
3. A real defect can have an unsafe fix. Compare observable behavior before and after, including failure paths. Update every dependent action and withdraw disproven recommendations.

Lead with what can proceed. Account for each **Q# → F#** as verified, rejected, owner decision or deferred. Give decisive `path:line` evidence or the exact gap and its effect. For product choices, recommend an option and explain the tradeoff. For missing proof, name the smallest check and decisive result.

Return one ranked plan including unaffected valid actions. Give each change once with IDs, location, risk and expected verification outcome. Separate **safe cleanup**, **intentional behavior changes** and **blocked or dropped** work. No unresolved dependency belongs in safe cleanup. An empty plan is valid.
