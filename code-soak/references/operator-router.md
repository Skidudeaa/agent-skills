# Code Soak Operator Router

Load this only while running `code-soak`. Read **§0** to pick a lens, then read **only that family's cards**. Do not scan all five families looking for something to do — the signal picks the family, and one candidate per pass.

## 0. Evidence router — signal → lens

| Observed signal | Lens |
|---|---|
| Same query/request/read/parse/serialize/sort/hash happens more than once per unit of work, or results are computed and discarded | **1 Erase** |
| Necessary work sits inside a loop or per-request path but its inputs are loop-/request-invariant; boundary calls are issued one item at a time | **2 Relocate** |
| Linear scan inside a loop, repeated `in list`, list→set→list churn, copies of large structures, nested iteration over the same collection, cost grows faster than input | **3 Re-represent** |
| Wall time ≫ CPU time; sequential awaits; per-item round trips to DB/network/disk/subprocess; lock held across I/O; unbounded fan-out; repeated fetches of the same remote value | **4 Coordinate** |
| Profile shows one compute kernel dominating **and** the upper-bound question (below) says it can move the end-to-end number | **5 Specialize** |

Before any lens, ask the **upper-bound question**: if this region cost zero, how much would the end-to-end objective improve? If the answer is immaterial, that region is not a candidate — regardless of how hot it looks in a profile or microbenchmark.

Wall ≫ CPU routes to **Coordinate** before anything else; a CPU-hot helper inside an I/O-bound path is a decoy.

## 1. Erase work

**Repeated parse/decode of an invariant input**
- Trigger: `json.loads`/`yaml`/regex-compile/template-read of the same bytes inside a loop or per request.
- Mechanism: parse once before the loop (or at module/first-use); pass the parsed value.
- Expected effect: removes N−1 parses; usually tiny wall gain, real allocation gain; mechanistic win even when unmeasurable.
- Evidence: the input expression is loop-invariant (grep its definition; confirm nothing mutates it).
- Falsifier: the input actually varies per iteration, or parsing has side effects (validation errors expected per item).
- Hazards: error timing changes (a bad config now fails before the loop instead of on item 1) — usually acceptable, say so explicitly.
- When not: the parse is already hoisted by the runtime (e.g. `re` module cache) and the only cost is a dict lookup.
- Cheapest verification: existing tests + one count assertion (mock/patch the parser and assert call count == 1).

**Duplicate query / request / file read**
- Trigger: same key fetched twice in one unit of work, or fetched for results never used.
- Mechanism: fetch once and reuse; delete fetches whose result is discarded.
- Evidence: trace the value; show every consumer (or none).
- Falsifier: a consumer exists on a path you did not read (exceptions, logging, debug hooks).
- Hazards: the second fetch was a deliberate freshness re-read.
- Cheapest verification: call-count assertion; query log count before/after.

**Discarded computation / dead wrapper**
- Trigger: value computed then overwritten or never read; wrapper that forwards args unchanged.
- Mechanism: delete it.
- Evidence: no reads (grep all callers; check dynamic access patterns like `getattr`, reflection, serialization of `__dict__`).
- Falsifier: the call has side effects (metrics, caching warm-up, validation).
- Cheapest verification: tests + grep for symbol; for side-effect suspicion, read the callee.

**Redundant traversals**
- Trigger: two or more full passes over the same collection producing independent results (e.g. `sum(...)` then `max(...)` then a filter).
- Mechanism: fuse into one loop **only if** the fused loop is not harder to read than the passes it replaces.
- Expected effect: constant-factor; usually not worth it below ~10^5 items. State the upper bound first.
- Hazards: short-circuit semantics lost; generator consumed twice.
- When not: collections are small and the passes are idiomatic one-liners.

**Materialization where streaming suffices**
- Trigger: `list(...)`/`fetchall()`/full read into memory followed by a single sequential consumer.
- Mechanism: iterate the cursor/generator directly.
- Hazards: cursor invalidated by later writes on the same connection; consumer needs `len()` or random access; result must be reusable.
- Cheapest verification: tests + peak-memory counter (`tracemalloc`) on the representative input if memory is the objective.

