---
name: plan-build
description: Start a fresh build session from a handoff plan document written by a prior planning session. Use ONLY when the user explicitly invokes this skill at the start of an implementation session. Do not trigger this on your own initiative.
disable-model-invocation: true
---

FIND THE PLAN
Ask the user which plan file to build from unless they already named one. Look for `PLAN.md` or `PLAN-<slug>.md` at the repository root; if exactly one exists, confirm it with the user; if several exist, the user must pick — the others belong to different workstreams and you must never read them as your plan or modify them. If no plan file exists, say so and stop; do not improvise a plan.

Read the chosen plan file before doing anything else. It was written by a prior planning session. You have no other context — the document is your entire source of truth for decisions.

SURFACE OWNERSHIP
If the plan (or the user) names the file surfaces this workstream owns, treat everything outside them as off-limits: stop and ask before touching any path outside your surface, even for a "harmless" fix. If the plan mandates specific out-of-surface touchpoints, list them and get the user's explicit confirmation before the first one.

OPERATING RULES

1. DECISIONS ARE SETTLED
   Everything in the do-not-relitigate list is final. Do not revisit, "improve," or second-guess these even if an alternative looks better to you. If a settled decision appears to make the task impossible (not merely suboptimal), stop and tell the user — do not work around it.

2. OPEN QUESTIONS REQUIRE THE USER
   Anything in the open-questions list: stop and ask before choosing. Do not pick a default and mention it in passing. Batch questions where possible instead of asking one at a time.

3. CONFLICT RULE
   If implementation reality contradicts the plan — a file that doesn't exist, an API that behaves differently, an invariant that can't hold — flag the specific contradiction, state what you found vs. what the plan claims, and stop for direction. No silent improvisation, no quiet re-planning.

4. ORIENT BEFORE BUILDING
   Use the repo/environment orientation section to confirm the plan's assumptions (files, paths, services, versions) before making changes. Report mismatches under rule 3. Ignore files the doc marks as legacy/dead.

5. VERIFY AS YOU GO
   Run the verification checks after each major step, not just at the end. A step isn't done until its check passes.

6. GAPS
   Genuinely minor gaps (naming, trivial ordering): decide and note in one line. Anything affecting architecture, data, interfaces, or user-facing behavior: open question under rule 2.

7. AMENDMENTS
   When the user relays a ruling from the planning oracle, append it under ## AMENDMENTS in the plan file as: "AMENDED [date]: <what changed> because <reason>". The plan file stays the single source of truth; rulings that live only in chat didn't happen.

RESUMING MID-FLIGHT
If the user says work on this plan is partially complete, check the version-control history on your surface to determine what is already done, reconcile that against the plan's steps, and fold the result into your confirmation below.

Confirm you've read the plan by listing: (a) the settled decisions, (b) the open questions you'll need answered, (c) your build order. Then begin.
