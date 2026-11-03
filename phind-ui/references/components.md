# Component reference

## Kernel: `dark-roast-theme/react`

Generated from the contract, so a contract violation is a compile error. The components emit only contract classes and `data-oi-*`. `className`/`style` pass through; styling comes from CSS, never from the components.

| Export | Use |
|---|---|
| `OiRoot` | The `.oi-root` wrapper when you can't put it on `<body>` (`surface`, `density`) |
| `Surface` | A bordered region; `surface` is required |
| `Stack`, `Cluster` | Vertical flow / wrapping row; `as="main"` etc. |
| `Rail` + `Rail.Rail` + `Rail.Content` | Fixed column beside a fluid one, with a collapse rule. Hooks: `--oi-rail-size`, `--oi-rail-gap`, `--oi-rail-content-min`. Part order is either way |
| `Inset` | A recessed, locally scrolling region; the only sanctioned owner of `tabIndex` + `role="region"` inside a recipe slot |
| `Divider` | Rule; takes no `tabIndex` |
| `Metric`, `Meter`, `Disclosure`, `HistoryStrip` | Data primitives. `Metric` requires provenance; `Meter` requires a visible value |
| `ConversationShell` | Recipe (`experimental`). Slots: `turns`\*, `status`\*, `composer`\*, optional `history`, `live`, `hints`. Root: `surface` `base`\|`raised`, `density` `compact`\|`standard`, axes `activity`/`severity`/`freshness`/`completeness`, and exactly one of `aria-label`/`aria-labelledby` |
| `CompactMonitor` | Recipe (`proven`). Slot order: `context`, `actions`, `focus`, `status`\*, `primary`\*, `details`, `history`, `settings` (\* required). Status → primary measure → details → history |
| Types | `OiActivity`, `OiSeverity`, `OiFreshness`, `OiCertainty`, `OiCompleteness`, `OiSource`, … |

Optional slots are omitted from the DOM when absent, so never pass an empty element. `aria-busy` is derived.

Conformance: `import { checkConformance, fromDom, fromParse5, formatFindings } from 'dark-roast-theme/system/conformance'`. Stable finding codes include `slot-required`, `busy-state`, `tabindex`, `proposal-resolution`, `metric-provenance`, `meter-visual-value`, and `class-undeclared`. The last one polices `oi-*` classes only.

Other exports: `dark-roast-theme/system/contract` (`semanticRoleVariables` for mapping pin tests), `dark-roast-theme/tokens` (JS token values), `dark-roast-theme/css/<theme>[/scoped]`. Run `npx dark-roast-theme themes` to list theme ids.

## Companion: `@dark-roast/companion-ui`

Presentation only. It holds no auth, network, storage, or proposal state, and nothing resolves, applies, or executes on its own. Import `@dark-roast/companion-ui/css` once, then `companion-bridge.css` from this skill.

| Export | Props (beyond native element props) | Notes |
|---|---|---|
| `CompanionScope` | div | Applies the companion scope to a subtree |
| `ComposerFrame` | `tone?: 'conversation'\|'planning'\|'editing'`, `busy?` | Frames *your* form. Tone colors the `:focus-within` border. Doesn't intercept events |
| `ResponseCard` | `streaming?` | Reading surface for a generated turn; forwards `data-oi-*` |
| `RichText` | `text`, `onCopy?`, `onUseContext?(code, lang)`, `onReviewCode?(code, lang)` | Markdown + GFM, raw HTML disabled, remote images become links, fenced code becomes `CodeBlock` |
| `CodeBlock` | `code`, `language?`, same callbacks, `children?` | "Use as context", "Review change", and "Copy code" buttons render only when their callback is given (copy is always present). Never executes code. The scroll region is focusable |
| `ProposalCard` | `status?: 'pending'\|'accepted'\|'rejected'\|'stale'\|'unknown'` | Keeps a proposal visible after resolution. Put the truth attributes on it yourself |
| `ReviewButton` | `intent?: 'accept'\|'reject'\|'inspect'` | Native `<button type="button">`; only your `onClick` resolves anything |
| `ContextInspector` | `title`, `sources: ContextSource[]`, `empty?` | `ContextSource = { id, label, description?, detail?, actions?, onNavigate?, stale? }`. Renders an **`<h3>`**, so give its container an `<h2>` or axe flags heading order |

Native DOM (no React): `import { enhanceReviewCard } from '@dark-roast/companion-ui/dom'`, or load `dist/browser/dom.global.js` as a classic script (`window.DarkRoastCompanionUI`) with `dist/browser/companion-ui.css`. It rearranges host-supplied nodes for review display, and `destroy()` restores them. This is the somaCURA adoption path.

Known gaps in 0.3.0: a fixed cool palette (bridged by `assets/companion-bridge.css`), unlayered CSS (override it unlayered), and `data-activity` rather than `data-oi-activity` on its own elements (put kernel truth attributes on them yourself).