## 2. Relocate work

**Hoist loop-/request-invariant work**
- Trigger: expression inside a loop whose operands do not change across iterations (config, compiled regex, template, connection, formatter).
- Mechanism: move it above the loop; for per-request invariants, module-level or lazily-initialized singleton.
- Evidence: operand definitions are outside the loop and not mutated inside it.
- Falsifier: the operand is reassigned inside the loop, or the "invariant" is per-tenant/per-user in production even if constant in the test.
- Hazards: stale state across requests when hoisted to module scope (config reloads, per-test isolation).
- Cheapest verification: tests + call-count assertion.

**Batch boundary crossings (N+1)**
- Trigger: one DB/HTTP/RPC/file/subprocess call per item in a loop, keyed by a value available up front.
- Mechanism: collect keys, issue one `IN (...)`/bulk endpoint/join, index results by key, then loop. Chunk if the key set is unbounded.
- Expected effect: round trips N → ⌈N/chunk⌉. This is a **mechanistic win**: retain it without a production benchmark; measure the call count instead.
- Evidence: count calls (query log, mock counter, `strace -c`, request log).
- Falsifier: the per-item call depends on the previous item's result; the backend lacks a batch form; items need isolation (per-item transactions).
- Hazards: ordering — iterate the original item order, not the batch result order; missing keys — preserve the "not found" behavior (None/exception) per item; duplicates in the key set; parameter limits (SQLite 999/32766 variables, URL length).
- Cheapest verification: tests + assert call count == 1 (or ⌈N/chunk⌉) + an explicit ordering/missing-key test if none exists.

**Cache a repeated computation**
- Trigger: same pure function called repeatedly with a small key space per unit of work.
- Mechanism: local dict memo scoped to the unit of work; `lru_cache` only when the function is pure and the key space is bounded across the process.
- Evidence: hit-rate estimate from the key distribution (count distinct keys vs calls).
- Falsifier: keys are nearly unique; the function reads mutable state; invalidation is needed and has no trigger.
- Hazards: unbounded growth; staleness; caching exceptions; thread-safety; caching on unhashable/mutable args.
- When not: you cannot name the invalidation rule. Prefer the per-call-scope memo that dies with the request.
- Cheapest verification: tests + call-count assertion under the representative key distribution.

**Defer or move off the critical path**
- Trigger: work whose result is needed later or never on the common path (logging formatting, metrics, audit serialization, optional enrichment).
- Mechanism: compute lazily at first use; or move to a background/after-response step when the contract allows.
- Hazards: changes timing semantics (when errors surface, when side effects happen) — this is a contract change; say so and only do it if the contract permits.

**Reuse buffers/connections/clients**
- Trigger: connection/client/session/compiled object created per call.
- Mechanism: create once, reuse; pool where concurrency requires.
- Hazards: lifecycle (close/cleanup), thread/async safety, stale connections.
- Cheapest verification: tests + construction-count assertion.

## 3. Re-represent work

**Indexed lookup instead of linear scan**
- Trigger: `x in list`, `next(i for i in items if i.id == k)`, nested loops matching keys.
- Mechanism: build a dict/set keyed on the lookup field once; O(n·m) → O(n+m).
- Expected effect: material only when n·m is large; do the upper-bound arithmetic with the real sizes.
- Hazards: duplicate keys (first-wins vs last-wins); unhashable keys; `None` keys; insertion order if iteration order is visible.
- Cheapest verification: tests + a property/equivalence check old-vs-new on a generated input.

**Eliminate accidental quadratic behavior**
- Trigger: `list.insert(0, …)`/`pop(0)` in loops, string concatenation in loops, `+=` on tuples/lists of lists, repeated `sorted` inside a loop, `in` against a growing list.
- Mechanism: deque, join, accumulate-then-sort, set membership.
- Evidence: scaled-workload comparison (2× input → ≈4× time) or visible complexity.
- Hazards: stability of sort, order of dedupe (`list(dict.fromkeys(x))` preserves order; `set` does not).

