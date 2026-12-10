---
name: phind-ui
description: Build or restyle AI-assistant and operational web UI on the owner's Dark Roast stack — React 19 + Vite + TypeScript on the dark-roast-theme operational-interface kernel (ConversationShell, --oi-* roles, conformance checker) plus @dark-roast/companion-ui (response cards, composer frame, proposal review, context inspector, code blocks), governed by the interaction grammar salvaged from Phind and CodeCompanion. Use whenever building any chat interface, AI/agent panel, LLM streaming view, accept/reject or diff-review flow, context/source inspector, status monitor, or dark developer tool for this owner, or when asked to "use Dark Roast", "the companion UI", "the Phind UI", "make the chat look good", or scaffold a new UI project — even if no package is named. Packages are vendored inside the skill (no npm registry copy exists), so it works on any machine with Node 20.19+.
---

# Phind UI (Dark Roast stack)

Three layers, used together. Know which one you are touching.

| Layer | What it answers | Where it lives |
|---|---|---|
| **Grammar** | How an assistant surface must *behave* | This file, `references/grammar.md` |
| **Kernel** `dark-roast-theme` 5.14.0 | What an element *means* (`--oi-*` roles, recipes, `data-oi-*` truth) and what color it is (`--dr-*`) | `vendor/dark-roast-theme-5.14.0.tgz` |
| **Companion** `@dark-roast/companion-ui` 0.3.0 | Ready presentation for responses, composer, review, context, code | `vendor/dark-roast-companion-ui-0.3.0.tgz` |

Neither package is on the npm registry. Always install from `vendor/`; never `npm install dark-roast-theme` from the registry. `scripts/verify-vendor.sh` checks the SHA-256 pins, and the scripts run it first.

## Pick the path

