---
name: visual-frontend
description: Design and implement frontend work with MiniMax M4 when the owner asks for M4 or the visual frontend specialist. Use no-mud for the visual standard and Eye for measured render proof and independent Codex review.
---

# Visual frontend specialist

MiniMax M4 proposes the design and writes the candidate patch. The calling agent handles integration, renders the actual page and drives its states. [halfhull](../halfhull/SKILL.md) gates layout on changes bigger than one component, [no-mud](../no-mud/SKILL.md) sets the visual bar, and [eye](../eye/SKILL.md) measures the result (including all no-mud gates) and submits screenshots for independent review through the owner's signed-in Codex account.

## Start from the working UI

Read [no-mud](../no-mud/SKILL.md) and [Eye](../eye/SKILL.md). If the task redesigns, restyles, rearranges, or creates a screen bigger than one component, enter through [halfhull](../halfhull/SKILL.md) first — M4 can draft the three mock variants at `/mockups/<screen>/{a,b,c}` and then implement the owner's approved pick; do not edit production UI files while a Halfhull pick is pending. Identify the user's task, the real page and primary action, the target viewport and state, and the files that own the interface. For an existing screen, capture the baseline before editing. Save a stable reference when the working tree is dirty. Resolve Eye's page identity, focus count and alarms before using its results. For a new screen, audit the prospective render against the absolute visual bar.

## Give M4 a bounded slice

Write a brief with the user's task, real screen constraints, the owning files or tokens, representative states and target viewports. Include the source needed for an actionable patch and the measured tags that point to the problem. Attach the clean baseline and, if the tags matter, the tagged crop. For a new screen, attach an approved visual reference when available. Use synthetic or de-identified UI data. Share only source and images authorized for the MiniMax run. Keep credentials, storage state and live patient records out of the brief.

Run the launcher from the skill folder or by absolute path. Each image flag is optional and repeatable.

```bash
python3 ~/.agents/skills/visual-frontend/author.py "$brief" \
  --image "$clean_crop" --image "$tagged_crop" > "$run_dir/m4.json"
```

The Python launcher sends the brief, the design rubric and the supplied images directly to MiniMax's API. Read `output` in the resulting JSON. If M4 needs more source, supply the missing excerpt and rerun. Check a returned patch against the actual files and integrate it in the project's normal frontend path. Preserve the user's workflow and resolve any changes in the owning layer. Keep the requested depth and reading order visible at normal size.

On macOS and Linux, the launcher reads `MINIMAX_API_KEY` or the owner-only file at `~/.config/visual-frontend/minimax-api-key`. The MiniMax API key applies to authoring. Eye's existing ChatGPT sign-in applies to independent review. The launcher checks the effective model in the API response. If M4 is unavailable, report the provider error with the candidate still pending. [MiniMax API documentation](https://platform.minimax.io/docs/api-reference/text-chat-openai)

## Prove the result in the browser

Run Eye with the same reference, focus, viewport and relevant interaction states (`eye check` enforces the full no-mud bar: surface separation, text contrast & 5% ratchet, warm wash, and disabled-control distinction). Use a separate output folder per viewport or state. Inspect the before and after at actual size, including controls, task-critical text and narrow layouts. Apply no-mud's owner-defined visual bar wherever judgment goes beyond pixel checks.

For the independent judgment, add `--review` and a short brief with the task and intended reading order. For example, on an existing screen in its default state:

```bash
~/.agents/skills/eye/eye.py check "$candidate" --ref "$baseline" --focus "$selector" \
  --viewport "$viewport" --out "$run_dir/desktop-default" --review --brief "$review_goal"
~/.agents/skills/eye/eye_codex.py "$packet"
```

Use the packet path printed by Eye. Inspect the proof image and the saved Codex findings. If a material issue surfaces, send the failing tags or crops back to M4 with the relevant source, integrate the correction and rerun the affected checks.

Give the owner the actual page and state, the rendered before and after, the proof link, the measured verdict, what the independent review found, and any unverified states. Preserve the `proof` line from Eye. A candidate with pixel passes still needs visual judgment.