**Replace copies with views/streaming; separate hot and cold fields**
- Trigger: slices/copies of large arrays or dicts, `deepcopy`, re-serialization round-trips (`json.loads(json.dumps(x))`), loading wide records to use two fields.
- Mechanism: views/`memoryview`/iterators; project only needed columns; split hot/cold structures.
- Hazards: aliasing — callers may mutate what was previously a copy; identity semantics.
- Cheapest verification: tests + a mutation-isolation test if aliasing is possible.

**Choose the representation matching the dominant operation**
- Trigger: frequent membership tests on a list; frequent ordered-range queries on a dict; frequent min/max on an unsorted list.
- Mechanism: set/frozenset, sorted container/bisect, heap.
- When not: collection is small and the dominant operation is not actually dominant in the end-to-end path.

## 4. Coordinate work

**Sequential waits that can overlap**
- Trigger: independent I/O awaited one after another; wall ≫ CPU.
- Mechanism: `gather`/thread pool/async batch with a bounded concurrency limit.
- Evidence: wall vs CPU time; dependency graph shows independence.
- Falsifier: calls share a connection that is not concurrency-safe; downstream rate limits; ordering of side effects matters.
- Hazards: error semantics (first failure vs all failures), result ordering (collect by index), resource exhaustion from unbounded fan-out, retry storms.
- Cheapest verification: tests + wall-time measurement on the representative workload (this is one of the few cases where a timing number is required, because correctness of overlap is not visible statically).

**Repeated remote fetch of the same value**
- Trigger: same remote key fetched per item (rates, feature flags, user profile).
- Mechanism: fetch the distinct key set once per unit of work (per-request memo), or batch.
- Hazards: freshness contract; per-request memo is safe, process-wide cache needs an invalidation rule (see Relocate/cache).
- Cheapest verification: call-count assertion == number of distinct keys.

**Lock contention / lock held across I/O**
- Trigger: lock acquired around a network/disk call; coarse lock on a hot path.
- Mechanism: shrink the critical section; copy-then-release; per-key locks.
- Hazards: TOCTOU races introduced by shrinking; deadlock ordering with per-key locks.
- Cheapest verification: targeted concurrency test; never retain on reasoning alone if the invariant is non-trivial.

**Queueing / backpressure / over-parallelization**
- Trigger: thread or task count ≫ cores with CPU-bound work; unbounded queues; thundering-herd cache refresh.
- Mechanism: bound the pool; single-flight on cache miss; batch.
- Hazards: throughput vs latency trade-off is a contract question; do not silently change it.

## 5. Specialize the kernel

Enter only after the upper-bound question says the kernel can move the end-to-end number, and after lenses 1–4 are saturated for that path.

**Use the optimized/native path already available**
- Trigger: pure-Python/JS loop over numbers or bytes where a stdlib or already-installed library primitive exists (`bytes`/`hashlib`/`sum`/`map`, NumPy vectorization, DB-side aggregation, built-in sort key).
- Mechanism: replace the loop with the primitive. Prefer stdlib → already-installed dependency → new dependency (last, and only with a measured gain).
- Hazards: semantics of the primitive differ (overflow, NaN, stability, encoding, tie-breaking).
- Cheapest verification: differential test old-vs-new over generated inputs + measured gain on the representative input.

**Check what the compiler/runtime already did**
- Trigger: about to hand-optimize a loop in a compiled language or JIT runtime.
- Mechanism: read optimization remarks/diagnostics first (e.g. `-Rpass`/`-Rpass-missed`, JIT deopt logs, query `EXPLAIN`). Fix what it *missed*; do not duplicate what it *did*.
- When not: the toolchain exposes nothing — then the next step is measurement, not cleverness.

**Memory layout, SIMD, GPU, platform-specific**
- Trigger: measured kernel with confirmed leverage, representative workload, and a reliable evaluator.
- Mechanism: deep mode only (`references/deep-search.md`); never in quick soak.
- Hazards: portability, build complexity, maintenance cost that must be justified by the measured benefit.

## After a retained change

Re-observe the **same path** with fresh evidence before choosing the next lens. A retained change moves the bottleneck; the next candidate comes from the new observation, not from the next row of this file.
