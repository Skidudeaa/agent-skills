---
name: eye
description: Audit a rendered UI on this machine and review its tagged screenshots in the current agent session. Use for web UI changes, design comparisons, and native screenshots. Works in OMC without provider API keys.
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
6. Run it again. Exit 0 means no new FAIL and no text dimmer than before. It does not mean the design is good.

Do not claim a color, a lift, or a contrast the table contradicts. A verdict is not done until the exit code says so.

## Show the owner what you saw

Every check writes a proof page showing the whole page with the checked area boxed, the final URL and title, the number of `--focus` matches, the focused element's text, the Git branch and revision, and uncommitted UI files. It includes before, current, and coverage views plus each flagged element with its measured swatches. Paid reviews also pin model findings to their tags. Give current-session findings alongside the proof link.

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
- `--wait-for SEL`: wait for data to load.
- `--storage-state auth.json`: logged-in apps. Create it once with `uvx playwright@1.58.0 codegen --save-storage=auth.json URL`.
- `--tokens tokens.json`: warn on colors outside the token set. A warm dark surface outside the palette fails as a wash.
- `--review --brief "dense, warm, quiet"` prepares the clean and tagged crops, measured rows, and owner's design brief for visual review in this session. Follow **Review the pixels** below.
- `--limit N`: number of tags. Default 14.

## What the table means

- `fill A on B  dE  edge`: rendered fill, what sits behind it, separation, and the strongest border or shadow line.
- `text A on B  Lc  WCAG`: rendered text color, APCA, and WCAG.
- `FAIL BLENDED`: fills 1-10 dE apart read as one tone, and a border does not rescue them (owner ruling, see no-mud). Either step the fill to dE 10 or more, or share the parent's fill exactly and keep a visible edge of 6. Shadowed elements need that edge.
- `FAIL TEXT_DIMMER`: text more than 5% lower in WCAG contrast than the baseline render, even above the floor.
- `FAIL WASH`: a warm dark surface (L under 30, chroma over 6.5) that gained 3 chroma or more against the baseline, or sits outside `--tokens`. With neither a baseline nor tokens it only warns, so an intentionally warm theme never blocks.
- `FAIL LOW_CONTRAST`: under WCAG 4.5 or Lc 40. Large text and placeholders need WCAG 3 and Lc 30.
- `FAIL CLIPPED`, `OVERFLOW`, `TEXT_OVERLAP`: text cut off, past its surface, or colliding.
- `FAIL DRIFT`, `UNEVEN_GAPS`, `PADDING_DRIFT`: repeated components that disagree by 1px or more.
- `warn DIMMED_TEXT`: text under the floor only because an ancestor has opacity below 1. Reported, never blocking, as no-mud rules.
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

Use `eye.py` in Claude Code, Codex, or OMC. For `review`, `ab`, and `check --review`, Eye writes a review packet on the machine that rendered the UI. The agent running the skill completes the review in the same session.

1. Open the `packet.json` named by `review.packet` in the JSON output or by the terminal's review line. Read its prompt and open the labeled PNGs in each requested view with your image tool. Paths in the packet are relative to the packet directory. If you ran Eye over SSH, copy that directory back and inspect those PNGs locally.
2. For a UI or screenshot review, cite a measured tag, region, or the full frame for each finding. Give the visible issue and a concrete fix. For A/B, compare the versions in the supplied orders and give the reason for your preference. Attribute the judgment to the current session. Independent reviewer agreement requires independent reviews.
3. Report your verdict with the proof or screenshot. `awaiting_review` means Eye has prepared the evidence and is waiting for you to look at it. If your session cannot view the images, report that the visual review is pending and give the packet path.

Outside OMC, explicit paid Terra and Argon reviews are available through `~/.agents/skills/eye/eye_paid.py`. It accepts `review`, `ab`, and `check --review` with the same inputs. Existing scripts that expect provider answers should invoke this executable. A paid A/B run evaluates each order with each model.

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

`eye.py` runs without model API keys. Only the optional `eye_paid.py` executable uses `OPENAI_API_KEY` and `GEMINI_API_KEY`.
