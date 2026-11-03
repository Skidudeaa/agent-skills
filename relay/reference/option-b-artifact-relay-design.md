# Option B Design

## Purpose

The orchestrator must finish Option B on live Census. It must use the two existing collaborators as a relay. It must produce verified results instead of status messages.

The first deliverable is a paste-ready orchestrator prompt. The prompt must direct immediate execution rather than describe the relay method.

## Raw Context

The supplied transcript is the only available project evidence. The actual repository, agent status, and artifacts are unavailable in this workspace.

Option B keeps the brown patient rows and lifts the surrounding page. The stopped Option B2 work must not become a rival implementation.

The user requires two collaborators. Each collaborator must supply what the other collaborator needs for the next step.

The newest user instruction overrides the current relay state. The orchestrator must not create duplicate agents or independent design alternatives.

## Roles

### Orchestrator

The orchestrator owns the mission, relay state, artifact validation, and completion gates. It routes actionable handoffs between the collaborators. It does not create another design or edit the implementation.

The orchestrator maintains one durable relay ledger. It independently checks decisive command output and screenshots.

### Designer

The designer is the sole writer of the Option B implementation. It produces inspectable increments and addresses measured corrections.

The designer supplies changed files, self-check results, and a specific verification request. It does not modify the verifier's artifacts.

### Verifier

The verifier owns the test page, measurements, screenshots, and check results. It measures the designer's current revision on live Census.

The verifier returns one prioritized correction or a release recommendation. It does not modify the Option B implementation.

## Startup Procedure

1. Inspect the actual collaborator status, workspaces, artifacts, and recent changes.
2. Map the existing Option B builder to the designer role.
3. Map the existing measurement collaborator to the verifier role.
4. Locate the current Option B revision and the existing test page.
5. Discover the established Census viewports and verification commands.
6. Preserve useful existing work and exclude stopped Option B2 artifacts.
7. Assign exclusive file ownership before the relay continues.
8. Resume the current relay step instead of restarting completed work.

The orchestrator must not request information that it can discover locally. It must not estimate completion time.

## Relay Ledger

The orchestrator stores the ledger at `.orchestration/option-b/relay.md` in the target workspace. Only the orchestrator writes this ledger.

Each ledger entry contains these fields:

- Cycle number.
- Current revision.
- Sender and recipient.
- Changed files.
- Artifact paths.
- Command results.
- Screenshot paths.
- Gate status.
- One next action.
- Expected artifact from the recipient.

A handoff must contain a new artifact and one executable next action. The orchestrator rejects handoffs containing only encouragement, status, or a request to continue.

## Relay Cycle

1. The designer produces one inspectable Option B increment.
2. The designer records changed files and self-check evidence.
3. The designer requests verification against specific gates.
4. The orchestrator validates the handoff and routes it to the verifier.
5. The verifier measures that exact revision on live Census.
6. The verifier captures screenshots and relevant check results.
7. The verifier returns one prioritized correction or a release recommendation.
8. The orchestrator validates the evidence and routes the handoff.
9. The designer addresses the correction and creates a new revision.

Every cycle must change the implementation, evidence, or gate status. Repeated evidence without new information does not count as progress. The orchestrator replaces generic prompts with the missing input or exact correction.

## Completion Gates

Option B is complete only when every gate passes on the same revision.

1. The page is visibly lifted, and the patient rows remain brown cards.
2. Live Census renders with real data.
3. Existing Census interactions still work.
4. Text and state colors remain legible at the established viewports.
5. Relevant checks pass without new console errors.
6. One repeatable command reproduces the verification results.
7. The orchestrator independently inspects the decisive output and screenshots.

The final delivery names the verified revision and changed files. It includes the verification command, screenshot paths, and remaining external blockers.

## Failure Control

The orchestrator rejects a handoff when its artifact or evidence is missing. It returns a precise corrective request to the same collaborator.

After two failures of one gate, the designer must change the implementation hypothesis. The orchestrator includes the raw failure evidence with that request.

When a collaborator stalls, the orchestrator inspects its last valid handoff. It resumes that collaborator with the exact missing input.

When ownership conflicts appear, the orchestrator stops simultaneous writes. It restores sequential handoffs before work continues.

When an external blocker prevents completion, the orchestrator reports the exact blocker. It also reports the latest verified revision and completed gates.

## Progress Reports

Each progress report contains four facts:

- Current revision.
- New artifact or evidence.
- Changed gate status.
- Current next action.

The orchestrator must not report unsupported progress or time estimates. It must not describe agent activity as a result.

## Failure Tests For The Prompt

The prompt must handle these scenarios without improvisation:

1. A designer handoff lacks an inspectable artifact.
2. A verifier handoff lacks reproducible evidence.
3. One gate fails twice on consecutive revisions.
4. A collaborator stalls before completing its handoff.
5. Both collaborators attempt to write the same files.
6. The user changes the mission during a relay cycle.
7. Every gate passes on one revision.

## Scope

The deliverable includes startup discovery, role assignment, the relay ledger, handoffs, gates, failure handling, and final reporting.

The deliverable excludes an executable runner, another visual alternative, unrelated refactoring, and cosmetic micro-optimizations.
