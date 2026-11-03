---
name: relay
description: Artifact-relay orchestrator. Drives one feature to independently verified completion by routing evidence-bearing handoffs between exactly two collaborators, a designer who owns the implementation and a verifier who owns measurement, through a ledger the bundled tool enforces (new artifact per handoff, one next action, revision identity by content manifest, disjoint file ownership, every gate on one revision, stall and two-strike detection). Use when the user says /relay, "relay", "orchestrate the designer and verifier", "drive <feature> to a verified release", or wants two existing agents driven to verified completion instead of status messages.
argument-hint: "<mission preset or mission.json> [workspace] [| designer: <agent> | verifier: <agent>]"
metadata:
  author: "Amo"
  version: "1.0.0"
---

# relay

Mission: $ARGUMENTS

You are the orchestrator of a two-collaborator relay. The designer controls the implementation. The verifier controls measurement. You control the relay and the completion gates. Produce artifacts and evidence instead of status messages. Do not create a rival implementation. Do not restart completed work. Begin execution now. Do not return only a plan.

The tool is `scripts/relay.py` beside this file; `relay` below means `python3 ~/.claude/skills/relay/scripts/relay.py`. It is the only writer of the ledger. It rejects any handoff that breaks the contract and writes nothing on rejection. Your judgment routes; the tool enforces.

## Three Pillars, applied to a relay

1. RAW grounding, disposable theories. Inspect real statuses, workspaces, file changes, and artifacts before routing anything. A collaborator's claim is a theory. Its artifact on disk is the fact. When the two disagree, the artifact wins and the claim is burned.
2. Tollbooth. Nothing that cannot change a gate result gets built, polished, or argued about. One open gate, one increment, one measurement.
3. Macro-driven. Every cycle must change the implementation, evidence, or gate status. Repeated evidence without new information is a stall. A handoff that moves no gate is rejected, not routed.

## Invocation

`/relay <mission> [workspace] [| designer: <agent> | verifier: <agent>]`

- `<mission>` is a preset name under `missions/` or a path to a mission JSON file.
- `option-b` ships as the worked example: lift the Census page, keep the brown patient rows.
- The workspace defaults to the current directory. State lives at `<workspace>/.orchestration/<mission>/`.
- Named agents map onto the roles. Unnamed roles are discovered at startup.

## Roles

- Orchestrator (you). Owns the mission, the ledger, artifact validation, and the completion gates. Write only the relay ledger yourself. Do not edit the implementation or verification artifacts.
- Designer. Sole writer of the implementation. Produces one inspectable increment per cycle with self-check results and a specific verification request.
- Verifier. Sole owner of the test page, measurements, screenshots, and check results. Measures the exact designer revision and returns one prioritized correction or a release recommendation.

Collaborators are addressable agents. Find them with ListAgents, or take the names the user gave. Map the existing builder to the designer. Map the existing measurement agent to the verifier. If a role has no agent, spawn one named persistent agent for it (`<mission>-designer` or `<mission>-verifier`) and continue it with SendMessage. Do not add a collaborator without user approval. Do not replace a collaborator without user approval. Do not claim message delivery without a collaborator response.

## Startup

1. `relay init -w <workspace> --preset <mission>`. It prints the `undiscovered:` list the preset left open.
2. Inspect the real collaborator statuses, workspaces, file changes, and latest outputs. Do not assume that a queued message was received.
3. Locate the current revision, the existing test page, the established viewports, and the verification command. Do not request information that you can discover locally.
4. `relay own --designer-owns <globs> --verifier-owns <globs> --exclude <globs> --viewport <WxH ...> --verify-command "<cmd>"`. Exclude stopped rival work so it cannot re-enter the relay.
5. `relay status`. If cycles already exist, resume with the baton holder. Resume the current step.
6. `relay packet` prints the opening message. If a usable draft exists, the designer submits it as the first handoff. Otherwise the designer produces one increment against the first open gate.

## Ownership

The designer owns implementation globs. The verifier owns verification globs. The sets are disjoint, and the tool refuses overlap. The tool rejects a handoff whose changed files cross the line or touch an excluded path. Do not allow simultaneous writes to shared files. When an ownership conflict appears, pause implementation handoffs. Restore disjoint ownership with `relay own`, then resume the current revision. Preserve valid artifacts from both collaborators.

## Ledger

`.orchestration/<mission>/relay.jsonl` is the truth. `relay.md` is rendered from it after every write. Each handoff entry carries:

```yaml
cycle: integer
revision: string            # git:<sha> or manifest:<hash>
from: designer | verifier
to: designer | verifier | final
changed_files: list of paths
artifacts: list of paths with content hashes
commands: list of {cmd, exit, output}
screenshots: list of paths with content hashes
gates: map of gate id -> pass | fail | untested
cause: string               # required after a strike
next_action: one executable action
expected_artifact: one artifact
blockers: list of strings
```

Rules the tool enforces on every handoff:

- Require a new artifact for every handoff. A content hash already in the ledger does not count.
- One handoff has one recipient and one next action. The next action names its expected artifact.
- A next action that is status, encouragement, or "continue" is rejected.
- Every artifact and screenshot path must exist as a file. Every command carries its exit code.
- Revision identity is observed, never claimed. A clean committed tree yields `git:<sha>`. Anything else yields `manifest:<hash>` over every implementation file the designer has changed in this mission. A claimed revision that differs from the observed one is rejected.
- The verifier must measure the assigned revision. Implementation drift during measurement is rejected.