- **New app:** `scripts/scaffold.sh <dir>` writes a React + Vite + TS app, pins both tarballs under `<dir>/vendor/`, loads the fonts, bridges the companion palette, and builds. It starts from `assets/companion/App.tsx`, a composition that already passes conformance and axe at 360 and 1280px. Keep its anatomy; replace everything marked `REPLACE`. `--kernel-only` gives the minimal kernel starter instead. `--theme <id>` picks a palette; the default is `night-shift`, the owner's featured skin.
- **Existing React/Vite app:** `scripts/adopt.sh <project>` installs both packages and the fonts and copies `companion-bridge.css`. It prints the entry imports in the required order; you wire them.
- **App with its own palette** (e.g. Dialectic's `--color-*`): skip the Dark Roast palette and mapping imports. Write one `@layer oi.mapping { .oi-root { --oi-…: var(--your-token) } }` file instead, as described in `references/adoption.md`.
- **Server-rendered or no React:** use the kernel's static path (`npx dark-roast-theme init ui --template static`, then `check` and `assets --check`). See `references/adoption.md`. For a standalone HTML/CSS project with no Dark Roast dependency, see `references/standalone-fallback.md`.
- **Not web** (SwiftUI, TUI): apply the grammar only. There is no adapter.

## Grammar: non-negotiable defaults

Deviate only when the user explicitly asks. Each rule protects a specific experience; the full rationale and sources are in `references/grammar.md`.

1. **Context flows toward one conversation.** Every visible context source (selection, terminal output, file, search result, screenshot) gets a one-action route into the chat. Never make the user paste.
2. **"New chat with X" and "add X to this chat" are separate actions**, shown next to each other.
3. **Suggested context is not admitted context.** Suggestions stay inactive until the user admits them. Admitted context has a visible inventory with per-item removal. Never shrink or summarize context silently; if you reduce it, show that you did.
4. **Generated changes are proposals.** Never auto-apply. Offer accept and reject per hunk **and** accept all / reject all. Revalidate the base revision right before applying. If the target changed, the proposal becomes visibly stale instead of overwriting the newer state.
5. **Consequential actions go through a gate:** preview → authorize or reject → execute → report, with the result kept in the reading path. Show a rollback affordance only after the checkpoint actually exists and covers the effect.
6. **Streaming is calm and stoppable.** Use a subtle live signal: no spinner over content, no layout shift, no forced tail-follow once the user scrolls. Stop (Esc plus a button) settles every pending region, and the partial output **stays**, marked partial.
7. **Teach syntax at the point of need.** The composer placeholder teaches `@` and `/`. Capabilities live in the input, not in settings.
8. **Structure carries hierarchy, not labels.** No uppercase "YOU / ASSISTANT" captions. User turns are plain text; generated turns are bordered cards. The composer is the one exceptional treatment on the page.
9. **Failure stays local and recoverable.** An error belongs to the smallest responsible region, keeps the retained data, and offers retry where the action happened.

## Kernel rules agents get wrong

- **Stylesheet order is the architecture:** fonts → palette (`dark-roast-theme/css/<theme>`) → `dark-roast-theme/system/css` → mapping (`dark-roast-theme/system/mappings/dark-roast`) → companion CSS → `companion-bridge.css` → product CSS. `<body class="dark-roast-<theme> oi-root" data-oi-surface="canvas" data-oi-density="standard">`. For the default black-label theme the class is `dark-roast`.
- **Nothing above the mapping reads `--dr-*`.** Product CSS reads only `--oi-*` roles and public hooks (`--oi-rail-size`, `--oi-conversation-shell-measure`, …), inside `@layer product`.
- **Cascade trap:** companion-ui CSS is *unlayered*, and unlayered rules beat every `@layer` regardless of specificity. Overrides of any `.drc-*` / `.dr-companion` rule must also be unlayered, or they silently lose.
- **The kernel ships no fonts.** Its stacks name `'DM Sans'` and `'Fira Code'`. Load `@fontsource/dm-sans` and `@fontsource/fira-code`, which register those exact family names. `@fontsource-variable/*` registers `"DM Sans Variable"`, which the kernel stack never matches, so it falls back to system fonts silently.
- **Truth lives on turns:** `data-oi-source` (`user-entered` | `generated` | …), `data-oi-certainty`, and `data-oi-completeness`. An open proposal is `source="generated"` + `certainty="inferred"` and must contain ≥ 2 native `<button>`s with distinct visible text (checker code `proposal-resolution`). Accepted → `confirmed`, rejected → `disputed`, generated text that offers no decision → `uncertain`, stopped stream → `completeness="partial"`.
- **Reduce states onto axes; never invent axes or use `data-state`.** Thinking, tool calls, and streaming are all `activity="live"`. A dead socket is `idle` + `freshness="stale"` + `severity="warning"` with the transcript retained. Put the finer distinction in the `live`/`status` slot text.
- **Recipe roots and slot wrappers never take `tabIndex`.** The scrolling transcript is an `<Inset role="region" tabIndex={0} aria-label=…>` inside `turns`. Any other horizontally scrolling block (diffs, tables) needs `role="region"`, `tabIndex={0}`, and a name, or axe fails.
- **`aria-busy` is derived from `activity`.** Don't pass it. The `status` slot is the one announcer; don't add competing `role="alert"` regions.
- `conversation-shell` is `experimental` and `compact-monitor` is `proven`. Don't claim more.

Component APIs for both packages are in `references/components.md`.

## Verify before calling it done

1. `npm run build`: the typecheck enforces the contract (required slots, literal unions, forbidden props).
2. Conformance on the live DOM. The scaffolded app logs findings to the dev console. In tests, use `checkConformance(fromDom(container))` from `dark-roast-theme/system/conformance` and assert `formatFindings(...)` is `[]`.
3. axe on the rendered page at 360px and 1280px, in every state: empty, live, proposal open, resolved.
4. `document.fonts.check('16px "DM Sans"')` is `true`.
5. Look at screenshots at both widths. Checks miss clipped cards and doubled focus rings.
6. The grammar checklist: context routes, both chat intents, per-hunk + all resolution, stop keeps partial, placeholder teaches `@`/`/`, no role labels.
7. Then run `~/.agents/skills/eye/eye.py check` against the `/no-mud` visual bar (surfaces, text contrast & 5% ratchet, warm wash, disabled-control distinction), inspect the crops side by side, and write the critique before the owner sees anything.

## Serving

`vite build` emits a static `dist/`. Behind nginx: `root …/dist; location / { try_files $uri /index.html; }`. Under a sub-path, set `base: '/sub/'` in `vite.config.ts`. The backend (auth, transport, storage) stays the host app's job; both packages are presentation only.

## Updating the vendored packages

From `~/jan25/dark-roast-theme` on the owner's Mac (a tagged, clean checkout): `npm pack` there and in `packages/companion-ui`, copy the tarballs into `vendor/`, delete the old ones, regenerate with `shasum -a 256 *.tgz > SHA256SUMS`, then re-run `scaffold.sh` into a temp dir and build. The kernel repo's own `CLAUDE.md` owns its release loop and its consumer pins.
