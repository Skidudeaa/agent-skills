---
name: no-mud
description: Use for any UI design, restyle, visual polish, color/theme/depth/contrast/typography change, or new screen in the owner's web apps (somaCURA/somaNotes, Dark Roast apps, others). Sets the quality bar and the verification the owner requires before he sees anything. Pairs with phind-ui, which owns the Dark Roast stack and scaffolding; this skill owns the bar and the proof.
---

# No mud

The owner's standing complaint across every app: flat, blended UIs where every layer is almost the same tint, weak typography, and agents that call it good. On 2026-11-02 an agent passed its own metric and approved a screenshot that put a brown wash behind everything, cut label text from 8.0:1 to 5.5:1 and made active buttons look disabled. The owner caught it, not the agent. Everything below exists to stop that.

## The bar

**Readable first.** A change may never make text harder to read than before it. Body text >= 7:1, secondary text >= 4.5:1 against its rendered background on dark themes; if the old screen was already below a floor, the new one is at least as high as the old one.

**Separate surfaces by >= 10 CIE76 dE, measured on the render** (owner ruling 2026-10-12). Touching surfaces (page, panel, field, card) closer than 10 dE are a defect. Identical fills on two different surface roles are a defect too. A control (button, chip) may share its panel's fill only if it has a clearly visible edge.

**Active controls never look disabled.** Labels at full contrast; disabled state visibly different from enabled.

**Content backgrounds stay dark and low-chroma.** Get depth from the frame, field wells and edges, not by tinting the panels the content sits on. Measured lessons on Dark Roast:
- Lifting panels toward the theme's brown (crater) puts a wash over everything ("blended"). Lifting toward cream ink goes grey or beige. Both were rejected.
- What worked (v2, owner: "better for sure"): panels and buttons stay near-black; the page frame lifts (void + 30% crater); fields inside panels lift (void + 26%); fields on the frame sink to void.
- On near-black a shadow alone is invisible: lift needs a lighter fill plus a 1px top highlight.
- At most three stacked depths fit on a dark theme. Do not stack card on panel on panel.

**Hierarchy is decided, not decorated.** Name what the eye should hit first, second, third, and set it with size, weight, contrast and placement. One primary action per task. Few type sizes; weight 600+ only where it means something.

**Change the owning layer.** Fix the token or mapping that the screen reads, not a local override on top. Check the cascade: a theme's unlayered base class (e.g. `.dark-roast-night-shift { background-color: var(--dr-void) }`) beats every `@layer`, so a role can change and the page not move.

**States**, where they apply: empty, loading, error with a next step, success, overflow; and default, hover, focus, active, selected, disabled for controls. Do not invent UI to fill this list.

Never: unlabeled primary or destructive icons, placeholder text as the only label, disabled controls with no reason shown, hiding functions at narrow widths, modals or vanishing toasts for errors that need action.

## The proof (run every time, before showing the owner)

1. **Render with safe data.** Synthetic or de-identified content only, never a live patient record. Use the app's local harness or a demo record. A production login is fine when the project keeps a mock-patient account for it (somaNotes: the dr_smith login in `data/config/smoke_ne_login.json`).
2. **Run `no-mud check`** on the old and the new render and keep its output. It lives next to this file (`~/.claude/skills/no-mud/check.py`; needs `uv`, Playwright 1.57 Chromium):
   ```
   uv run ~/.claude/skills/no-mud/check.py OLD_URL_OR_FILE --record /tmp/before.json [--state auth.json] [--ready SEL] --max-text N
   uv run ~/.claude/skills/no-mud/check.py NEW_URL_OR_FILE --baseline /tmp/before.json [--state auth.json] [--ready SEL] --max-text N
   ```
   Set `--max-text` to the count of sub-4.5:1 runs the old page already had. It fails on: surfaces 1-10 dE apart or identical surface fills (gate A), text below 4.5:1 or any text group more than 5% dimmer than before (gate B), active buttons with labels below 4.5:1 or no visible difference from their disabled state (gate C). Rows dimmed with opacity, and controls sharing their panel's fill, are reported, not failed. `uv run ~/.claude/skills/no-mud/tests/test_check.py` proves it still rejects the known-bad v1 and accepts v2.1. It does not see borders, gradients, shadows, hover/focus or overlays, so a control sharing its panel's fill needs its edge checked by eye.
3. **Look, old and new side by side, at 100%, on the content rows.** Ask specifically: does a fill pull everything into one tone? Is any text dimmer? Does any active control look disabled? Did a region collapse into its neighbour? Sample pixels when unsure; your eyes on screenshots are weak at subtle tone, so tone and contrast claims need numbers.
4. **Write the critique before the owner sees anything**: what you looked for, what you found, what you are unsure of. Then show it.
5. **Show it where he can see it.** The owner often works in a terminal on the droplet and cannot see images you read. Serve them (e.g. `timeout 3600 python3 -m http.server <port> --bind <tailscale-ip> --directory <dir>`) or give a path he can open, and say which image is old and which is new.

If a gate could not run, name it and the reason ("text contrast not measured: no browser"), never write "verified" or "passes" for that dimension, and show the screenshot plus pixel samples instead. Interactive states the gates do not measure must appear in screenshots and be named in the critique.

## Output

Scale to the task. For a real change: the screens and the user's goal; the reading order and surface plan; the implementation in the project's stack, flag-gated where the app ships flags OFF; then the gate output, the critique, the images, and what remains unverified.

When requirements conflict, say which one you gave up and why. Never trade away readability for depth.
