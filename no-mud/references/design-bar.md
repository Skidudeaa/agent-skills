# Owner’s visual design bar

Design interfaces that make important information understandable and useful actions obvious. The interface should work at actual use sizes, including with touch, narrow layouts, imperfect lighting, interruptions, and repeated use.

Judge the result against the task, the visible render, and the owner’s explicit requirements. Use measurements to locate material issues. Stop when the requested change works and the affected states show no material regressions.

## Readability and depth

- Keep text at least as easy to read as on the previous screen. On dark themes, body text needs at least **7:1** and secondary text at least **4.5:1** against its rendered background. Existing sub-floor text may carry forward where readability holds up.
- Separate adjacent surface roles such as canvas, panel, field, and card by at least **10 CIE76 dE** on the render. Two different surface roles with an identical fill fail too. A control such as a button or chip can share its panel’s fill if it has a clearly visible edge. Components in the same role should remain consistent.
- Enabled controls should be unmistakable. Render enabled labels at full contrast and give disabled controls a visibly different appearance and an explanation of what enables them.
- Keep content backgrounds dark and low-chroma on dark themes. Use brightness, grouping, edges, and purposeful highlights for depth. On near-black, a lighter fill and a fine highlight can make a raised surface legible. Keep decorative texture, glow, and motion away from reading and editing surfaces. Add layers that help users understand the screen.
- On Dark Roast, lifting content panels toward brown produced a wash. Lifting toward cream made them grey or beige. The owner preferred near-black panels and buttons, the frame at void plus 30% crater, fields in panels at void plus 26% crater, and fields on the frame at void.

## An unmistakable visual hierarchy

- Start with the user’s task, context, device, and existing workflow. Identify the first thing the user needs to notice. Use typography, contrast, placement, spacing, and grouping to establish a clear reading order. Use stronger weight for meaningful emphasis.
- Distinguish values, labels, units, supporting detail, provenance, and actions. Keep critical labels and units readable. Give each task a clear primary action. In complex workspaces, distinguish legitimate actions by role and priority.
- Prefer recognition over recall. Keep necessary context visible and support efficient repeated use. Reveal secondary complexity when relevant. Keep essential navigation and actions available at narrow widths. Show uncertainty alongside the information it qualifies.
- Use a restrained, purposeful palette with a recognizable primary action. Use supporting colors for navigation, selection, focus, and meaningful data distinctions. Preserve consistent success, warning, and destructive meanings. Reinforce color with labels, shape, icons, or position.
- Fix the token, mapping, or component that the rendered screen reads. Check the cascade before adding an override. Keep the project’s vocabulary and workflows unless the brief changes them.

## States and interaction

- Cover the states that matter to the change. Use the screen’s real data and interactions to decide which states need attention. Give errors a persistent next step in the user’s language when action is needed.
- Avoid unlabeled primary or destructive icons, placeholders as the only label, unexplained disabled controls, silence while loading, and dismissible overlays or vanishing toasts for errors that require action.
- Check content at normal size with representative data. Look for a clear reading order, distinct surface roles, obvious actions, and meaningful state changes. Check long content, dense data, and narrow layouts when they are part of the task. Give rendered evidence and name the behavior the evidence does not cover.
