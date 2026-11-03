---
name: audit-file-connections
description: Correlate a single-file audit with real app connections. Use after audit-file-local, when the user asks for a second pass, connection audit, app-context audit, or to reconcile isolated file findings against callers, dependencies, tests, contracts, state, lifecycle, or layout.
---

# Audit File Connections

## Instructions

When applying this skill, replace `$ARGUMENTS` with the first file path supplied by the user.

You are doing the SECOND PASS after a local single-file audit.

Target file:

$ARGUMENTS

Use the prior isolated audit from this conversation if available. If no prior audit is available, still inspect app context and mark the reconciliation section LIMITED because no isolated audit was provided.

This is read-only. Do not edit files. Do not run builds or tests. Do not dispatch subagents in this command.

Goal:
Determine what actually matters once this file’s real app connections are considered.

This is not a rewrite prompt. This is not a broad architecture review. This is a bounded repo-context audit of one file.

Inspect only what is needed to understand:
- inbound callers
- outbound dependencies
- imported types/modules/helpers
- routes/events/API contracts
- shared state
- async or lifecycle interactions
- tests directly covering this file
- config/feature flags directly affecting this file
- UI rendering/data-flow/layout contracts if relevant

Search guidance:
- Grep for the target type/function/component/init name.
- Grep for important public symbols exported by this file.
- Read direct callers and direct dependencies only.
- Read tests only if they directly target this file or its public behavior.
- If more than ~12 files look relevant, sample the highest-signal files and mark coverage PARTIAL.

Do not:
- edit files
- propose giant refactors
- review unrelated modules
- redesign the app
- invent missing architecture
- recommend changes just because code is ugly
- expand scope beyond this file’s real connections
- repeat the isolated audit unless app context changes the verdict

Critical rule:
Context can either confirm debt or prove ugly code is load-bearing. Your job is to separate real problems from false positives.

Evidence rules:
- Every confirmed caller/dependency/contract claim must include path:line evidence when available.
- If a claim can be verified by reading 1–3 directly referenced files, verify it now before marking UNVERIFIED.
- Use UNVERIFIED only when the needed context is outside this bounded scope, requires execution/building, or would require broad investigation.
- Do not leave cheap constants, directly referenced types, or direct caller facts unresolved.

Geometry/layout rule:
- Treat visual constants, padding, frame sizes, z-order, clip shapes, masks, opacity curves, animation timings, and lifecycle ordering as contracts until proven otherwise.
- Before recommending a change to any geometry/layout/animation number, identify every sibling/parent/caller that appears to depend on it.
- Prefer naming geometry constants over changing them.
- If a number is load-bearing, say so directly.

Output exactly this structure:

## VERDICT

2–5 blunt sentences. State whether the isolated concerns survive app-context review.

## CONTEXT MAP

List only confirmed connections.

### Inbound callers
- File/function:
- Evidence:
- Why it calls this file:

### Outbound dependencies
- File/module/API:
- Evidence:
- What this file depends on it for:

### Shared state / contracts
- State, event, route, schema, UI lifecycle, feature flag, layout, or data contract:
- Evidence:
- Why it matters:

### Direct tests
- Test file:
- Evidence:
- What behavior it covers:

## FINDING RECONCILIATION

For each major finding from the isolated audit:

### Finding
- Status: confirmed / weakened / rejected / upgraded / limited
- Reason:
- Evidence:
- Correct action:

Definitions:
- confirmed = still real after checking callers/contracts
- weakened = real but lower priority because context limits blast radius
- rejected = looked bad locally but is justified by app behavior
- upgraded = worse than it looked locally because callers/contracts amplify it
- limited = insufficient prior audit or insufficient bounded context

## CROSS-FILE RISKS

Only list risks that require app context to see.

For each:
- Risk:
- Files involved:
- Evidence:
- Why it matters:
- Minimal fix:
- What NOT to do:

## LOAD-BEARING UGLINESS

List code that looks bad locally but should not be casually changed.

For each:
- Location:
- Evidence:
- Why it exists:
- Safer future cleanup:

## BEHAVIOR-CHANGE WARNINGS

List any isolated-audit recommendation that may change runtime behavior, layout, animation, API behavior, persistence, parsing, or visual output.

For each:
- Proposed change:
- Why it is not purely mechanical:
- Safer options:
- Recommendation:

## SAFE PATCH SET

Give the smallest useful patch plan.

Rules:
- 3–8 commits max.
- Each commit must be independently reviewable.
- Each commit should reduce debt without changing external behavior unless explicitly stated.
- Prefer deletion, guard tightening, naming, small helper extraction, deduplication, or error-path cleanup.
- No “rewrite module” commits.

Format:

1. Commit:
   - Files:
   - Change:
   - Risk:
   - Verification:

## UNVERIFIED FOR STEP 3

List only unresolved items that materially affect patch safety.

For each:
- Question:
- Why it matters:
- Likely files to inspect:
- What would change in the patch plan:

## FINAL PRIORITY ORDER

Rank what is actually worth doing now:

1. Must do:
2. Should do:
3. Could do:
4. Skip:
