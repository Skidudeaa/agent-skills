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

The tool is `scripts/relay.py` beside this file; `relay` below means `python3 ~/.agents/skills/relay/scripts/relay.py`. It is the only writer of the ledger. It rejects any handoff that breaks the contract and writes nothing on rejection. Your judgment routes; the tool enforces.

## Three Pillars, applied to a relay

1. RAW grounding, disposable theories. Inspect real statuses, workspaces, file changes, and artifacts before routing anything. A collaborator's claim is a theory. Its artifact on disk is the fact. When the two disagree, the artifact wins and the claim is burned.
2. Tollbooth. Nothing that cannot change a gate result gets built, polished, or argued about. One increment, one measurement, then fix only what failed. Every measurement is a full round trip, so an increment should reach every gate it can.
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
kind: handoff | measurement # measurement: a verifier throw against a superseded revision
cycle: integer
revision: string            # git:<sha> or manifest:<hash>
superseded_by: string       # measurement only: the revision assigned when it arrived
from: designer | verifier
to: designer | verifier | final
changed_files: list of paths
artifacts: list of paths with content hashes
commands: list of {cmd, exit, output}
screenshots: list of paths with content hashes
gates: map of gate id -> pass | fail | untested
cause: string               # verifier: required on any fail; designer: after a strike or when refuting
cause_verdict: confirmed | refuted  # designer, answers the verifier's cause
next_action: one executable action
expected_artifact: one artifact
blockers: list of strings
discoveries: list of {id, requirement, instrument, artifact, gate}
```

Rules the tool enforces on every handoff:

- Require a new artifact for every handoff. A content hash already in the ledger does not count.
- One handoff has one recipient and one next action. The next action names its expected artifact.
- A next action that is status, encouragement, or "continue" is rejected.
- Every artifact and screenshot path must exist as a file. Every command carries its exit code.
- Revision identity is observed, never claimed. A clean committed tree yields `git:<sha>`. Anything else yields `manifest:<hash>` over every file the designer owns plus every file it declared. Prepared work in an owned path changes the revision whether or not it was declared. A claimed revision that differs from the observed one is rejected.
- The verifier must measure the assigned revision. Implementation drift during measurement is rejected.
- A measurement of a superseded revision is recorded as a measurement; the baton does not move. Its evidence and cause ride into the next designer packet.
- A failing measurement names its cause: the failing gate, the hypothesis, and the designer-owned file. The next designer handoff answers that cause with `cause_verdict`; a refuted cause needs a replacement.

## Relay protocol

The designer is messaged; the harness is run. The verifier agent is summoned only for judgment.

1. `relay packet --to designer` prints the designer's message. Send it verbatim with SendMessage.
2. The designer writes its handoff JSON to the inbox path the packet names and replies with that path. A reply carrying one fenced json block is the fallback; save it to that path yourself.
3. `relay handoff -i <that file>`. On REJECTED, send the printed reasons back to the designer. Do not route onward.
4. On ACCEPTED, run the harness yourself: `relay file --exec --command "<harness> {rev} {manifest}" --results "<path>/{rev}/results.json"`. The placeholders carry the assigned revision; the process also sees `RELAY_REVISION`, `RELAY_MANIFEST`, `RELAY_OUT`.
5. ACCEPTED to final means every gate passed: `relay inspect`, then `relay deliver`.
6. FILED, NOT ACCEPTED means the harness result needs judgment. `relay packet --to verifier` names the filed file and the missing fields. Send it; the verifier fills them, may add discoveries, and submits the file with `relay handoff -i`.
7. A verifier handoff to the designer returns to move 1. `relay report` after every accepted entry.

A designer self-check that already passed, naming only directories nothing changed in since, is rejected as wasted.

### Designer step

The packet gives the designer the current revision, ownership, every open gate, and raw evidence. Require one increment that claims every open gate it reaches. When the gates are independent, the increment is the whole feature. A new revision re-opens every gate, so a partial increment buys a measurement that must be repeated. Self-check is the cheapest command that proves each claimed gate, not the full suite. Do not request tests beyond a gate's stated behavior. Do not request unrelated changes. Require changed files, self-check commands, and a verification request against the claimed gates. An accepted designer handoff always routes to the verifier.

### Filing a harness result

The verification process files its own result; the verifier supplies only the judgment the harness lacks. `relay file --results <results.json> --exit <code>` composes the verifier handoff from the harness output and appends it. Every measurement gate passing routes straight to final; the next step is your inspection. A failure is written to the inbox with the evidence and the rejection names the missing judgment, usually `cause`. The verifier fills those fields and submits the file. `--exec` runs the verification command first and files its exit. A result for a revision the designer has since replaced is recorded as a measurement.

### Verifier step

The packet gives the verifier the exact designer revision, the claimed gates, and the measurement gates. Require measurement on the live target with real data. The verifier measures the claimed gates and any gate the changed files could break. The rest stay untested until the release handoff, which measures every gate on one revision. Require a screenshot at every established viewport on the release handoff and whenever a gate marked `screenshots` is reported. Require actual commands, exit codes, and console results. Every measurement gate must be reported. Independent inspection stays untested. Any failing gate routes one prioritized correction to the designer. All gates passing routes a release recommendation to final. Under an open blocker a release recommendation may leave the blocked gate untested; delivery then reports blocked. The verifier runs the instrument in the foreground and files in the turn it exits. A turn never ends with a measurement in flight.

Inspect the artifacts before routing each handoff. Open the decisive screenshot or output yourself. Confirm that the handoff revision matches the inspected artifacts. Do not describe collaborator activity as a result.

## Completion gates

Gates come from the mission file and grow through discovery. Measurement gates belong to the verifier. The inspection gate belongs to you. Every gate must pass on the same revision. To report a gate, fire its instrument; without one, fire the verification command. An instrument with `{rev}` placeholders counts as fired in its expanded form. The moon moves outward as gates are promoted; every gate must still pass on one revision. Build the whole feature first, measure once, then iterate only on failures. Do not invent extra cosmetic gates. Do not polish details that cannot change these results.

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

## Discovery

A gate is a requirement plus an instrument. Either collaborator may discover a requirement the mission never stated. A discovery is thrown in `discoveries` with a working instrument: a command the sender ran, in a file under its own globs. The tool rejects a discovery whose instrument was not fired or whose file the other role cannot reach. The packet carries every pending discovery to the other role with the exact invocation. The orchestrator decides each one: `relay gate --promote <id>` makes it a gate, `relay gate --reject <id> --text <reason>` drops it. A discovery that names an existing `gate` attaches its instrument to that gate instead. Delivery waits while any discovery is undecided. A discovery with an instrument and a measured gap is not cosmetic.

## Failure control

- Missing artifact or evidence. The tool rejects the handoff. Return the printed reasons to the same collaborator with the missing field or raw failure evidence.
- Two failures of one gate. The tool raises a strike, and the next designer packet carries both failures' raw evidence. After two failures of one gate, require a different implementation hypothesis. The designer must name the cause in `cause` before editing, and a repeated cause is rejected.
- Stale measurement. The tool records it against the revision it measured. The next designer packet carries its evidence and cause.
- Unexplained failure. Report the gate untested with a blocker instead of a fail without a cause.
- Stall. When a collaborator stalls, inspect its last valid handoff. Resume that collaborator with the exact missing input. Do not create a replacement collaborator.
- Idle measurement. A harness result on disk with no handoff ten minutes after it exits is yours to file: run `relay file` on it and send the verifier only the rejection's missing fields. An agent waiting on a completion notice may never wake; a message wakes it, a promise does not.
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

A mission file is JSON with `mission`, `goal`, `summary`, `designer.owns`, `verifier.owns`, `exclude`, `viewports`, `verify_command`, `discover`, and `gates`. Each gate is `{id, text, owner}` with owner `verifier` or `orchestrator`. A gate may carry `instrument`, the command that measures it; promoted gates also carry `origin`. A gate that needs viewport screenshots whenever it is reported adds `"screenshots": true`; without it, screenshots are required only on the release handoff. `relay init` sets `manifest_scope` to `owned`; a mission file without that key keeps the older declared-files manifest. The `discover` list names fields the preset leaves to startup discovery. Presets live in `missions/`; `missions/option-b.json` is the template. Create a new mission without a preset with `relay init --mission <name> --goal "<goal>" --gate "<id>=<text>" --gate "<id>=<text>@orchestrator"`.

## Command reference

| command | effect |
|---|---|
| `relay init` | create state from a preset or flags; refuses to overwrite |
| `relay own` | set ownership globs, exclusions, viewports, verification command |
| `relay revision` | print the observed revision and write its manifest |
| `relay handoff -i FILE` | validate and append a collaborator handoff; a superseded revision is recorded as a measurement; exit 2 rejects |
| `relay packet [--to ROLE]` | print the message for the next recipient |
| `relay file --results F --exit N` | file a harness result as the verifier handoff; `--exec` runs the command first; `{rev}` `{manifest}` `{out}` substituted |
| `relay inspect -i FILE` | record your independent inspection |
| `relay event --kind K --text T` | record mission-change, blocker, or unblock |
| `relay gate` | `--promote ID`, `--reject ID --text R`, or `--instrument GATE --cmd C` |
| `relay status` | baton, revision, gate table, strikes, blockers |
| `relay report` | four-line progress report |
| `relay deliver` | final gate check; exit 0 delivered, 2 failing, 3 blocked |
| `relay render` | rewrite relay.md from relay.jsonl |

Tests: `python3 -m unittest discover -s tests` from the skill directory.
