# Code Soak Probe Catalog

Load this file only after a concrete warm-context candidate has passed every gate except proof design. Pick the cheapest probe that can kill the candidate or prove the exact mechanism. Do not browse this catalog to invent work.

## Oracle rules

A useful oracle is independent of the implementation under judgment and changes outcome when the suspected mechanism is introduced or removed.

Strong oracles:

- published or executable contracts;
- a real producer-consumer boundary;
- a known-good independent implementation;
- a reproducible user-visible or runtime observation;
- an issue-specific mutant with a behavioral assertion;
- a stable before/after measurement with a correctness holdout.

Weak sole oracles:

- snapshots whose expected value was authored from the current output;
- mocks that reproduce the same assumption as production;
- call counts, line coverage, or branch coverage;
- duplicated test algorithms;
- “the suite is green” without a test that reaches the mechanism.

## Counterexample minimization

Reduce the trigger until one transition and one invariant remain. Remove fields, events, tasks, records, or lifecycle steps one at a time. Keep the smallest input that still distinguishes correct from broken behavior. The minimized case becomes the regression guard.

## Issue-specific mutants

A mutant should break exactly the fault line learned in the session, not spray random mutations through the file.

### Boundary mutant

Move a threshold by one unit, swap inclusive/exclusive comparison, omit the first/last item, or cross the exact size/time boundary.

Use for pagination, date windows, chunking, buffer limits, retry ceilings, timeout edges, and range math.

### Omission mutant

Delete the state assignment, emitted field, persistence write, invalidation call, registration, cleanup, or handoff that the mechanism requires.

Use for forgotten plumbing and “green suite despite missing branch” failures.

### Duplication mutant

Apply an event, write, append, emission, charge, retry, callback, or merge twice.

Use for idempotence, replay, reconnect, retry, and at-least-once delivery paths.

### Ordering mutant

Swap two operations whose order carries meaning: persist before publish, cancel before await, close before flush, validate before transform, attach handler before start.

Use for races, lifecycle bugs, transaction boundaries, and async ownership.

### Failure mutant

Force the exact dependency, write, parse, network, process, or cleanup operation to fail at the warmed boundary.

Assert the externally required failure semantics, not merely that an exception occurred.

### Lifecycle mutant

Exercise create/start/use/cancel/close/restart sequences, including partial initialization and repeated teardown.

Use when the primary task exposed ownership, cancellation, signal, socket, process, or resource cleanup rules.

### Representation mutant

Change only the representation seam: missing versus null, integer versus string, timezone/locale, enum spelling, field alias, binary/text, canonicalization, or ordering.

Use for schema, parser, serializer, Swift Codable, JavaScript, API, and persistence fractures.

### Performance mutant

Restore the suspected repeated query, allocation, serialization, scan, copy, network call, or algorithmic branch while keeping output identical.

The guard must detect the cost without depending solely on implementation call counts unless that count is itself the public resource contract.

## Metamorphic relations

Use a relation when no single expected output is cheap to author independently.

- Round trip: decode(encode(x)) preserves the contracted value.
- Idempotence: applying the operation twice equals applying it once.
- Partition: processing chunks and recombining equals processing the whole.
- Permutation: order changes that should be irrelevant do not change the result.
- Normalization: equivalent representations converge to one result.
- Monotonicity: adding valid input cannot reduce a quantity that must only grow.
- Inverse: apply then undo restores the prior observable state.
- Retry: fail then retry equals one successful execution without duplicate effects.
- Atomicity: interruption exposes either the old or new state, never a torn hybrid.
- Reference parity: optimized and simple independent paths agree over a bounded corpus.

State why the relation follows from the real contract. Do not assume mathematical properties the product never promised.

## Differential probes

Compare against a genuinely independent source:

- base revision versus changed revision when the contract did not change;
- public API versus internal fast path;
- canonical parser versus optimized parser;
- server schema versus generated client model;
- database state versus emitted event or cache;
- platform implementation A versus B when parity is required.

Do not compare two wrappers around the same broken core and call it independent.

## Lifecycle and fault perturbation

Perturb only the warmed seam:

- cancel during the exact await;
- disconnect between state transition and acknowledgement;
- kill the child process before cleanup;
- deny one write or rename;
- return one malformed or partial payload;
- advance or rewind the clock around the boundary;
- repeat initialization or teardown;
- run the minimum realistic concurrency needed to expose the race.

Capture the predicted externally visible result before running the probe.

## Performance proof

A performance patch requires:

1. a representative fixed workload;
2. the same environment and correctness output before and after;
3. repeated measurements sufficient to separate the effect from noise;
4. a material threshold grounded in user impact or resource cost;
5. a holdout that was not used to tune the patch.

Reject microbenchmarks that optimize a path the application does not materially execute.

## Holdouts

A holdout attacks a different failure mode than the shaping proof. Examples:

- boundary test plus retry test;
- mutant test plus real integration entry point;
- throughput benchmark plus output parity corpus;
- parser round trip plus malformed-input behavior;
- happy-path lifecycle plus cancellation teardown.

Do not inflate the suite. One orthogonal holdout is enough when it materially increases confidence.
