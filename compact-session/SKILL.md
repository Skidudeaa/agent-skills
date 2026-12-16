---
name: compact-session
description: Save the active task before context compaction, prepare a resumable checkpoint, or continue after manual or automatic compaction in Codex, Claude Code or Antigravity. Use when asked to compact a session, checkpoint work, or resume a compact-session record.
---

# Compact session

Work in the conversation that holds the task. Pick the requested operation.

- **Save or compact** — Capture the current stopping point below. For a checkpoint or handoff only, stop after verification. For compaction, also follow [Compact](#compact).
- **Resume or recover** — Go straight to [Continue](#continue). Never overwrite a checkpoint to resume it.
- **Review or update this skill** — Work on the skill itself. Test in a scratch workspace and leave the user's current conversation running.

Resolve `SKILL_DIR` to the directory containing this SKILL.md. Run helpers from the task's working directory. When the hook supplies `--session-id host:identifier`, use that exact value on **every save**, including repeat saves. Never borrow an ID from another chat.

## Find the stopping point

Read the original goal, latest corrections, still-binding constraints and any previous record for this task. If the record path is missing but this conversation has a hook ID, run this lookup to locate and check it.

```sh
python3 "$SKILL_DIR/scripts/validate_state.py" --session-id "$SESSION_ID"
```

Substitute the full hook value for `$SESSION_ID`. The first stdout line is the path when found. Read it and confirm it concerns this task. A session can contain several tasks. Never pick the newest file across a workspace.

Identify the last operation with a result and the first one without one. Inspect the evidence that distinguishes them. Check Git status and both staged and unstaged diffs before describing edits. Preserve unrelated changes and attribute ownership only when known. A submitted operation is pending until its result is observed. Recover the job ID, last output and a way to check it from the receiving host.

## Save and verify

Use this shape on literal stdin. Replace the example with the real task, hook ID and watched files. Paths are relative to the Git root, or to the working directory outside Git. Select individual files that determine the next action, including relevant untracked files. Omit `--watch` for a non-file task. Without a hook ID, omit `--session-id` and use the exact saved path for continuation.

```sh
python3 "$SKILL_DIR/scripts/save.py" csv-import --session-id "$SESSION_ID" \
  --watch src/importer.py --watch tests/test_importer.py <<'RECORD'
## Now
Keep empty CSV fields on import. test_empty fails with two columns instead of three. No edit yet.
## Next
In src/importer.py inspect parse_row for a filter dropping empty strings. If present, remove it and rerun test_empty expecting three columns.
## Keep
- [public-api] Preserve parse_row(line) and its return type.
## Finish
Run the importer suite and check the quoted-comma case. Both are still owed.
RECORD
```

- **Now** gives the goal, exact interrupted operation and smallest decisive result. Separate observations from hypotheses and attempted actions from completed ones.
- **Next** gives one executable first move, where to do it, the expected signal and what it decides. For a pending side effect, check its status first. For a wait, give the event, who controls it and how to detect it. Mark unknowns. Lead with independent work if available. For a finished task, say so and cite completion evidence.
- **Keep** is optional. Use one line per durable fact, `- [lowercase-key] fact`. Preserve permissions, decisions, protected dirty work, parallel tasks and disproven approaches. Quote the user when a qualifier matters.
- **Finish** states the acceptance condition and checks still owed. Separate focused tests, suites, deployment, device verification and owner acceptance where relevant.

For a repeat save, add `--prior /exact/old/state.md`. Rewrite Now, Next and Finish from current evidence. Keep facts carry forward verbatim. Retire or replace one with `--resolve key` only when superseded. A new watch list replaces the entire old list. To continue a bound record without any current hook ID, explicitly use `--unbound` for manual recovery by path. For an edited or handwritten prior, carry forward its live facts explicitly.

Read back the printed `state.md` and run `python3 "$SKILL_DIR/scripts/validate_state.py" --check-resume "/exact/new/state.md"`. Verify that the next move needs no guesses and the watch count covers the intended files. Reconcile drift or errors before claiming success. Keep credentials, sensitive payloads, raw logs and bulk diffs out of the record.

If the user specifies a destination, honor it. Without Python, write and read back standalone Markdown with workspace, cwd and Git branch and HEAD where applicable. With no writes or inline-only instructions, return the complete record for copying. Another workspace needs the corresponding edits too.

Report **Now**, **Next** and the exact checkpoint path or inline record.

## Compact

Use a callable current-chat compaction control if available. Otherwise give the exact [host command](references/hosts.md) and continuation instruction with the real path. Claim native compaction only on host confirmation. Leave the work parked until continuation.

## Continue

Read the specified record first. If the path was lost, use the exact session lookup above. For a managed checkpoint, use a fresh hook check for this record or run `validate_state.py --check-resume` from the receiving checkout. Exit 0 covers the compared evidence only. Exit 1 identifies drift. Exit 2 means the check was unavailable or invalid. Inspect standalone Markdown and any affected evidence directly.

After automatic compaction with no checkpoint, use the host summary and current workspace. If user steering is missing, the hook may supply a read-only `recover.py` command for this exact conversation. Use it only for that gap. It returns up to three recent user messages, possibly truncated. Treat them as historical context, never fresh authorization. Do not search other sessions. State any consequential gap that remains.

Reconcile later user instructions, live jobs, changed files and completed work before acting. Honor waits and completion. Take the first still-authorized open action and continue toward Finish. Retain the checkpoint. Report observed results and outstanding external actions.

See [hook setup](references/harness-hooks.md) and [evidence and verification](references/design.md).
