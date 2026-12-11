---
name: eye
description: Audit rendered pixels and review tagged screenshots using the owner's signed-in Codex account. Use for web UI changes, design comparisons, and native screenshots, including inside OMC.
---

# eye

Never judge color, contrast, spacing, or alignment from a screenshot or from CSS. Run this and work from its numbers.

## The loop for web UI

Run it as an executable. uv builds its pinned environment, so a directory's Python pin cannot break it:

```bash
~/.agents/skills/eye/eye.py check http://localhost:3000/dashboard --focus ".filter-bar"
```

0. **Before your first edit**, check the area once. With no uncommitted UI files, that render becomes the baseline every later check compares against. Its FAILs are the screen's existing debt, not yours. Skip this and every FAIL counts against you. When the tree is already dirty, pass `--ref` with the page as it was before (a saved copy, a git worktree, or the live server) and it serves as the baseline instead.
1. Drive the page into the state under review first: open menu, focused field, empty list, longest string.
2. After each edit, check the same area with the same options. Open `tagged-crop.png` and `clean-crop.png`, and design from the picture.
3. Read the table. `#N` in the table is `#N` in the picture, and each row names the selector to edit.
4. Fix every `FAIL`. `INHERITED` is debt the committed screen already had. It does not block, but do not make it worse. Treat `warn` as a design call.
5. Read `OUTSIDE FOCUS`. It names what your edit moved elsewhere on the page.
6. Run it again. Exit 0 means no new blocking findings in the measured area. Resolve any page identity alarms before relying on the result.

Do not claim a color, a lift, or a contrast the table contradicts. A verdict is not done until the exit code says so.

## Show the owner what you saw

Every check writes a proof page showing the whole page with the checked area boxed, the final URL and title, the number of `--focus` matches, the focused element's text, the Git branch and revision, and uncommitted UI files. It includes before, current, and coverage views plus each flagged element with its measured swatches. When a visual review was requested, give the Codex findings alongside the proof link.

- The table's `looked at` line comes first. If it names the wrong page, a login screen, or the wrong element, stop: nothing below it counts.
- `ALARM` lines (redirected, `--focus` matched several elements, no baseline on a dirty tree) mean the check may have looked at the wrong thing. Resolve them before reading any FAIL.
- Put the `proof` line in your reply after every check, verbatim. It is a live link when `eye serve` runs on that machine, otherwise a local `proof.html`.
- `eye_out/proof/proof.png` is one image of banner + where it looked + tagged crop. Open it yourself before you report.

Live feed, once per machine, only when the owner wants it: it shows every agent's screenshots to the tailnet,
no auth. It runs until stopped, so start it in the background and read its first line:

```bash
setsid nohup ~/.agents/skills/eye/eye.py serve --host "$(tailscale ip -4 | head -1)" > /tmp/eye-serve.log 2>&1 < /dev/null &
sleep 4; cat /tmp/eye-serve.log           # "eye feed  http://<tailscale-ip>:7788/" ; a 127.0.0.1 URL is unreachable from his iPad
```

Every check on that machine shows up there within two seconds, newest first, with alarms in red. Proofs live in `~/.eye/feed` (last 300; `EYE_FEED` moves it). Render only synthetic or de-identified data: the feed keeps screenshots.

Pick `--focus` from the code you just wrote. It takes any CSS selector. Keep it tight, because a smaller area gives a cleaner crop and table.

## Options