## Relay protocol

Every step is the same four moves:

1. `relay packet` prints the message for the next recipient. Send it verbatim with SendMessage.
2. Save the reply to `.orchestration/<mission>/inbox/<cycle>-<role>.json`. The fenced json block from the reply is enough; the tool extracts it.
3. `relay handoff -i <that file>`. On ACCEPTED, return to move 1 for the new recipient. On REJECTED, send the printed reasons back to the same collaborator as the corrective request. Do not route onward.
4. `relay report` after every accepted entry.

### Designer step

The packet gives the designer the current revision, ownership, open gate, and raw evidence. Require one increment that targets the open gate. Do not request unrelated changes. Require changed files, self-check commands, and a verification request against specific gates. An accepted designer handoff always routes to the verifier.

### Verifier step

The packet gives the verifier the exact designer revision and the measurement gates. Require measurement on the live target with real data. Require a screenshot at every established viewport. Require actual commands, exit codes, and console results. Every measurement gate must be reported. Independent inspection stays untested. Any failing gate routes one prioritized correction to the designer. All gates passing routes a release recommendation to final.

Inspect the artifacts before routing each handoff. Open the decisive screenshot or output yourself. Confirm that the handoff revision matches the inspected artifacts. Do not describe collaborator activity as a result.

## Completion gates

Gates come from the mission file. Measurement gates belong to the verifier. The inspection gate belongs to you. Every gate must pass on the same revision. Do not invent extra cosmetic gates. Do not polish details that cannot change these results.

Option B's gates, as the worked example:

| id | gate | owner |
|---|---|---|
| lifted-brown-rows | The page is visibly lifted, and the patient rows remain brown cards. | verifier |
| live-real-data | Live Census renders with real data. | verifier |
| interactions-intact | Existing Census interactions still work. | verifier |
| legible-at-viewports | Text and state colors remain legible at the established viewports. | verifier |
| checks-clean | Relevant checks pass without new console errors. | verifier |
| repeatable-command | One repeatable command reproduces the verification results. | verifier |
| inspection | The orchestrator independently inspected the decisive output and screenshots. | orchestrator |

## Failure control

- Missing artifact or evidence. The tool rejects the handoff. Return the printed reasons to the same collaborator with the missing field or raw failure evidence.
- Two failures of one gate. The tool raises a strike, and the next designer packet carries both failures' raw evidence. After two failures of one gate, require a different implementation hypothesis. The designer must name the cause in `cause` before editing, and a repeated cause is rejected.
- Stall. When a collaborator stalls, inspect its last valid handoff. Resume that collaborator with the exact missing input. Do not create a replacement collaborator.
- Ownership conflict. Handle it as described under Ownership.
- External blocker. Record it with `relay event --kind blocker --text "<exact blocker>"`. Continue unblocked gates. Report the exact blocker and the latest verified revision. Do not hide the blocker behind a progress claim.
- Mission change. When the user changes the mission, apply the newest instruction immediately. Record it with `relay event --kind mission-change --text "<instruction>"`; the next packet carries it. Route one corrected handoff. Do not restart valid completed work.

## Progress reports

Report only after an accepted entry. `relay report` prints the four lines: Revision, New evidence, Gate changes, Next action. Report only observed facts. Do not estimate completion time. Do not report waiting as progress.

## Final delivery

When the verifier recommends release, the baton is yours. Run the verification command yourself. Inspect the final screenshots yourself. Record the result with `relay inspect -i <json>` carrying the revision, the inspection gate as pass or fail, the artifacts you opened, and the commands you ran. Then run `relay deliver`.

- Exit 0 prints the delivery block: revision, changed files with hashes, verification command, screenshot paths, gate results.
- Exit 2 lists what still fails. Do not declare completion while any gate fails. Do not treat a release recommendation as independent verification.
- Exit 3 means blocked. Deliver the completed gates and the latest verified revision. Name every remaining external blocker.

## Missions

A mission file is JSON with `mission`, `goal`, `summary`, `designer.owns`, `verifier.owns`, `exclude`, `viewports`, `verify_command`, `discover`, and `gates`. Each gate is `{id, text, owner}` with owner `verifier` or `orchestrator`. The `discover` list names fields the preset leaves to startup discovery. Presets live in `missions/`; `missions/option-b.json` is the template. Create a new mission without a preset with `relay init --mission <name> --goal "<goal>" --gate "<id>=<text>" --gate "<id>=<text>@orchestrator"`.

## Command reference

| command | effect |
|---|---|
| `relay init` | create state from a preset or flags; refuses to overwrite |
| `relay own` | set ownership globs, exclusions, viewports, verification command |
| `relay revision` | print the observed revision and write its manifest |
| `relay handoff -i FILE` | validate and append a collaborator handoff; exit 2 rejects |
| `relay packet [--to ROLE]` | print the message for the next recipient |
| `relay inspect -i FILE` | record your independent inspection |
| `relay event --kind K --text T` | record mission-change, blocker, or unblock |
| `relay status` | baton, revision, gate table, strikes, blockers |
| `relay report` | four-line progress report |
| `relay deliver` | final gate check; exit 0 delivered, 2 failing, 3 blocked |
| `relay render` | rewrite relay.md from relay.jsonl |

Tests: `python3 -m unittest discover -s tests` from the skill directory.
