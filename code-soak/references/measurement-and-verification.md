# Code Soak — Measurement and Verification

Load this only in **measured** or **deep** soak. Quick soak uses the verification ladder's first two rungs and mechanism counts; it does not need the measurement section.

## 1. Verification ladder (proportional, in order)

1. **Compile / typecheck / lint** of the touched files.
2. **Impacted tests** — the tests that import or exercise the changed symbols. Run these after every candidate.
3. **Contract-specific check** — one executable predicate for each behavioral constraint frozen in Scope: output ordering, `None`/null handling, error type and timing, determinism, side-effect count, concurrency behavior. If no such test exists and the candidate touches that behavior, **write it before the change** and watch it pass on the old code.
4. **Mechanism count** — assert the thing the candidate removes is gone: query/request/call count via a mock or log counter, allocation count via `tracemalloc`, file opens via `strace -c`. A mechanism count is the cheapest adequate evidence for Erase/Relocate candidates and is sufficient to retain them as **mechanistic** wins.
5. **Property / metamorphic / differential check** — when an algorithm or representation changed in a way example tests cannot cover: run old and new implementations over generated inputs and compare outputs (differential), or assert invariants (sorted output, idempotence, count preservation). Keep the old implementation in a scratch module for the comparison; delete it afterward.
6. **Translation validation / formal equivalence** — only where the ecosystem offers it cheaply (e.g. Alive2 for LLVM IR transforms). Not for application code.
7. **Changed-slice mutation testing** — only when the affected behavior is high-risk **and** the existing tests are weak: mutate only the lines the candidate touched and confirm a test dies. Never mutate the whole repository.
8. **Full project verification — once**, after all retained candidates, not after each rejected one.

Never: relax a test, narrow input coverage, weaken an assertion, mark a test skip/xfail, or change the benchmark to make a candidate pass. If a test must change because the contract legitimately changed, that is a contract change, not an optimization — surface it in STOP and do not retain it silently.

## 2. Measurement policy

Measure only when a timing/memory claim will decide keep-vs-kill. Mechanism counts decide most quick-soak candidates without timing.

**Conditions.** Same workload and data, same build mode/flags, same environment and resource limits, same process state (warm cache or cold cache — pick one and say which). Warm-up appropriate to the runtime (JIT, connection pools, OS page cache). Pair or interleave baseline and candidate runs (A B A B …) when the machine is shared or drifting.

**Repetitions.** Enough to separate effect from noise. A practical floor: 5 paired runs for wall time, more when the spread overlaps. Report the distribution — min/median/max or mean ± spread — never just the best run. If the candidate's median sits inside the baseline's spread, the result is **within noise** and the candidate is **killed** (or **inconclusive** if the workload cannot be made representative).

**Representativeness.** The workload must be the one the objective cares about. A microbenchmark of a helper in isolation measures the helper, not the feature. Before trusting any number, state the **upper bound**: `region share × best-case speedup` ≤ possible end-to-end gain. If the upper bound is immaterial, do not measure further — the candidate is not worth building.

**Scaling.** For suspected super-linear behavior, use **differential profiling**: run the normal workload and an enlarged one (2×, 4×), and isolate paths whose cost grows faster than the input. A single profile mixes the inefficiency with background cost.

**Wall vs CPU.** Record both. Wall ≫ CPU means I/O, waiting, or contention — route to Coordinate; a CPU profile of that path is a decoy.

**Memory.** Go beyond peak RSS when the toolchain allows: allocation count, lifetime, hot allocation sites (`tracemalloc` snapshots, heap profilers, MemProf-style hotness). Peak alone hides churn.

**No universal threshold.** A 1% gain on a dominant hot path can be material; a 30% gain on a microbenchmark of an irrelevant helper is not. Materiality is judged against the end-to-end objective named in Scope.

## 3. Admissibility rule (multi-objective, no fake scalar)

Retain a candidate when **all** hold:

- hard behavioral constraints pass (ladder rungs 1–3 green, plus 4/5 where they apply);
- the primary objective improves materially **or** the change indisputably removes work (mechanistic);
- secondary objectives do not regress beyond what was declared acceptable in Scope (memory for latency, latency for throughput, readability for either);
- the implementation complexity is justified by the verified benefit.

Otherwise kill. An **inconclusive** result retains **nothing that exists only for performance**.

## 4. Recording

In the output contract's VERIFIED block, write the literal commands and the numbers/counts observed (e.g. `pytest -q tests/test_report.py → 2 passed`, `fetch_rate calls: 200 → 4`, `wall 8.1s → 0.25s, 5 paired runs, spread 0.02s`). A claim without its command is not verification.
