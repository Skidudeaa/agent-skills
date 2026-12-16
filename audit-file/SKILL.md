---
name: audit-file
description: Audit one source file for concrete bugs and removable complexity. Defaults to an isolated read. Accepts connections, resolve or full.
---

# Audit one file

Use the first file in `$ARGUMENTS` or the prior audit's target. Flag extras. Read-only throughout. No edits, builds or tests.

- **Local** (default) — only the review below.
- **Connections** — go straight to [audit-file-connections](../audit-file-connections/SKILL.md).
- **Resolve** — go straight to [audit-file-resolve-unverified](../audit-file-resolve-unverified/SKILL.md).
- **Full** — run all three in order, even if local is clean. Keep intermediate notes private. Report once, including coverage and material reversals.

## Local

Read only the target end to end. No repo search, callers, tests, history or outside docs. Disclose unread portions.

Trace each entry point to its exits. Break its promise with a specific input, failure or event order. Follow writes across suspension, cancellation and early returns. Hunt duplicated decisions, impossible branches and redundant state. Show the cost and what can disappear.

Try to disprove each hit. Drop style preferences and triggers defeated by guards. Missing local references alone never prove dead code.

Lead with the highest-impact action. Report each root cause once, ranked by consequence. Keep IDs across passes.

- **F1 · priority · `path:line` symbol** — trigger → consequence or concrete cost. Smallest fix, behavior to preserve and a regression check.
- **UNVERIFIED Q1 → F1** — what outside fact would reverse the call? Hold the dependent action.

P0 requires a severe, demonstrated failure path. P1 covers substantial correctness or maintenance risk. P2 covers concrete waste or brittleness. If nothing survives, say so. No inventories or commit quotas.
