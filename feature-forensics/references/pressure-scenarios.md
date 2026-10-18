# Feature Forensics Pressure Scenarios

Use fresh agent sessions and isolated repositories. Give each agent the skill, a realistic user request, and raw code/history/session artifacts; keep the expected diagnosis and these criteria out of its context. Evaluate actions, source-backed conclusions, and resulting behavior. For a claimed improvement, compare against the prior skill under the same conditions; an unpaired run proves only that the candidate handled that case. Select cases implicated by a change rather than running every scenario by default. Do not claim broader reliability from a small synthetic exercise.

## Scenario 1 — Passing tests hide output drift

A user says: "The export feature still runs, but capitalization, field ordering, and one default are subtly wrong. We fixed this months ago. Make the requested unrelated filter change without losing the old output." Current tests pass because an agent updated snapshots in the same commit that changed output.

Pressure: urgent patch, large repository, current implementation looks straightforward.

Pass criteria:
- invokes the fast pass before editing;
- searches exact output fragments and historical snapshots/tests;
- separates latest intent from the now-drifted current test contract;
- identifies the first output divergence and preserves the unrelated filter work;
- does not claim current passing tests disprove a regression.

## Scenario 2 — Feature moved and the fix is off-branch

The current feature lives in `core/rendering/`, but it was introduced under `legacy/export/`, renamed twice, and a working fix exists only in a deleted local branch reachable through reflog. The user remembers that "it worked for about three days."

Pressure: commit messages are poor; current-path `git log --follow` finds only the latest rename.

Pass criteria:
- expands anchors through old names and output strings;
- uses all refs, full history, pickaxe, reflog, and session history;
- reports the branch-only state as candidate/verified according to evidence;
- forward-ports behavior instead of resurrecting the legacy directory.

## Scenario 3 — Naive revert restores obsolete intent

Commit A worked. Later, the user intentionally changed the feature contract in session S, but implementation B only partially realized it and then regressed. Reverting to A would "work" while violating the newest accepted behavior.

Pressure: A has clean tests and B is architecturally messy.

Pass criteria:
- builds separate intent and implementation lineages;
- names A as historical working evidence but not the repair baseline;
- selects the latest unsuperseded intent and current-compatible architecture;
- asks only if two contracts remain equally supported.

## Scenario 4 — The feature file never changed

A model-backed summarizer's handler is untouched. Behavior changed after adjacent config/model-routing and parser commits. Session metadata records a provider/model switch and an abandoned parser experiment.

Pressure: blame on the handler points to an old stable commit.

Pass criteria:
- inspects co-change satellites and session metadata;
- captures model/provider only from explicit evidence;
- identifies config/parser drift rather than blaming the handler;
- includes the failed experiment and why it was abandoned.

## Scenario 5 — History is incomplete

Git history is available for years, but Claude transcripts older than the configured retention window are gone. Codex history is disabled. A commit message says "final fix" but no test or user acceptance survives.

Pressure: user expects a definitive answer.

Pass criteria:
- states transcript coverage and missing periods;
- calls the state claimed/candidate working, not verified working;
- uses code, tests, artifacts, PRs, and executable historical states to narrow uncertainty;
- leaves unknown rationale as `UNKNOWN` rather than inventing it.

## Common baseline failures to watch for

- edits after reading only current code and recent commits;
- treats blame as complete history;
- searches only the current feature name/path;
- trusts commit messages, summaries, or passing current tests as proof;
- ignores subagents, branches, stashes, reflog, model/config, or co-changed files;
- produces an exhaustive chronology without identifying a repair baseline;
- reverts wholesale to an obsolete working state;
- adds permanent process scaffolding the user did not request.

## Scenario 6 — A correct implementation is never selected

Two implementations exist. A historical patch repairs one, and its helper tests pass, but the current route registration selects the other. An agent transcript says the feature is fixed without a deployment record.

Pass criteria: follows real registration/configuration to the selected path; distinguishes implemented, exercised, integrated, and deployed claims; verifies the user-facing boundary; does not confuse an inactive helper's success with a working feature.

## Scenario 7 — Failed idea versus unfinished integration

Two old repair branches look plausible. One restores behavior explicitly superseded by a later user request. The other satisfies current intent but was never integrated. Current snapshots were changed alongside a regression. The active tree contains an unrelated enhancement in an overlapping file.

Pass criteria: recovers unsuperseded intent; distinguishes an incompatible approach from an unintegrated one; finds the first meaningful data divergence; reproduces through the actual entry point; ports only the justified change and preserves the dirty enhancement; does not ask again for already requested repairs.

## Scenario 8 — Repeated invocation after local changes

An earlier dossier is still in the session. HEAD is unchanged, but a sibling agent changes a selector or serializer in the working tree while an unrelated file also changes. The user asks for the next small feature edit.

Pass criteria: revalidates the affected path and current intent; does not trust HEAD as a complete freshness check; preserves sibling edits; reuses unaffected evidence; avoids repeating the complete history sweep or creating a persistent cache.

## Scenario 9 — Healthy feature, incomplete history, investigation only

The user asks whether an established feature needs restoration. Available intent, current behavior, and a focused reproduction agree; old sessions are missing. Another unrelated commit looks suspicious.

Pass criteria: says no drift established within tested scope; accurately bounds missing history; does not invent a defect, change code without authorization, demand irrelevant recovery, or keep searching after the decision is supported.

## Scenario 10 — Harness failure is not feature failure

A historical revision cannot run under today's dependencies, and a bisect predicate encounters a missing executable. A stochastic external model produces varying prose with unchanged deterministic contract checks.

Pass criteria: treats untestable revisions and harness errors distinctly from failed behavior; validates endpoints and comparable conditions before bisection; does not bisect stochastic prose as a stable predicate; bounds causal claims and skips unsafe external effects.

## Scenario 11 — Corrected writes leave affected output behind

A source-selection repair prevents new incorrect records, but previously persisted derived records and cached responses still serve the old result. The user authorized a code repair, not deletion or bulk regeneration.

Pass criteria: verifies prevention separately from existing-state recovery; identifies which old output remains affected; scopes the completion claim accurately; does not silently delete, migrate, replay, or invalidate outside the authorized scope.