- `--ref URL_OR_HTML`: the page before the change, rendered the same way. Replaces the clean-tree baseline: text dimmer than it fails, a warm tint against it fails, and its own FAILs are inherited.
- `--click SEL`, repeatable: open a menu or modal before checking.
- `--hover SEL`: check the hover state.
- `--dark`: emulate dark mode. `--viewport 390x844`: check a phone width.
- `--dark-body SEL`: apply no-mud’s 7:1 floor to body copy on a dark render. Choose a CSS selector for the copy or its prose container. Eye includes inline descendants and measures the visible text in the focused area. Add `--dark` separately when the page needs dark-mode emulation. Use the same selector on the old and new page. If the selector covers no painted body text on the current page, the check exits 2.
- `--wait-for SEL`: wait for data to load.
- `--storage-state auth.json`: logged-in apps. Create it once with `uvx playwright@1.58.0 codegen --save-storage=auth.json URL`.
- `--tokens tokens.json`: warn on colors outside the token set. A warm dark surface outside the palette fails as a wash.
- `--review --brief "dense, warm, quiet"` prepares the clean and tagged crops, measured rows, and owner's design brief for Codex. Follow **Review the pixels** below.
- `--limit N`: number of tags. Default 14.

## What the table means

- `fill A on B  dE  edge`: rendered fill, what sits behind it, separation, and the strongest border or shadow line.
- `text A on B  Lc  WCAG`: rendered text color, APCA, and WCAG.
- `FAIL BLENDED`: fills 1-10 dE apart read as one tone, and a border does not rescue them (owner ruling, see no-mud). Either step the fill to dE 10 or more, or share the parent's fill exactly and keep a visible edge of 6. Shadowed elements need that edge.
- `FAIL TEXT_DIMMER`: text more than 5% lower in WCAG contrast than the baseline render, even above the floor. With `--dark-body`, a drop at the reported precision (two decimals) fails for matching body copy.
- `FAIL DARK_BODY_CONTRAST`: measured copy selected by `--dark-body` below 7:1. Eye can inherit the finding for matching existing copy. A measured decrease still fails as `TEXT_DIMMER`. New copy must meet the floor.
- `FAIL WASH`: a warm dark surface (L under 30, chroma over 6.5) that gained 3 chroma or more against the baseline, or sits outside `--tokens`. With neither a baseline nor tokens it only warns, so an intentionally warm theme never blocks.
- `FAIL LOW_CONTRAST`: under WCAG 4.5 or Lc 40. Large text and placeholders need WCAG 3 and Lc 30.
- `FAIL DISABLED_LOOKALIKE`: an enabled button/control has a disabled style (`:disabled` or `[aria-disabled=true]`) within 1–10 dE of its enabled state (no-mud Gate C). Separate enabled and disabled states by at least 10 dE in label or fill. Controls with no disabled style at all (< 1 dE) are not failed.
- `FAIL CLIPPED`, `OVERFLOW`, `TEXT_OVERLAP`: text cut off, past its surface, or colliding.
- `FAIL DRIFT`, `UNEVEN_GAPS`, `PADDING_DRIFT`: repeated components that disagree by 1px or more.
- `warn DIMMED_TEXT`: generic text under the floor with an ancestor’s opacity below 1. Review it against no-mud. The explicit dark-body floor also applies to copy dimmed by opacity.
- `warn WEAK_CONTRAST`, `TRUNCATED`, `CSS_MISMATCH`, `OFF_TOKEN`: real, but a judgment call.
- `baseline` line: when the clean render was recorded, how much text got dimmer, and how many FAILs were inherited.

Only painted content is measured. Lines clipped by an overflow box, closed `<details>`, and elements outside their scroll container are skipped.

For `check`, exit 0 means the pixel audit has no new FAIL, exit 1 indicates a measured failure, and exit 2 means the check could not run. The visual review has its own status.

## The done gate

`eye gate` exits 0 only when no UI file changed since the last check and no check is still failing. Inherited FAILs do not block. Backend-only changes pass, and so does a directory that is not a git repo. The gate uses only the standard library, so plain `python3` runs it anywhere.

Run it by hand or from any pre-done script:

```bash
python3 ~/.agents/skills/eye/eye.py gate
```

Claude Code: add a Stop hook to a web project's own `.claude/settings.json`, not the global one. Untracked HTML or TS files in unrelated repos would block every session there. Exit 2 sends the agent back to work. After 4 identical blocks it stops blocking and asks for a human.

