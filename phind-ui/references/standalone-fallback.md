# Standalone fallback (projects without Dark Roast)

Use this **only** for standalone projects that cannot consume `dark-roast-theme` or `@dark-roast/companion-ui`. Inside any `dark-roast-theme` / `oi` consumer, `--px-*` tokens are off-limits — use `--oi-*` roles and `data-oi-*` axes instead.

## Assets

- `assets/standalone/tokens.css` — copy into the project (never link into the skill directory).
- `assets/standalone/components.html` — ground-truth anchored chat shell reference (sidebar, unlabeled message hierarchy, streaming pulse, dot loader, pill scope group, gradient composer).

## Five structural bones

1. **Typography is not optional.** Load DM Sans (1.0625rem body / 1.6 line-height, heading scale 2.25 / 1.75 / 1.25 / 1.125rem, 0.8125rem micro).
2. **Hierarchy from structure, never labels.** No uppercase "YOU"/"ASSISTANT" captions: user turns are plain medium-weight text on the background; assistant turns are bordered surface cards.
3. **Hairline borders.** 1px `rgba(87,90,123,.35)` on cards, sidebar edges, and composer rows.
4. **Anchored layout.** Sidebar joins main via border-right; messages sit in a 760px measure; composer pins to the bottom with a border-top (`.px-shell / .px-main / .px-scroll / .px-composer-row`).
5. **Tight rhythm.** 4 / 8 / 12 / 16 / 24 / 32px steps; pick the smaller step when unsure.

## Palette summary

Surfaces `#171719 → #303133 → #46484a` (sidebar `#28282b`, selection `#363845`); text `#e8eaec` / `#bdc1c6`; accent `#5b74e3`, links `#8ab4f5`, additive green `#71B680`; Dracula `#282a36` code blocks. Reserve the warm-to-cool gradient border (`#ED6E61 → #6359E1`, 3px, radius 12px) exclusively for the primary composer input. Motion: 300ms layout, 100ms hover, 1s calm streaming pulse (opacity 0 → 0.1 → 0).
