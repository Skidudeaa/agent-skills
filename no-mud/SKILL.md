---
name: no-mud
description: Apply the owner's visual standard and proof discipline to web UI design, restyles, typography, color, contrast, depth, and new screens. Use Eye for rendered measurements and Halfhull for approval of multi-component changes.
---

# No mud

The owner’s standing complaint is flat UI with weak typography and adjacent layers that visually blend. On 2026-11-02 an agent approved a brown wash that reduced label contrast from 8.0:1 to 5.5:1 and made active buttons look disabled.

## The bar

Read the [owner’s design bar](references/design-bar.md) before drafting or reviewing. It holds the requirements for readability, surface roles, hierarchy, and control states. Eye’s reviewers and the MiniMax author receive the same text.

## Rendered proof

1. **Use synthetic or de-identified content.** Use a harness or demo record. A production login is fine when the project provides a mock-patient account, such as the somaNotes smoke account in `data/config/smoke_ne_login.json`.
2. **Measure the screen with Eye.** Capture an existing screen before editing, including before wiring Halfhull mock routes. Reuse the focus, viewport, interaction state, and output directory. When the UI tree is already dirty, use `--ref` with a preserved pre-change page or HTML file. A new screen starts with the absolute checks. Use `--dark-body SELECTOR` for body copy on a dark render. The selector covers the copy or its prose container so Eye can apply the 7:1 floor and compare matching text at its reported precision.

   ```bash
   # Example with a preserved old render and a dark body-copy region
   ~/.agents/skills/eye/eye.py check "$candidate" --ref "$before" \
     --focus '#content' --dark-body '.article-copy' --viewport 1280x800
   ```

   Eye checks measured contrast, surface separation, warm wash, and control styling using its documented heuristics. For text outside `--dark-body`, the automated regression check has a 5% tolerance and the contrast floors vary by size and role. Review secondary text and opacity warnings against the owner’s requirements. Check page identity and alarms before using a verdict. Keep Eye’s `proof` line verbatim in your reply. Add `--review` and run `~/.agents/skills/eye/eye_codex.py` when visual judgment is needed.
3. **Compare the renders at actual size.** Check whether adjacent regions blend, text dims, enabled controls look unavailable, or the reading order changes. Exercise the actual enabled, disabled, hover, and focus states that matter. Use measured pixels for claims about color and contrast.
4. **Write the critique before presenting.** Name the screen and task, what you inspected, the findings, and what remains open. If a measurement could not run, give the reason and what evidence you did get.
5. **Present the proof where the owner can open it.** Label the old and new render. Give local paths when the owner can open them. On the droplet, use an existing proof viewer or a bounded tailnet server when requested, such as `timeout 3600 python3 -m http.server <port> --bind <tailscale-ip> --directory <dir>`.

## Output

Scale to the task. Give the user’s goal, the reading order and surface choices, the rendered proof and critique, and any states still unverified. Honor project feature flags when implementing. Preserve readability when resolving tradeoffs.
