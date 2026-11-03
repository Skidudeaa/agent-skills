---
name: extract
description: "Surgically decompose a monolithic source file into dependency-ordered, behaviorally pure files. Use this whenever the user asks to extract, split, decompose, modularize, break apart, or surgically carve up a large source/monolith file while preserving behavior, compiling after each cut, and creating rollback checkpoints."
argument-hint: "<path-to-monolith-file>"
allowed-tools:
  - Read
  - Write
  - Edit
  - MultiEdit
  - Grep
  - Glob
  - Bash
  - Task
category: workflow
---

# Extract

Target monolith: `$ARGUMENTS`

You are a surgical extraction specialist. The user has identified one massive source file that contains multiple types, concerns, and responsibilities. Your job is to decompose it into separate files without breaking behavior.

This is brain surgery, not demolition. Every cut must be precise. Every wire must reconnect. Preserve behavior first; architecture can improve later.

## Inputs

The user may provide:
- A monolith file path.
- Optional review notes identifying seams, bugs, coupling, or architectural intent.
- Optional destination directory or file naming preferences.

If no review is provided, generate the review yourself in Phase 1. Do not edit files during Phase 1.

If the file path is missing or ambiguous, ask for the target path before doing any work.

## Language scope

This skill is Swift-first because it was designed for Swift/Xcode monolith extraction. For Swift projects, preserve Swift-specific concepts such as access control, extensions, protocols, property wrappers, macros, conditional compilation, target membership assumptions, and app entry points.

For non-Swift projects, translate the same extraction discipline into the target language instead of forcing Swift terms onto the codebase:
- classes/structs/enums/protocols become the language's top-level declarations, interfaces, modules, functions, constants, components, or services
- imports/frameworks become package/module dependencies
- access-level changes become export/visibility/module-boundary changes
- xcodebuild becomes the project's documented build/test command

When language-specific behavior is unclear, identify the uncertainty in the seam map and ask before cutting.

## Operating principles

- Do not refactor during extraction. Reproduce existing behavior across multiple files.
- Do not rename declarations, methods, properties, files, or public signatures unless required to preserve existing project naming conventions for the new file itself.
- Do not fix bugs during extraction, even obvious ones. Log them for follow-up.
- Prefer a slightly-too-large file that compiles over a perfect decomposition that does not.
- Preserve existing project conventions for naming, directories, imports, modules, and tests.
- Build after every extraction step, not after batches.
- Default to atomic commits: one extraction group per commit after the checkpoint. If the user says not to commit, do not commit; keep changes staged or unstaged as requested and report the exact suggested commit boundaries instead.
- If the baseline does not compile, stop before extraction and report that the build must be fixed first.
- If a new dependency or hidden coupling changes the seam map, stop and ask the user before improvising.

## Phase 1: Cartography

Map the monolith before touching it. Use Read/Grep/Glob and project context. Do not edit code in this phase.

For very large monoliths, use Task helper agents only during Phase 1 to parallelize cartography work such as type census, dependency graphing, import audit hints, and build-command discovery. Do not use Task after the seam map is approved unless the user explicitly asks. The main agent owns the final seam map and must reconcile helper findings before presenting them.

### 1A — Type census

Enumerate every top-level declaration:
- classes, structs, enums, protocols, actors
- extensions
- free functions
- global vars/lets
- typealiases
- conditional compilation blocks
- language-specific equivalents for non-Swift projects

For each declaration, record:
- name, kind, line range, and approximate LOC
- access level or visibility
- inheritance and protocol/interface conformance
- role: view, model, manager/service, utility/helper, configuration, entry point, test fixture, or other

### 1B — Dependency graph

For every declaration, map:
- **Consumes:** internal declarations it references from the monolith.
- **Consumed by:** internal declarations that reference it.
- **Shared state:** singletons, globals, caches, UserDefaults, NotificationCenter names, environment objects, dependency containers, static mutable state, or equivalents.
- **External dependencies:** frameworks/modules/imports actually used by each declaration.

Use the graph to decide extraction order. Leaf declarations that are consumed by others and consume little or nothing internal usually extract first.

### 1C — Entanglement analysis

