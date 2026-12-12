---
name: visual-frontend
description: Design and implement frontend work with MiniMax M4 when the owner asks for M4 or the visual frontend specialist. Use no-mud for the visual standard and Eye for measured render proof and independent Codex review.
---

# Visual frontend specialist

MiniMax M4 proposes the design and writes the candidate patch. The calling agent integrates and renders it in the app. [Halfhull](../halfhull/SKILL.md) records the owner’s choice on changes bigger than one component. M4 and the independent signed-in [Eye](../eye/SKILL.md) reviewer receive the same [no-mud design bar](../no-mud/references/design-bar.md).

## Start from the working UI

Read [no-mud](../no-mud/SKILL.md) and [Eye](../eye/SKILL.md). Identify the real page, primary action, target viewport and state, and the files that own the interface. For an existing screen, capture the Eye baseline before editing or wiring mock routes. Save a stable reference when the working tree is dirty. Resolve Eye’s page identity, focus count, and alarms before using its results. For a redesign, restyle, rearrangement, or new screen bigger than one component, follow [Halfhull](../halfhull/SKILL.md). Ask M4 for the three dev-only mock variants first and for a production patch after the owner picks one.

## Give M4 a bounded slice

Write a brief with the user's task, real screen constraints, the owning files or tokens, representative states and target viewports. Include the source needed for an actionable patch and the measured tags that point to the problem. Attach the clean baseline and, if the tags matter, the tagged crop. For a new screen, attach an approved visual reference when available. Use synthetic or de-identified UI data. Share only source and images authorized for the MiniMax run. Keep credentials, storage state and live patient records out of the brief.

Run the launcher from the skill folder or by absolute path. Each image flag is optional and repeatable.

```bash
python3 ~/.agents/skills/visual-frontend/author.py "$brief" \
  --image "$clean_crop" --image "$tagged_crop" > "$run_dir/m4.json"
```

The Python launcher sends the brief, the design rubric and the supplied images directly to MiniMax's API. It streams the response internally and prints one JSON object after M4 finishes. Read `output` in that object. If M4 needs more source, supply the missing excerpt and rerun. Check a returned patch against the actual files and integrate it in the project's normal frontend path. Preserve the user's workflow and resolve any changes in the owning layer. Keep the requested depth and reading order visible at normal size.

The default completion limit is 131,072 tokens. Use `--max-completion-tokens` to set a limit from 1 to 262,144. If M4 stops with `length`, keep the brief intact and retry with `--max-completion-tokens 262144`. At that maximum, split the work into separate patches while preserving the requested features. The launcher discards incomplete output and never retries automatically.

On macOS and Linux, the launcher reads `MINIMAX_API_KEY` or the owner-only file at `~/.config/visual-frontend/minimax-api-key`. The MiniMax API key applies to authoring. Eye's existing ChatGPT sign-in applies to independent review. The launcher checks the effective model in the API response. If M4 is unavailable, report the provider error with the candidate still pending. [MiniMax API documentation](https://platform.minimax.io/docs/api-reference/text-chat-openai)

## Prove the result in the browser

Run Eye against the pre-change screen with the same focus, viewport, and interaction state. Apply `--dark-body` when the task affects body-copy readability on a dark screen. For a new screen, run the absolute checks. Use a separate output folder per viewport or state when several are relevant. If Halfhull applies, compare the build with the approved mock. Inspect the affected controls and content at actual size against the owner’s design bar.

For the independent judgment, add `--review` and a short brief with the task and intended reading order. For example, on an existing screen in its default state:

```bash
~/.agents/skills/eye/eye.py check "$candidate" --ref "$baseline" --focus "$selector" \
  --viewport "$viewport" --out "$run_dir/desktop-default" --review --brief "$review_goal"
~/.agents/skills/eye/eye_codex.py "$packet"
```

Use the packet path printed by Eye. Inspect the proof image and the saved Codex findings. Send material findings back to M4 with the relevant crop and source, then rerun the affected check after integrating a correction. Stop once the task works, the request’s requirements are met, and the affected render holds up.

Give the owner the page and state, the final proof, and the independent review's material findings. Note any remaining issue or unverified state that could change their decision.
