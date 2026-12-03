---
name: compact-session
description: Compact a live coding session so work continues at the exact interrupted operation. Use before context fills, when asked to compact the session, or to continue from a compact-session checkpoint in Claude Code, Codex, or Antigravity.
---

# Compact session

Work in the conversation that holds the task. Distill its active state into one short Markdown record, save it, then use the host's context compaction. The record is also sufficient input for a different agent with the same working tree. If the request supplies a checkpoint to **resume**, go straight to [Continue](#continue).

## Find the cut

Read the latest user steering against the original objective, earlier standing instructions and any previous checkpoint for **this** task. Update that state from the turns since. Keep still-binding constraints even if they were given once, near the beginning. Use exact user wording where a qualifier changes permission or success. If earlier turns are unavailable, use the prior record or a task-specific artifact and identify any consequential gap.

Locate the last operation with an observed result and the first operation without one. Check the specific workspace evidence that distinguishes them. Ground staged, unstaged and untracked claims in actual Git output. Attribute edits only when the conversation or another source establishes ownership. For a dispatched command, worker or external job, recover its handle, last observed output and a way to check it from the receiving host. A submitted command with no result is still pending.

## Write the working context

Use the following Markdown headings. A straightforward interruption may take six lines. Give more space to parallel work or a decision that would be expensive to reconstruct. Omit the chronology, bulk output and code that can be reopened by path and symbol.

- **`## Now`** — State the user's intended outcome and the exact operation in flight. Name the file and symbol, job, or external target. Draw the boundary between what landed and what was only attempted. Give the smallest decisive receipt, such as the test selector plus its actual error, status, or a path to inspect. Mark a suspected cause as a hypothesis.
- **`## Next`** — Give **one first move** a continuing agent can take. Specify the working directory, command or edit target, the observable result to look for, and what that result decides. Put dependent follow-through after it. If blocked, name the exact event, who controls it, the known way to detect it and the first action once it arrives. Mark an unknown notification channel or pending command outcome as unknown. If another lane can advance now, lead with that action. If the task is finished, say so here and give the completion evidence.
- **`## Keep`** — Use one line per standing fact: `- [stable-key] fact`. Keep live user constraints, decisions or invariants, someone else's dirty work, parallel lanes or dead ends with evidence. Give each fact its own durable key, for example `[review-index]` or `[dead-end-retry]`. Omit the section when empty.
- **`## Finish`** — State the observable acceptance condition and the checks still owed. Distinguish a passing focused test from a suite run, deployment, device test or owner sign-off when the task calls for those.

Read the record once as if it were all you had. Can you take the first move without guessing a target, repeating a pending side effect, undoing someone else's change, or treating an unrun check as green? Repair the missing fact. Keep credentials and sensitive payloads out of the record.

## Save and compact

From the **task's working directory**, pass the Markdown on literal stdin to the helper below. Resolve `SKILL_DIR` from this SKILL.md and substitute real values. Pass `--watch` for each file whose state matters to the next move. Paths are relative to the Git root, or to the working directory outside Git. Omit this option for a non-file task.

```sh
python3 "$SKILL_DIR/scripts/save.py" csv-import --watch src/importer.py --watch tests/test_importer.py <<'RECORD'
…the complete record, beginning with ## Now…
RECORD
```

The helper publishes `state.md`. Its sibling `changes.json` preserves scoped Git evidence, including staged versus working-tree hunk ranges. Bulk diffs stay out of the model's next context. On **repeat compaction**, read the exact prior record and add `--prior <old-state.md>`. Rewrite Now/Next/Finish from current evidence. Omitted Keep facts transfer verbatim, including early decisions and failed approaches. To retire or replace one, pass `--resolve <key>` only after the user or new evidence supersedes it. Previous watched paths carry forward unless you supply a new watch list. Each published record stands alone. If project hooks supplied a host-scoped session ID, pass it with `--session-id`.

If the prior cut was handwritten or edited, carry its live facts into the new record explicitly. If the user supplied a destination, use it. With file tools but no Python, write and read back the same record at a fresh workspace-local path. Include cwd, branch and HEAD where applicable. With no writes or an inline-only request, emit the **full record** for copying before compaction. Another workspace needs access to the record and the corresponding uncommitted work.

Return **Now**, **Next**, and the exact checkpoint path, then finish the compaction step for this host using [the host commands](references/hosts.md). Use an exposed current-chat compaction control if available and callable. Otherwise give the exact input for the current chat. A successful file write establishes that the checkpoint is ready. Only report that the context window was compacted if the host confirmed it. Leave execution parked at the cut until continuation.

## Continue

Read the specified record first. For a record with companion `meta.json` and `changes.json`, use the session-start hook's fresh check for this exact record, or run `python3 "$SKILL_DIR/scripts/validate_state.py" --check-resume "<state.md>"` from the receiving checkout. Exit 0 means the scoped evidence checked out. Exit 1 names drift to reconcile. Exit 2 means validation was unavailable or the record changed. For standalone Markdown, inspect its cited evidence directly. For live jobs verify current status separately. Old terminal IDs can be host-local. If the work advanced, take the first still-open action. Otherwise execute **Next**, observe the result and carry on toward **Finish** under the current user's instructions. Respect a recorded wait or completion state.

At Finish, report the observed result and any outstanding owner or external action. Retain the checkpoint. Carry staging, commits or cleanup into the response only when the user's current task calls for them.

For optional project-level automation, see [harness hooks](references/harness-hooks.md). The [design notes](references/design.md) document the research behind capture and resume.