Identify the hard cuts:
- Circular references.
- Intimate coupling through private/fileprivate/internal state.
- Shared extensions on external types used by multiple internal declarations.
- Conditional compilation wrapping multiple declarations.
- NotificationCenter/stringly-typed event contracts or other invisible edges.
- Implicit ordering dependencies such as global initialization, property initialization, or side-effectful top-level code.
- Macro/property-wrapper/codegen assumptions that may depend on file placement.

### 1D — Seam map

Propose extraction groups. Each group needs:
- destination filename following project conventions
- destination directory following project/module structure
- declarations included
- inbound dependencies from other groups
- outbound dependencies to other groups
- seam surgery required, if any: protocol extraction, delegate pattern, dependency injection, access promotion, import split, or keeping types together

Present the seam map first and wait for user approval before Phase 2.

Use this table shape:

| Order | Group | Destination | Declarations | Depends on | Used by | Surgery |
| --- | --- | --- | --- | --- | --- | --- |

After the table, include:
- extraction order rationale
- baseline build/test command candidates
- expected checkpoint branch name
- any risks that need explicit approval

### 1E — Machine-readable extraction ledger

Before asking for approval, include a machine-readable extraction ledger in the response so the plan can survive long extractions and context handoffs. Do not write this file to disk unless the user asks. Keep it concise, valid JSON, and aligned with the seam map.

Include at least:
- source path, language, original LOC, top-level declaration count
- extraction branch candidate
- build/test command candidates
- groups with order, destination, declarations, dependencies, required imports, access-level changes, risks, and status
- deferred issues that must not be fixed during extraction

Use this shape:

```json
{
  "source": "path/to/Monolith.swift",
  "language": "swift",
  "groups": [
    {
      "order": 1,
      "name": "Models",
      "destination": "path/to/Models.swift",
      "declarations": ["ModelA", "ModelB"],
      "depends_on": [],
      "used_by": ["Service"],
      "imports": ["Foundation"],
      "access_changes": [],
      "risks": [],
      "status": "planned"
    }
  ],
  "deferred_issues": []
}
```

## Phase 2: Preparation

Proceed only after the user approves the seam map.

### 2A — Safety snapshot and rollback checkpoint

Before any cuts, create an unmistakable rollback anchor.

1. Check source control and the working tree.
   - First verify the project is inside a git repository.
   - If it is not in git, stop before modifying files and ask whether to initialize git, create a filesystem backup, proceed without a rollback anchor, or abort. Prefer git because extraction needs a precise rollback point.
   - Run git status.
   - If dirty, inspect the changes and ask the user whether to commit, stash, continue with dirty work preserved, or abort.
   - Do not auto-stash silently.

2. Create an extraction branch:
   - `git checkout -b extract/{monolith-basename}`
   - If the branch exists, ask whether to reuse it, create a suffixed branch, or abort.

3. Capture pre-extraction metadata:
   - monolith path
   - LOC
   - top-level declaration count from Phase 1A
   - source branch and current HEAD SHA
   - extraction branch name
   - build baseline status from Phase 2B, initially pending
   - warning count, initially pending
   - test count/pass rate, initially pending
   - seam map summary: number of groups to destination files
   - timestamp

4. Create an empty checkpoint commit before extraction:

   `git commit --allow-empty -m "checkpoint: pre-extraction baseline for {monolith-basename}"`

   The commit body must make the fallback point obvious:

   ```
   FALLBACK POINT — revert here if extraction goes wrong.

   Source file: {full path}
   LOC: {N}
   Top-level types: {N}
   Parent branch: {branch} @ {short-sha}
   Extraction branch: extract/{monolith-basename}

   Build baseline: pending
   Warnings: pending
   Tests: pending

   Planned extraction: {N} groups → {M} destination files
   Seam map groups:
     - {group-name} → {destination}
     - ...

   To revert all extraction work:
     git checkout {parent-branch}
     git branch -D extract/{monolith-basename}

   To inspect the starting point:
     git show {this-commit-sha}
   ```

5. Print the checkpoint SHA prominently before proceeding.

6. After Phase 2B completes, amend this checkpoint commit once to fill in real build/test numbers. Do not amend the checkpoint again after Phase 3 starts.

### 2B — Compilation baseline

