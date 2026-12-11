---
name: no-mud
description: Apply the owner's visual standard and proof discipline to web UI design, restyles, typography, color, contrast, depth, and new screens. Use Eye for rendered measurements and Halfhull for approval of multi-component changes.
---

# No mud

The owner’s standing complaint is flat UI with weak typography and adjacent layers that visually blend. On 2026-11-02 an agent approved a brown wash that reduced label contrast from 8.0:1 to 5.5:1 and made active buttons look disabled.

## The bar

Read the [owner’s design bar](references/design-bar.md) before drafting or reviewing. Apply the explicit requirements relevant to the task. Use the rest as design guidance. Eye’s reviewers and the MiniMax author receive the same text.

## Rendered proof

1. **Use synthetic or de-identified content.** Use a harness or demo record. A production login is fine when the project provides a mock-patient account, such as the somaNotes smoke account in `data/config/smoke_ne_login.json`.
2. **Measure the screen with Eye.** Capture the affected area before editing or wiring Halfhull mock routes. Reuse the focus, viewport, interaction state, and output directory. When the UI tree is already dirty, use `--ref` with a preserved pre-change page or HTML file. A new screen starts with the absolute checks. For a change that affects body-copy readability on a dark render, select that copy with `--dark-body` to check the 7:1 floor.

   ```bash
   # Example with a preserved old render and a dark body-copy region
   ~/.agents/skills/eye/eye.py check "$candidate" --ref "$before" \
     --focus '#content' --dark-body '.article-copy' --viewport 1280x800
   ```

   Confirm page identity and resolve alarms before using the verdict. Eye uses its existing tolerance for contrast regressions. Read spacing hints and other warnings in context. Add `--review` and run `~/.agents/skills/eye/eye_codex.py` when an independent visual read would help.
3. **Compare the renders at actual size.** Exercise the states that matter to the change. Fix visible loss of readability, unclear controls, and other material regressions. Use measured pixels for claims about color and contrast.
4. **Report the result.** Name the affected screen and state, link the final proof, and call out any material open issue. If a measurement could not run, say what evidence you did get.
5. **Present the proof where the owner can open it.** Label the old and new render. Give local paths when the owner can open them. On the droplet, use an existing proof viewer or a bounded tailnet server when requested, such as `timeout 3600 python3 -m http.server <port> --bind <tailscale-ip> --directory <dir>`.

## Output

Scale the evidence to the task. One relevant before-and-after check can be enough for a small edit. Add states or viewports when they could change the verdict. Honor project feature flags and preserve readability when resolving tradeoffs.
