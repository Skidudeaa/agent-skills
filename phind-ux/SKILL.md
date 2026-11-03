---
name: phind-ux
description: Design system and interaction grammar salvaged from the Phind VS Code extension (v0.25.4, 2024) — one of the first great AI coding UIs. Use this skill whenever building or restyling ANY chat interface, AI assistant panel, LLM streaming UI, agent dashboard, dark-themed developer tool, accept/reject diff flow, or terminal-attached AI feature — even if the user doesn't mention Phind, and even if they only say things like "make the chat look good", "add a streaming indicator", "dark mode for the dashboard", or "how should accepting AI edits work". Bundles ready-to-use tokens.css and a reference components.html.
---

# Phind UX — salvaged design system and interaction grammar

The Phind VS Code extension (2023–24) nailed AI-assistant UX before Cursor standardized it. This skill preserves what made it work: a small interaction grammar and a restrained visual system. The original is archived at `~/jan25/ollama-sentinel/phind.phind-0.25.4/` (minified, proprietary — reference only, never copy its files verbatim).

**Canonical source & doctrine precedence:** The formal, evidence-cited version of this extraction is the pattern study at `~/jan25/dark-roast-theme/src/system/studies/phind-extension.md`, governed by that repo's `docs/OPERATIONAL-INTERFACE-DOCTRINE.md`. When working inside `dark-roast-theme` or any project consuming its `oi` system: the doctrine wins, this skill's `--px-*` tokens are OFF-LIMITS (they bake palette into components — the doctrine's "token soup" anti-pattern), and streaming/proposal states should use `data-oi-*` axes (`activity="live"`, `source="generated"`, `certainty="inferred"`) instead of bespoke classes. This skill's Layer 1 grammar remains valid everywhere; Layer 2 below is the standalone fallback for projects with no design system of their own.

When this skill triggers, apply BOTH layers below. The interaction grammar is the more important of the two — visual styling without the grammar misses the point.

## Layer 1: Interaction grammar (non-negotiable defaults)

These are defaults, not suggestions. Deviate only if the user explicitly asks, because each rule exists to protect a specific user experience:

1. **One conversation surface; context flows toward it.** Never make the user copy-paste context into a chat. Every context source (selected code, terminal output, files, search results) gets an explicit one-action route INTO the conversation. If you build a chat panel and there is a terminal, editor, or log view nearby, wire a "send this to chat" affordance for each. Why: the assistant's value scales with how cheap it is to feed it context.

2. **Distinguish "new conversation with X" from "add X to current conversation".** Phind bound these separately (Cmd+I vs Cmd+Shift+I) because they are different intents — starting fresh vs. accumulating. If you only ship one, users pollute old threads or lose accumulated context. Always offer both, and make the keybindings/buttons visually adjacent so the distinction is discoverable.

3. **AI edits are proposals with an explicit accept/reject contract — including partial.** Never auto-apply AI-generated changes to user content. Render a diff, then provide: accept all, reject all, accept-this-hunk, reject-this-hunk. The partial operations are what make users trust the whole feature; without them, one bad hunk forces rejecting good work. Bind accept/reject symmetrically (same modifier family, one key apart).

4. **Inline affordances, not settings.** Capabilities are invoked in the input box (`@file`, `@web`, `/command`), not buried in preference panes. The input placeholder should teach the syntax ("Type @ to add files…"). Why: discoverability at the moment of need beats documentation.

5. **Streaming state is visible but calm.** Show that generation is live with the subtlest possible signal: a 2px outline pulse on the streaming message (opacity 0 → 0.1 → 0, ~1s loop) and/or a three-dot flashing loader. Never spinners over content, never layout shift, never skeleton flicker mid-stream. Why: the user is trying to READ the streaming text; the indicator must not compete with it.

6. **Visual restraint: 3 surface colors, 1 accent, pills for choices.** Background / surface / elevated-surface, one accent blue, green only for additive actions. Mutually-exclusive options render as pill-shaped radio buttons (fully rounded), not dropdowns, when there are ≤5 choices. Why: utilitarian tools earn trust by looking calm; every extra color is a small lie about importance.

## Layer 2: Visual system

Copy `assets/tokens.css` into the project (don't link into the skill directory) and build on its custom properties and component classes. A palette alone produces gray mush — the quality lives in the skeleton, so apply ALL five bones:

1. **Typography is not optional.** DM Sans (load it — the Google Fonts link is in tokens.css) at 1.0625rem body / 1.6 line-height, with the real heading scale (2.25/1.75/1.25/1.125rem) and 0.8125rem micro text for metadata. System-default fonts at browser sizes are the #1 reason output looks cheap.
2. **Hierarchy from structure, never labels.** Do NOT caption messages with uppercase "YOU"/"ASSISTANT" micro-labels. Role is carried structurally: user turns are plain medium-weight text on the background; assistant turns are bordered surface cards. If you find yourself adding a label to explain what an element is, the styling has failed.
3. **Hairline borders make surfaces read as objects.** Every card, sidebar edge, and composer row gets a 1px `rgba(87,90,123,.35)` border. Borderless gray-on-gray boxes look like smears.
4. **Anchored layout.** Sidebar joins the main column with a border-right (not floating in space); messages live in a 760px measure; the composer is pinned to the bottom with a border-top. Use the `.px-shell / .px-main / .px-scroll / .px-composer-row` classes.
5. **Tight rhythm.** Spacing steps are 4/8/12/16/24/32px. Chat panels are dense, utilitarian tools — when unsure, pick the smaller step.

Remaining token summary: surfaces `#171719 → #303133 → #46484a` (sidebar `#28282b`, selection `#363845`); text `#e8eaec`/`#bdc1c6`; accent `#5b74e3`, links `#8ab4f5`, additive green `#71B680`; Dracula `#282a36` code blocks; pill states in tokens.css; the warm-to-cool gradient border (`#ED6E61 → #6359E1`, 3px, radius 12px) reserved EXCLUSIVELY for the primary input — that exclusivity is what makes the input feel like the center of the product. Motion: 300ms layout, 100ms hover, 1s streaming loops, nothing bouncy.

`assets/components.html` is the ground-truth reference page (open it in a browser). Its main demo is a full anchored chat shell — sidebar, unlabeled message hierarchy, streaming pulse, dot loader, pill scope group, gradient composer with keycap hints. When building a component that exists there, match its structure and spacing before improvising.

## Acceptance checklist

Before calling AI-assistant UI work done, verify:
- [ ] Every visible context source has a one-action route into the chat
- [ ] Both "new chat with X" and "add X to chat" exist
- [ ] AI edits show a diff with accept/reject AND partial accept/reject
- [ ] Input box teaches its own `@`/`/` syntax
- [ ] Streaming indicator passes the "can I read the text comfortably while it streams?" test
- [ ] Color audit: 3 surfaces, 1 accent, gradient only on the primary input
- [ ] DM Sans is actually loaded and applied — not silently falling back to system default
- [ ] No uppercase role labels on messages; every surface has its hairline border; composer is pinned with a border-top
