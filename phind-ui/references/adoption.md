# Adoption paths beyond the scaffold

## Mapping an existing palette (the Dialectic pattern)

For a consumer that already has its own tokens and should not be repainted:

```ts
import 'dark-roast-theme/system/css';   // first: declares the layer order
import './oi-mapping.css';              // yours, replacing dark-roast-theme/system/mappings/dark-roast
```

```css
@layer oi.mapping {
  .oi-root {
    --oi-surface-canvas: var(--color-bg);
    --oi-surface-raised: var(--color-surface);
    --oi-text-primary: var(--color-text);
    /* …every role in semanticRoleVariables */
  }
}
```

Pin it with a test that reads `semanticRoleVariables` from `dark-roast-theme/system/contract` and fails on any missing, invented, or unresolvable role. Roles: surface (canvas, base, raised, interactive, hover, inset, overlay, scrim); text (primary, body, muted, inverse, link); border (subtle, default, strong, focus); status (informational, positive, warning, negative, critical, live); accent (primary, active, muted); typography, geometry, elevation, motion, and interaction scales.

The component that already scrolls the transcript becomes the `Inset` with `role="region"`, a name, and `tabIndex={0}`. The slot wrapper stays untouched.

## Static / server-rendered (FastAPI, Jinja, plain HTML)

```bash
npm install --save-dev ./vendor/dark-roast-theme-5.14.0.tgz parse5
npx dark-roast-theme init ui --template static --theme night-shift   # compact-monitor starter page
npx dark-roast-theme assets static/theme --theme night-shift         # copy the 3 stylesheets; commit them
npx dark-roast-theme assets static/theme --theme night-shift --check # CI: fails on drift after an upgrade
npx dark-roast-theme check templates/page.html                       # CI: contract violations with line numbers
```

Link order: `theme/dark-roast.css` (palette; the filename is the same for every `--theme`, the contents differ), then `theme/oi-system.css`, then `theme/oi-mapping-dark-roast.css`, then product CSS. `assets` prints the exact tags. Body class: `dark-roast-night-shift oi-root`. Jinja expressions in text nodes are fine; placeholders inside attribute names are not, so check the rendered HTML instead (or run `fromDom` in a browser test). For React SSR, use `renderToStaticMarkup` and then `fromParse5`.

## No-React companion review (somaCURA path)

`@dark-roast/companion-ui/dom` enhances host-owned review markup: card, hunk, removed and added nodes, actions, and a state label. It never generates, accepts, or persists content. Clinical surfaces stay behind their own feature flag and review. Do not migrate somaCURA's CSS unattended (see `dark-roast-theme/docs/SOMACURA-MIGRATION.md`).

## What the kernel does not do

It doesn't certify accessibility (run axe too), doesn't adapt to SwiftUI, and doesn't promote recipes. A consumer counts as promotion evidence only when its proof is recorded in the kernel repo's `governance/`.
