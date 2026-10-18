# Code Soak — Deep Search

Load this only when **deep** soak is earned. Deep soak is exceptional: it spends multiple candidates on one target. Do not enter it because "another pass might help".

## Entry gates (all required)

1. The target has high leverage — the upper-bound question says the end-to-end objective can move materially.
2. A deterministic or statistically reliable evaluator exists (a representative workload with stable timing, or a mechanism count).
3. At least two **mechanistically different** candidates are plausible (different lens or different mechanism within a lens — not two spellings of the same idea).
4. Building each candidate is cheap relative to the potential gain.
5. The user asked for an aggressive search, **or** measured evidence from a prior soak pass points here.

If any gate fails, stay in measured soak with one candidate.

## Procedure

1. **Protect the best.** Record the current best implementation (commit hash, stash, or copy) before the first candidate. Every candidate is built from the best, never from another candidate. The best is replaced only by a candidate that passed the full keep gate.
2. **Isolate.** Build each candidate in its own worktree/branch or scratch copy so a failed candidate cannot leak into the best.
3. **Bound the search.** Two or three candidates, one round; a second round only if the first produced a retained change **and** re-observation exposes a new bottleneck. State the budget before starting.
4. **Eliminate cheaply first (Hyperband rule).** Run the cheapest gate (compile + impacted tests + mechanism count) on every candidate; drop failures before spending the expensive evaluation on any survivor.
5. **Contrast pairwise (EffiPair rule).** When two survivors differ in performance, diff them structurally and name the mechanism that explains the gap. That explanation — not the raw number — is the feedback for the next candidate. Do not iterate on an isolated timing number.
6. **Compare on multiple axes (Pareto).** Record latency/throughput, memory/allocations, I/O or call counts, and implementation complexity per candidate. A candidate dominated on every axis is dropped; among non-dominated candidates, choose by the Scope's primary objective and the admissibility rule. Do not collapse axes into one invented score.
7. **Keep a session-local scorecard.** For each candidate: lens, mechanism, hypothesis, gate results, numbers, verdict, and — for failures — the counterexample, invariant, or negative result it left behind. The scorecard dies with the session unless a benchmark or regression test in it deserves to become project code.
8. **Exit** when one candidate dominates and re-observation shows no new bottleneck, when all candidates are killed, or when the budget is spent. Merge only the best; delete the other worktrees.

## Failure discipline

A killed candidate must leave one artifact: a regression test, a property, a minimal failing input, an exposed invariant, or a rejected-mechanism entry with the evidence. The next candidate must not repeat a rejected mechanism.

Never overwrite the protected best while exploring. If unsure which tree is the best, stop and check the recorded hash before editing.
