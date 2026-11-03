# Interaction grammar: sources and rationale

Distilled from two pattern studies in `dark-roast-theme` (`src/system/studies/phind-extension.md`, `src/system/studies/codecompanion-ai.md`). Both references are proprietary products studied locally. Nothing from them is copied: no names, text, selectors, assets, or palette values. Only relationships are extracted. Where the two conflict, **Phind and the doctrine win**.

## From Phind (VS Code extension 0.25.4)

| Rule | Why |
|---|---|
| Context flows toward one conversation surface; every nearby source has a one-action "send to chat" | The assistant's value scales with how cheap context is to feed it |
| "New conversation with X" ≠ "add X to current conversation" (Phind bound them one key apart) | Different intents. Ship only one and users either pollute old threads or lose accumulated context |
| Proposals with partial resolution: accept/reject per hunk and for all, bound symmetrically | One bad hunk must not force rejecting good work. Partial control is what makes users trust the whole feature |
| Streaming visible but calm: a faint outline pulse or dot loader; no spinner over text, no layout shift, no skeleton flicker | The user is reading the text as it arrives, so the indicator must not compete with it |
| One exceptional treatment marks the primary input, and nothing else | That exclusivity is what makes the input feel like the center of the product |
| Capabilities taught at the point of need (`@file`, `/command` in the placeholder) | Discoverability at the moment of need beats documentation |
| Hierarchy from structure; no role labels | If an element needs a label to explain what it is, its styling has failed |
| A real type system does the quality lifting (DM Sans body, a real scale, mono for code) | System fonts at browser sizes are the main reason output looks cheap |
| Selection, hover, and severity never share a channel | Otherwise a selected row reads as an error |
| Container-level adaptation, not viewport queries | Panels get embedded at arbitrary widths |
| Failure is contained and recoverable in place | A failed region must not blank the conversation |

## From CodeCompanion.AI (desktop agent 7.1.23)

| Contract | Detail |
|---|---|
| Workbench shape | The conversation stays persistent beside a switchable work region (task/context, terminal, code, browser). Compose it from the kernel `Rail` plus `ConversationShell`; don't invent a layout primitive |
| Suggested vs. admitted context | Suggestions sit next to the composer and stay inactive until admitted. Admitted context has an inventory, a count, and per-item inclusion control |
| Visible reduction | If token pressure drops files or summarizes turns, show it. CodeCompanion hid this, which is the anti-pattern |
| Mutation gate | preview → authorize / reject (optionally "authorize this one and stop") → execute → report. Input is disabled and focus moves to the decision during the gate, then returns. Cancellation settles every pending decision. Repeating an identical action request forces a fresh decision even under a permissive global policy |
| Base fingerprint | A proposal carries the base revision it was made against and revalidates just before applying. If the base changed, the proposal is stale or disputed and is not applied |
| Checkpointed action | Create the recovery point *before* the mutation, disclose what it covers, attach rollback to the causal artifact, and confirm destructive rewinds. Never show rollback before the checkpoint exists (CodeCompanion did) |
| Partial evidence survives | On abort or error, streamed text stays and is marked partial. CodeCompanion cleared it, which is the anti-pattern |
| One loader per responsible region | Not one global spinner for several different phases |
| Session restore | Conversation, task, context inclusion, working directory, and model restore together |

Rejected from CodeCompanion: whole-operation-only approval (weaker than Phind's partial), global loader, forced tail-follow, product branding and palette, and Electron/IPC/filesystem mechanics.

## Mapping the grammar onto the kernel

- Open proposal → `data-oi-source="generated" data-oi-certainty="inferred"` plus ≥ 2 distinct native buttons. Accepted → `confirmed`, rejected → `disputed`. Mixed hunk outcomes on a card → `confirmed`, because the user decided.
- Stale proposal → keep `inferred`, remove the accept action, and say "stale" in text (companion `ProposalCard status="stale"`).
- Streaming → `activity="live"` on the shell and on the live turn. Stopped → `completeness="partial"` on that turn.
- No new axes. The distinctions go in slot text.