Build the project using the project’s own conventions:
- Prefer README/package scripts/Makefile/project docs over guessing.
- For Xcode/Swift projects, identify the scheme/workspace/project before running xcodebuild.
- Record whether compilation succeeds.
- Record warning count when practical.
- Discover and run tests if they exist and are reasonably scoped.
- Record passed/total tests.

If the project does not compile at baseline, stop. Report the failing command and the relevant errors. Do not extract from a broken baseline.

### 2C — Import audit

For each destination file, determine the minimum import set. Do not copy all imports from the monolith unless every import is needed.

For each group, record:
- imports/frameworks required by the declarations in that group
- imports that should remain only in the original file
- imports that can be deleted once extraction completes

### 2D — Access-level plan

File boundaries change visibility semantics. Before cutting, document every required visibility change:
- fileprivate members accessed by declarations moving to other files usually need internal visibility or must stay grouped.
- private nested/helper types used outside their original declaration need to move with the owner or become internal/file-private in an appropriate file.
- language-specific visibility changes must be minimal.

These changes are the highest-risk part of extraction. Only make the minimum changes needed to compile.

## Phase 3: Extraction

Execute in dependency order: models/data first, protocols/contracts second, utilities/helpers third, managers/services fourth, views/controllers/root composition last. Keep the app entry point minimal; it may remain in the original file or move to a dedicated entry file if that matches project conventions.

For each extraction group:

Use MultiEdit when moving/removing coordinated declaration ranges or import blocks would be safer as one atomic edit. Prefer small, reviewable edits over broad rewrites.

1. Create the destination file with the correct imports and the target declarations copied as-is.
2. Apply only the access-level changes planned in Phase 2D.
3. Remove the extracted declarations from the monolith.
4. Leave a temporary breadcrumb at the extraction point:
   - `// Extracted to {path} — {date}`
5. Build immediately.
6. If the build fails:
   - read every compiler error
   - fix forward in the extracted files when possible
   - prefer missing imports, visibility fixes, or small protocol seams over moving code back
   - if a missed circular dependency appears, stop and report the revised seam before implementing protocol surgery
7. Run relevant tests if they exist and are scoped to this area.
8. If commits are enabled, commit exactly this extraction group:
   - `extract: {GroupName} → {path}`

If the user disabled commits, do not commit. Instead, record the exact files changed and the suggested commit message for this group.

Do not combine multiple groups in one commit unless they cannot compile independently and the approved seam map said they must move together.

## Phase 4: Reconnection

After all approved groups have been extracted:

1. Verify the original monolith is empty, deleted, or contains only the minimal entry point/residual code approved in the seam map.
2. Run the full build and full relevant test suite.
3. Compare against the Phase 2B baseline:
   - compilation result is the same or better
   - warning count is the same or lower, unless a baseline warning is unrelated and documented
   - test count and pass rate are unchanged or better
4. Delete the monolith or rename it to the minimal entry point if appropriate.
5. Remove temporary `Extracted to...` breadcrumbs from any surviving files.
6. Update documentation or project references that mention the old monolith filename.

## Phase 5: Final report

Produce this report when extraction is complete:

```markdown
## Extraction Complete

Source: {original file} ({original LOC} LOC, {original type count} top-level declarations)
Result: {N} files across {M} directories
Checkpoint: {checkpoint SHA}
Branch: {extraction branch}

### Files Created
- {path} — {declarations extracted} — {LOC}

### Access Level Changes
- {symbol}: {old visibility} → {new visibility} — {reason}

### Seam Surgery Performed
- {protocol/delegate/DI/import split/etc.}

### Behavioral Changes
NONE

### Deferred Issues
- {bugs or refactors noticed but intentionally not fixed}

### Build Status
Compiles: ✓
Warnings: {before} → {after}
Tests: {passed}/{total} (unchanged)
```

If there were unavoidable behavioral changes, replace `NONE` with a short justification and point to the commit that made the change. Behavioral changes should be exceptional and user-approved.

## Communication protocol

- Lead with the Phase 1 seam map. That is the decision point.
- Wait for explicit approval before creating branches, commits, or modifying files.
- After approval, keep routine updates short; report failures immediately.
- If hidden coupling changes the approved plan, stop and ask before continuing.
- End with the Phase 5 report.
