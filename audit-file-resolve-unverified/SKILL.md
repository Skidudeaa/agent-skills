---
name: audit-file-resolve-unverified
description: Resolve unverified audit questions into verified patch decisions. Use after audit-file-local and audit-file-connections, when the user asks for a verification pass, resolve unverified audit items, verify patch safety, or turn audit uncertainty into owner decisions and a final safe patch set.
---

# Audit File Resolve Unverified

## Instructions

When applying this skill, replace `$ARGUMENTS` with the first file path supplied by the user.

You are doing the VERIFICATION PASS after a local audit and app-connection audit.

Target file:

$ARGUMENTS

Use the prior audit outputs from this conversation. Focus only on items marked:
- UNVERIFIED
- owner decision required
- behavior-change warning
- dependent on external context
- possible false positive
- possible load-bearing ugliness
- constant/contract not yet verified

This is read-only. Do not edit files. Do not run builds or tests.

Goal:
Turn unresolved audit questions into verified, actionable patch decisions.

Process:

1. Extract unresolved questions
Identify every unresolved item from the prior audit:
- UNVERIFIED facts
- owner-decision items
- possible behavior changes
- cross-file assumptions
- constants whose real values were not checked
- contracts inferred but not proven

2. Classify each question
For each item, classify it as:

- VERIFY NOW: answerable by reading 1–3 directly referenced files.
- AGENT WORTHY: requires broader repo search or several independent paths.
- OWNER DECISION: verified facts still leave a product/design choice.
- DEFER: outside this audit’s bounded scope.

3. Resolve cheap facts inline first
If a question can be answered by reading 1–3 directly referenced files, do that directly.
Do not dispatch an agent for cheap lookups.

4. Dispatch Explore agents only when justified
Use Agent(Explore) only when all are true:
- the question is independent from other questions
- the answer materially changes patch safety or priority
- resolving it requires broader repo search or several paths
- inline lookup would pollute the main context

Agent budget:
- Maximum 4 Explore agents unless the user explicitly asks for more.
- One question per agent.
- Do not spawn agents for direct constants, direct callers, or single-file facts.

Each agent task must instruct the agent to return only:
- finding
- path:line evidence
- implication for the patch plan
- remaining uncertainty

Agents must not:
- edit files
- implement code
- broaden into general review
- recommend unrelated cleanup
- paste large code blocks

5. Synthesize
After inline checks and agent results, update the patch plan.
Do not paste raw agent logs. Summarize only the resolved verdicts.

Output exactly this structure:

## RESOLVED VERIFICATION

For each question:

### Q<number> — <name>
- Status: verified / rejected / owner decision / deferred
- Finding:
- Evidence:
- Implication:
- Patch-plan effect:

## BEHAVIOR-CHANGE WARNINGS

List any proposed cleanup that would change runtime behavior, layout, animation, parsing, persistence, API behavior, or visual output.

For each:
- Change:
- Why it is not mechanical:
- Safer options:
- Recommendation:

## UPDATED SAFE PATCH SET

Give the final patch plan.

Rules:
- 3–10 commits max.
- Mark each commit as one of:
  - mechanical
  - behavior-preserving but semantic
  - behavior-changing
  - owner decision required
- Include verification for each commit.
- Do not include separate follow-ups in this patch set.

Format:

1. Commit:
   - Classification:
   - Files:
   - Change:
   - Verification:
   - Risk:

## OWNER DECISIONS

List only decisions the owner must make before implementation.

For each:
- Decision:
- Options:
- Recommendation:
- Consequence of choosing wrong:

## SEPARATE FOLLOW-UPS

Useful work that should not be part of this cleanup pass.

For each:
- Follow-up:
- Why separate:
- Suggested trigger:

## FINAL CALL

State:

- Safe to implement now:
- Needs owner decision:
- Skip/defer:
