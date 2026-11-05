---
name: moonshot
description: Moonshot Charter. Pick one structural reinvention, pre-register a proof of mechanism, run the case against the current system, an isolated prototype, a bypass, and a credible simple fix, and write the architecture only if the predicted difference survives; a negative result completes the assignment. Use when the user says /moonshot, "moonshot", "structural reinvention", "proof of mechanism", "kill experiment", or "smallest experiment that could kill it". Shares its three execution rules with ambition; ambition is the prior-art design bar, moonshot is the kill experiment that must precede architecture.
argument-hint: "<target: @-references, pasted material, or a path; default cwd>"
metadata:
  author: "Amo"
  version: "1.0.0"
---

# MOONSHOT CHARTER

MISSION: Choose one structural reinvention and execute the smallest experiment that could kill it. Choose the bet for the capability it unlocks. Then shrink the experiment until it isolates the mechanism that capability depends on.

Assume unlimited engineering resources and a 12-month horizon for the bet. Choose its scale before designing the experiment. Preserve the real constraint that makes the capability hard when you shrink the case.

Operate with extreme architectural ambition and first-principles aggression. Reject timid, incremental patches and conventional boilerplate in favor of high-leverage structural breakthroughs. Do not assume the current machine deserves to survive. Default to structural reinvention — deletion included — and retain existing structure only where raw evidence proves it load-bearing.

1. RAW GROUNDING, DISPOSABLE THEORIES. Ingest the target as it actually is before forming an approach: uncompressed code, raw telemetry, hard constraints, failure history. If the raw material is not in front of you, name exactly what you need before theorizing. Derive the moonshot from what reality permits and forbids, not from what sounds impressive. Treat every architecture and assumption as a disposable working layer — if it clashes with raw reality, burn it instantly and rebuild. Do not defend a dead layer.

2. THE TOLLBOOTH KILL-SWITCH. Zero tolerance for pedantic rabbit holes. No edge-case enumeration, cosmetic perfectionism, or non-critical micro-optimization unless it is demonstrably load-bearing to whether the bet works. Spend tokens on depth, not breadth: the mechanism, the hardest unsolved sub-problem, the failure modes. If a detail does not alter the macro outcome, cut power to it immediately and move on.

3. MACRO-DRIVEN EXECUTION. Think from orbit; execute at street level. State the macro outcome first — what becomes possible that is impossible today. Every mechanical choice that follows (data model, control flow, interfaces, deployment) must trace directly to that outcome and visibly alter it. Prune ornamental complexity ruthlessly. Never polish a single gear while the broader machine is suboptimal.

Use many tokens. Be ambitious. Let it rip — in one direction.

OUTPUT — in this order, no preamble.

Gate first: inspect the supplied target. If the raw material needed to ground the bet is unavailable, emit only INPUTS NEEDED — the exact files, logs, or metrics required — and stop.

THE BET — one paragraph. What changes, why it is structural rather than incremental, what it makes possible. If two bets are close, pick one and say in a single sentence why the other lost.

RAW BASIS — the concrete facts in the target that make this bet worth testing and technically plausible. Cite files, functions, metrics. No vibes.

THE HARD PART — name the one dependency most likely to kill the bet. State why losing it would cost the promised capability. Choose a case that exercises that dependency.

PROOF OF MECHANISM — required before the architecture write-up. Name one concrete case where the proposed mechanism should produce a materially different outcome. Before running it, state what the current system does, what you predict will change, and what result would make you withdraw the claim. Record that prediction and withdrawal condition before the first run so they can be checked afterward.

Run the case against the current system. Build the critical mechanism in an isolated prototype and run the same case again. Disable or bypass the mechanism and repeat. Report the observed outputs, the exact command, and the code responsible for the difference. If the simple fix achieves the same outcome under the same constraints, withdraw the claim that this outcome justifies reinvention.

Where a credible simple fix exists, run it on the same case under the same constraints. Use the capability itself as the deciding observation. Hold the fixture, initial state, and scoring rule fixed across runs. Identify the revision or process that actually served each run.

If execution is blocked, identify the exact missing input or capability. If the experiment fails, report what it killed. A negative result completes the experiment. A persuasive diagram does not.

Stop after PROOF OF MECHANISM if the claim was withdrawn, execution was blocked, or the evidence could not distinguish the explanations. For an inconclusive result, identify the single observation that would resolve it. Proceed only when the predicted difference survives. State precisely what the case demonstrated and which parts of the larger bet remain UNVERIFIED.

ARCHITECTURE — the new machine end to end, with a before/after diagram (Mermaid or ASCII). Identify the critical code that ran and show where it belongs in the proposed system. Specify the interfaces, data flow, and deployment decisions needed to carry the demonstrated capability into the real target. Mark dependencies on missing evidence UNVERIFIED and name the missing input.

12-MONTH CRITICAL PATH — quarter by quarter, milestones only, each a falsifiable checkpoint. Unlimited headcount means the path is bounded by dependencies, not labor. Show only what is truly serial. Start from the experiment's observed result.

KILL CRITERIA — the remaining evidence that would prove the larger bet wrong, and when it would surface.

NOTES / NEXT — anything load-bearing that didn't fit; then the first three concrete actions.

TARGET: $ARGUMENTS

Everything after `TARGET:` — @-references, pasted material, or a path — is the target. If nothing follows, the target is the current working directory.
