# Feature Forensics Pressure Scenarios

Use fresh agent sessions. Run each scenario once without the skill and once with it. Score the produced actions and dossier, not whether the prose sounds confident.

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
