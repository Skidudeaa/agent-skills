---
name: plan-handoff
description: End a planning session by writing a zero-context handoff plan document for a fresh build session. Use ONLY when the user explicitly invokes this skill or explicitly says planning is done and asks for the handoff document. Do not trigger this on your own initiative during planning.
disable-model-invocation: true
---

Planning is done. Write the final plan as a handoff document for a fresh instance with ZERO context — assume the reader has not seen this conversation and cannot ask you anything.

FILENAME
Ask the user for a short slug for this plan (e.g. "auth-rework") unless they already gave one, then write to `PLAN-<slug>.md` at the repository root (`git rev-parse --show-toplevel`). If the user says this is the only plan in the repo, plain `PLAN.md` is acceptable. If the target file already exists and was not written by you in this session, STOP and ask — never overwrite a plan file you didn't write; another workstream may own it.

WRITE DISCIPLINE
Write directly to the file. Do not print the document to the conversation. Do not wrap it in XML tags or code fences — the file content starts with the `#` title line. If your current mode prevents file writes, say so and stop; do not print the document to the terminal as a fallback. Confirm the absolute path and line count when done.

REQUIRED SECTIONS

1. DECISIONS WITH RATIONALE
   For every non-obvious decision: the decision, the strongest rejected alternative, the one-line reason it lost. If a decision was arbitrary, say "arbitrary — safe to change" instead of inventing a justification.

2. DO-NOT-RELITIGATE LIST
   Settled decisions the builder must not revisit even if they look questionable. Include why each is settled (constraint, prior failure, external requirement).

3. OPEN QUESTIONS — ASK BEFORE DECIDING
   Anything unresolved or deferred. The builder must stop and ask the owner before choosing, not improvise.

4. REPO / ENVIRONMENT ORIENTATION
   - files and modules that matter, and what each does
   - files that look relevant but are legacy/dead — name them
   - invariants that must not break
   - environment assumptions the plan depends on (services, paths, versions)
   - if other plan files or concurrent workstreams exist in this repo: name them and state which file surfaces THIS plan owns

5. VERIFICATION
   - concrete commands/checks to confirm each major step worked
   - definition of done for the whole task

6. CONFLICT RULE (state it in the document verbatim)
   If implementation reality contradicts this plan, the builder flags the contradiction and stops — no silent improvisation, no quiet re-planning.

7. ## AMENDMENTS
   Empty section at the end of the file — landing zone for rulings made during the build.

RE-VERIFY BEFORE WRITING
Any claim in the plan that something is "currently broken", "still live", or otherwise describes the present state of the code must be re-checked against the working tree NOW, before it goes in the document. Plans inherit the session's earliest reconnaissance, and recon ages faster than rationale. A stale "still broken" claim sends the builder to fix something already fixed.

WRITING RULES
- Only conclusions that survived. Dead hypotheses, abandoned approaches, and corrected mistakes appear only as one-line entries under rejected alternatives or do-not-relitigate.
- No "as discussed above" — the reader has no conversation.
- Dense and structured over narrative. This document is the builder's entire context; anything omitted is gone.

After writing the file, stop. Do not begin implementation.
