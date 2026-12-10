---
name: audit-file
description: Three-pass read-only single-file tech-debt audit: (1) local isolated review, (2) app-connection correlation against callers/contracts/tests/layout, and (3) verification of unverified questions into a final safe patch set and owner decisions. Use when the user asks to audit one source file locally, run a connection/app-context audit pass, or resolve unverified single-file audit items.
argument-hint: "<file-path> [local|connections|resolve]"
---

# Audit File

Read-only three-pass audit of **one** source file: `$ARGUMENTS`.
Never edit files, run builds, or run tests in any pass. If multiple files are supplied, review only the first target and state that extra files were ignored.

Load [references/output-templates.md](references/output-templates.md) for the exact required output structure of the requested pass.

## Pick the pass

- **`local` (Pass 1 — default if no prior local audit exists in this conversation):** Review ONLY the target file in isolation.
- **`connections` (Pass 2 — after Pass 1, or when asked for a connection/app-context audit):** Correlate findings against real inbound callers, outbound dependencies, contracts, tests, and layout.
- **`resolve` (Pass 3 — after Pass 2, or when asked to verify patch safety / resolve UNVERIFIED items):** Turn every unresolved question into a verified decision, owner decision, or deferral, and emit the final safe patch set.

---

## Pass 1: Local (Isolated)

Read **only** the target file. Do not inspect callers, neighboring files, tests, routes, package files, app architecture, repo-wide usage, git history, or external docs.

**Look for:** garbage or unthoughtful code, inefficient/duplicated/overly clever logic, brittle conditionals, comprehension-harming naming, dead or likely-dead code, overloaded functions, missing edge cases, avoidable async/state bugs, weak error handling, and small local improvements.

**Constraints:**
- Stay strictly local. No giant refactors, redesigns, speculative architecture advice, or style nitpicks that do not reduce bugs or maintenance cost.
- Prefer surgical fixes: rename, delete, extract tiny helper, tighten guard, simplify branch, remove duplication, improve error path, reduce hidden state. Do not generate replacement code unless the fix is tiny.
- Do not recommend moving responsibilities elsewhere unless this file alone proves the boundary violation. Do not assume missing context makes code wrong.
- Be aggressive about local debt, conservative about behavior changes.
- Evidence: concrete function/class/component names and `path:line` (never invent line numbers); mark anything needing external context `UNVERIFIED`. Top findings only; do not pad.

**Severity:** `P0` bug/likely runtime failure · `P1` high maintenance/correctness risk · `P2` inefficient/duplicated/brittle/confusing · `P3` polish (sparingly).

Emit the **Pass 1** template from `references/output-templates.md` (`VERDICT`, `FUNCTION-LEVEL REVIEW`, `TECH-DEBT HITS`, `DELETE / MERGE / KEEP`, `MICRO-REFACTOR PLAN` 3–8 commits, `QUESTIONS / UNVERIFIED`).

---

## Pass 2: Connections (App Context)

Use the prior Pass 1 output if present; otherwise inspect app context anyway and mark `FINDING RECONCILIATION` as `LIMITED`. Do not dispatch subagents in this pass.

**Inspect only direct connections:** inbound callers, outbound dependencies, imported types/helpers, routes/events/API contracts, shared state, async/lifecycle interactions, tests directly covering this file, config/feature flags affecting it, and UI rendering/data-flow/layout contracts.

**Search discipline:**
- Grep for the target type/function/component/init name and exported public symbols.
- Read direct callers, direct dependencies, and direct tests only. If >~12 files look relevant, sample the highest-signal files and mark coverage `PARTIAL`.
- **Critical rule:** Context can confirm debt OR prove ugly code is load-bearing. Separate real defects from false positives.
- **Evidence rule:** Every confirmed claim needs `path:line`. If answerable by reading 1–3 directly referenced files, verify it now — reserve `UNVERIFIED` for items needing broader search or execution.
- **Geometry/layout rule:** Treat visual constants, padding, frame sizes, z-order, clip shapes, masks, opacity curves, animation timings, and lifecycle ordering as contracts until proven otherwise. Check every dependent sibling/parent/caller before recommending changes; prefer naming constants over altering values; call out load-bearing numbers directly.

**Do not:** edit files, propose giant refactors or module rewrites, review unrelated modules, invent architecture, or repeat Pass 1 unless context changes the verdict.

Emit the **Pass 2** template from `references/output-templates.md` (`VERDICT`, `CONTEXT MAP`, `FINDING RECONCILIATION`, `CROSS-FILE RISKS`, `LOAD-BEARING UGLINESS`, `BEHAVIOR-CHANGE WARNINGS`, `SAFE PATCH SET` 3–8 commits, `UNVERIFIED FOR STEP 3`, `FINAL PRIORITY ORDER`).

---

## Pass 3: Resolve Unverified

Focus only on items from prior passes marked `UNVERIFIED`, owner decision required, behavior-change warning, dependent on external context, possible false positive, possible load-bearing ugliness, or unchecked constant/contract.

**Process:**
1. **Extract** every unresolved question from prior passes.
2. **Classify** each as:
   - `VERIFY NOW` — answerable by reading 1–3 directly referenced files.
   - `AGENT WORTHY` — independent question materially changing patch safety/priority that requires broader repo search across several paths.
   - `OWNER DECISION` — verified facts still leave a product/design choice.
   - `DEFER` — outside this bounded scope.
3. **Resolve cheap facts inline first.** Never dispatch a subagent for direct constants, direct callers, or single-file lookups.
4. **Dispatch read-only research/Explore subagents only when justified:** max 4 agents unless the user asks for more, 1 question per agent. Instruct each to return only: finding, `path:line` evidence, implication for the patch plan, remaining uncertainty (no edits, no general review, no large code pastes).
5. **Synthesize** without pasting raw agent logs.

Emit the **Pass 3** template from `references/output-templates.md` (`RESOLVED VERIFICATION`, `BEHAVIOR-CHANGE WARNINGS`, `UPDATED SAFE PATCH SET` 3–10 commits classified as `mechanical` / `behavior-preserving but semantic` / `behavior-changing` / `owner decision required`, `OWNER DECISIONS`, `SEPARATE FOLLOW-UPS`, `FINAL CALL`).