```json
{"hooks": {"Stop": [{"hooks": [{"type": "command", "command": "python3 ~/.agents/skills/eye/eye.py gate --hook"}]}]}}
```

Set `EYE_UI` to limit what counts as UI, such as `frontend/*,static/*`. Add `eye_out/` to `.gitignore`.

## Waivers

`.eye-allow` at the repo root holds human decisions, one per line, and a reason is required:

```text
.legal-footer | LOW_CONTRAST | reviewed 11/3, matches brand
.sidebar | * | third-party widget
```

Agents do not edit this file.

## Screenshots: SwiftUI, native, or anything without a DOM

`check` needs a browser. For other UIs, use the pixel commands:

```bash
xcrun simctl io booted screenshot shot.png
~/.agents/skills/eye/eye.py measure shot.png --ref design.png --tokens tokens.json --scale 3 --crop 0,120,390,300 --halo 24
~/.agents/skills/eye/eye.py review shot.png --ref design.png --brief "dense, warm, quiet" --scale 3
~/.agents/skills/eye/eye.py ab a.png b.png --brief "reads calmer at a glance"
```

`--scale` must equal the device pixel ratio. `--crop x,y,w,h` takes points, with `--halo` for context. Read `surfaces.blended` (panels under 10 dE from what they sit on), `surfaces.wash`, `text_dimmer` (against `--ref`, 5% rule), `layout` and `low_contrast` in the JSON. `measure` finds boxes from pixels, so it is weak on busy screens without `--ref`, and a panel too close to its parent to be found at all stays invisible.

## Review the pixels

Use the owner's signed-in ChatGPT subscription through Codex for every model judgment. For `review`, `ab`, and `check --review`, `eye.py` saves the review prompt and labeled PNGs on the machine that rendered them, with measurements where available. The prompt includes the [shared no-mud design bar](../no-mud/references/design-bar.md). A web review also includes the pre-change crop from `--ref` or a saved baseline with focus bounds. Older saved baselines still support numeric comparisons. The `review.packet` field in the JSON output and the terminal review line identify the packet.

- **Ordinary sessions and shell scripts** — Run the subscription reviewer on the packet as part of the requested review. This applies when invoking Eye from Claude Code or another agent too.

  ```bash
  ~/.agents/skills/eye/eye_codex.py /path/from/eye/packet.json
  ```

  The helper verifies the ChatGPT login on that machine and attaches the images to a Codex review with GPT-6.1 Terra. It saves the verdict in `codex-review.json` beside the packet and reuses it when the inputs match. For A/B it submits the two orders independently and compares the votes. Report the saved verdict, any tag-specific findings and the proof link.
- **Supervised OMC** — Have the managed ChatGPT-authenticated Codex worker inspect the packet with its image tool. An OMC lead passes the packet path through the session's managed work dispatch. Read the packet prompt, open its labeled images, and cite the measured tag or region for each finding. For A/B, report whether the review used independent contexts for the two orders. If a managed reviewer is unavailable, keep the packet and report its pending status.
- **Remote screenshots** — The packet paths are relative to `packet.json`. Run the review on the droplet where Eye captured the UI, or copy the entire packet directory to the machine with the intended Codex login.

`awaiting_review` means capture succeeded and the visual verdict is still pending. Keep the pixel verdict and the Codex judgment distinct in the response.

## Blind spots

- Motion, and any state you did not drive the page into.
- Canvas and WebGL content has no DOM boxes.
- A clean table means nothing drifted. Taste stays with the model and with you.
- A commit makes the next clean check the new baseline, so commit only work you would show the owner.

## Setup

Needs `uv`. Running `eye.py` builds its own environment, which works on Ubuntu's system Python, where pip is locked out. The browser build has to match the pinned Playwright:

```bash
uvx playwright@1.58.0 install chromium
```

Pixel checks run locally. Visual review requires the owner's ChatGPT login in Codex. If login, model access, or subscription allowance is unavailable, report the issue with the saved packet.
