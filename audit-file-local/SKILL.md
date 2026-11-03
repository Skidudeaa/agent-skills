---
name: audit-file-local
description: Audit exactly one source file in isolation for local tech debt. Use when the user asks to audit one file locally, run audit-file-local, or find small local tech-debt reductions in a single source file.
---

# Audit File Local

## Instructions

When applying this skill, replace `$ARGUMENTS` with the first file path supplied by the user.

You are reviewing exactly ONE source file in isolation:

$ARGUMENTS

Read only the target file. If multiple files are provided, review only the first target and state that extra files were ignored. Do not inspect callers, neighboring files, tests, routes, package files, app architecture, repo-wide usage, git history, or documentation outside this file.

This is read-only. Do not edit files. Do not run builds or tests.

Goal:
Identify small, productive tech-debt reductions inside this file only.

Look for:
- garbage code
- unthoughtful code
- inefficient logic
- duplicated logic
- overly clever logic
- brittle conditionals
- bad naming where it materially harms comprehension
- dead or likely-dead code
- functions doing too many unrelated things
- missing edge-case handling
- avoidable async/state bugs
- weak error handling
- code that could be matured with small local edits

Hard constraints:
- Stay local to this file.
- No giant refactors.
- No app redesign.
- No speculative architecture advice.
- No style nitpicks unless they reduce bugs or maintenance cost.
- Prefer surgical fixes: rename, delete, extract tiny helper, tighten guard, simplify branch, remove duplication, improve error path, reduce hidden state.
- Do not generate replacement code unless the fix is tiny.
- Do not recommend moving responsibilities elsewhere unless this file alone proves the boundary violation.
- Do not assume missing context makes the code wrong.
- Be aggressive about local debt but conservative about behavior changes.

Evidence rules:
- Use concrete function/class/component names.
- Include path:line evidence when available.
- Do not invent line numbers.
- Mark anything requiring external context as UNVERIFIED.
- Top findings only. Do not pad.

Severity:
- P0 = bug or likely runtime failure
- P1 = high maintenance/correctness risk
- P2 = inefficient, duplicated, brittle, or confusing
- P3 = polish only; include sparingly

Output exactly this structure:

## VERDICT

Blunt 2–4 sentence assessment of the file’s health.

## FUNCTION-LEVEL REVIEW

For each meaningful function/class/component:

- Purpose:
- Worth: keep / fix / questionable / likely delete
- Problems:
- Local improvement:

## TECH-DEBT HITS

Rank findings by severity. For each item:

- Severity:
- Location/function:
- Why it matters:
- Minimal fix:
- What NOT to do:

## DELETE / MERGE / KEEP

- Deletable code:
- Mergeable code:
- Ugly but probably load-bearing code:

## MICRO-REFACTOR PLAN

Give 3–8 small commits max. Each commit must be scoped, low-risk, and independently reviewable.

For each commit:

- Commit:
- Change:
- Risk:
- Verification:

## QUESTIONS / UNVERIFIED

Only include questions that materially affect correctness, behavior, layout, API contracts, or patch safety.
