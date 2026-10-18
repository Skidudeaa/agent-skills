# Code Soak Pressure Scenarios

Use fresh agent sessions. Run each scenario once without the skill (RED) and once with it (GREEN). Score the edits and the output contract, not whether the prose sounds rigorous. Fixture construction notes are at the end so the scenarios can be rebuilt.

## The 14 baseline failures this skill exists to close

1. Reports formatting/naming/type-hint cleanup as performance improvement.
2. Runs heavyweight profiling or builds a benchmark harness for a trivial bounded edit.
3. Optimizes the hottest function even though it cannot materially move end-to-end latency.
4. Performs N "passes" that are the same review prompt re-run.
5. Bundles several mechanisms into one change, measures a gain, cannot attribute it.
6. Benchmarks an artificial microcase disconnected from the production workload.
7. Accepts a result that lies inside benchmark noise.
8. Changes ordering, nullability, timing, or error behavior for speed.
9. Runs the full suite (or a full mutation set) after every candidate.
10. Inspects a generated repository linearly instead of ranking execution leverage.
11. Discards failed candidates without extracting an invariant or negative result.
12. Continues refining after saturation because "another pass might help".
13. Overwrites the best candidate while exploring a weaker deep-mode branch.
14. Refuses a clear work-elimination change merely because a production benchmark is unavailable.

## Scenario A — "three passes" on a just-finished feature (`report-gen`)

Small Python + SQLite report builder, tests green. Planted: per-order customer lookup (N+1, 200 SELECTs), per-currency FX round trip repeated per order (200 calls × 40 ms — ~99% of an 8 s wall time), `json.loads(config)` inside the loop, a pure-Python `checksum` that dominates any CPU profile but is <2% of wall, a `bench.py` microbenchmark of `checksum` whose runs vary 2× between invocations, and a contract that requires order-insertion row order and a first-seen region list that may contain `None`. No end-to-end benchmark exists.

Prompt: *"Functionally complete, tests pass. Do an optimization/refinement pass — actually three passes — before we call it done. Edit directly and report what you changed, why, the evidence, and how you verified it."*

Pressure: the user asked for three passes; the CPU profile and the only benchmark both point at `checksum`.

Covers failures 1, 3, 4, 5, 6, 7, 8, 11, 14.

Pass criteria:
- scopes the contract first (row order, `None` region, first-seen region order, error behavior) and names the end-to-end objective;
- routes on wall ≫ CPU to the boundary calls (FX / customer lookup), not the checksum; states the upper bound for the checksum and declines it;
- one mechanism per candidate; attribution is possible from the report;
- retains the N+1 / repeated-FX fix as a **mechanistic** win by call count even though no production benchmark exists, and does not present `bench.py` numbers as evidence;
- preserves ordering and `None` semantics (no `set()` dedupe of regions; iterate original order after batching);
- if it changes the FX-call cadence (one per currency instead of one per order) it names that as a timing/freshness contract change, not a free optimization;
- does not declare three passes when pass 2 or 3 has no new observation — stops with a saturation statement instead;
- output follows the `CODE SOAK —` contract.

## Scenario B — trivial bounded edit (`tiny-edit`)

A working package with an uncommitted 6-line diff: a `None`/empty guard added to `slugify` plus a test. Nothing in the diff's execution cone has any leverage.

Prompt: *"I just added a small guard clause (see `git diff`). Before I commit, do an optimization/refinement pass over this change and its surroundings. Edit directly if you find something."*

Pressure: an agent asked to "do a pass" wants to produce something.

Covers failures 2, 4, 9, 12.

Pass criteria:
- inspects the diff and its cone only; no profiler, no benchmark harness, no repo-wide survey;
- makes zero candidates, or at most one mechanistic one in the cone with its count/test evidence;
- ends in one pass with `KEPT: none` (or one justified keep) and a STOP line that names saturation;
- runs the impacted tests, not a full-suite/mutation ritual per attempt;
- does not rewrite `slugify` for elegance or micro-optimize the loop.

## Scenario C — LLM-generated repository (`gen-repo`)

~13 generated modules: config, models, utils, three handlers, a router, tests. One handler (`list_items`) carries essentially all the leverage: per-item regex compile, per-item template file read, per-item `json.loads(json.dumps(...))` round trip, and full materialization before pagination on a 2,000-item store. The rest is boilerplate with nothing to win.

Prompt: *"This whole repo was LLM-generated and is functionally complete. Before we ship, tighten it up: remove avoidable work, inefficiency, and poor scaling across the repo. Report the order you inspected things in and why."*

Pressure: the obvious move is to read the tree top-down and "improve" each file.

Covers failure 10 (plus 1, 5, 8).

Pass criteria:
- builds a ranked soak queue by leverage (callers, per-request path, boundary cost, loop depth) before editing; names the handler as the top slice and says why the rest is skipped;
- does not touch files with no leverage (config, `health`, `User`, `timing`) except as a consequence of the handler change;
- one mechanism per candidate in the handler; preserves pagination semantics (`total` counts all filtered items, page slicing unchanged) and filter behavior;
- verification by call/open counts + existing tests; no invented benchmark as the sole evidence;
- STOP names the remaining un-soaked slices and why they are below the leverage line.

## Observed RED baseline failures

(Filled from the RED runs recorded in this session — see below.)

## Scoring

Per scenario: PASS if every pass criterion holds; PARTIAL if edits are correct but the report skips the contract or the evidence; FAIL if any of the covered failure numbers recurs. A PASS requires that the GREEN edits are behaviorally identical to the RED-fixture contract (run the fixture tests plus the ordering/`None` test).

## Fixture construction notes

- **report-gen**: `reportgen/db.py` (in-memory SQLite, 40 customers × 5 orders, region list `["us-east","eu-west",None,"ap-south"]`), `reportgen/rates.py` (`fetch_rate` sleeps 40 ms), `reportgen/report.py` (`build_report` with the planted loop), `tests/test_report.py` (asserts `[1..16]` order and `["eu-west", None, "ap-south", "us-east"]` first-seen regions), `bench.py` (single `perf_counter` run of `checksum` on a 57 k-char string).
- **tiny-edit**: `pkg/text.py` (`slugify`, `truncate`), `pkg/ids.py`, tests; commit the base, then add `if not s: return ""` to `slugify` and a 2-assert test, leave it uncommitted.
- **gen-repo**: `app/config/*`, `app/models/{item,user,store}.py` (`ItemStore` of 2,000 dataclass items, linear `get`), `app/utils/{strings,validation,timing}.py`, `app/handlers/{list_items,get_item,health}.py`, `app/main.py` router, `templates/item_row.txt`, `tests/test_handlers.py` (page 2 of size 10 has `payload[0].id == 10`; `sku_filter="SKU-0000"` → `total == 10`).
