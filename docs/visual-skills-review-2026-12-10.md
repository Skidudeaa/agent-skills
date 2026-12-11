# Visual skill review · December 10, 2026

Keep the four skills. They answer four decisions in one workflow. For maintenance, prioritize Eye’s proof quality, then Halfhull’s approval and fidelity checks. Keep no-mud small and authoritative. Treat MiniMax M4 as an optional author whose value depends on the candidate it produces.

## What each skill owns

| Skill | Trigger and authority | Strongest output | Boundary to keep |
| --- | --- | --- | --- |
| **no-mud** | A visual change to an owner web app. It sets the owner’s requirements for readability, surface roles, hierarchy, and controls. | A shared design bar and a required critique tied to the actual render. | Some requirements need visual judgment or a real interaction. An Eye pass alone cannot establish the owner’s design standard. [Skill](../no-mud/SKILL.md) · [Design bar](../no-mud/references/design-bar.md) |
| **Eye** | A rendered visual claim to check. It measures the pixels and DOM for a web screen and can inspect screenshots from native apps. | Tagged findings, measured swatches and layout, page and focus provenance, optional review packets for signed-in Codex. | A PASS applies to painted content in the captured state and the implemented checks. Page identity, uncaptured states, mechanics, and design judgment require their own evidence. [Skill](../eye/SKILL.md) |
| **Halfhull** | A new screen or a web layout change larger than one component. The owner chooses the composition before production edits. | One board with three structural options, an approved spec, and drift crops measured against that spec. | Fidelity is measured against the pick. Eye checks readability against the prior screen. Halfhull’s pre-edit guard applies within the checkout to tools and paths it can classify. [Skill](../halfhull/SKILL.md) |
| **visual-frontend** | The owner requests M4 or the visual frontend specialist. The calling agent owns integration and delivery. | A proposed rationale and candidate patch from a scoped brief, owning source, and optional images. | Provider availability is external. A response still needs to be integrated, rendered, and judged. Use the same approval path for an M4 proposal. [Skill](../visual-frontend/SKILL.md) |

## How agents should route a request

| Example | Route and evidence |
| --- | --- |
| Make a Save button readable | Use no-mud and Eye on the button with its neighboring surface and actual control states. Take the old capture before editing. |
| Make the dashboard feel more cohesive | Capture the existing dashboard with Eye before adding mock routes. Run Halfhull’s three variants and record the owner’s pick. After building, run Halfhull against the pick and Eye against the old dashboard. |
| Build a new screen | Use Halfhull to settle composition. Apply no-mud to the variants and final UI, and use Eye’s absolute checks for the new screen. Use judgment for any owner rule the tool cannot measure. |
| Have M4 redesign the dashboard | Run the same dashboard workflow. M4 can draft the mock variants and then produce a production candidate for the approved pick. Give M4 a bounded source slice and measure the integrated result. |
| Audit the spacing and ink in a SwiftUI screenshot | Use Eye’s `measure` or `review` with the correct pixel scale and an optional reference. Paint supplies the evidence for native screenshots. |
| Rearrange a native screen | Honor the owner’s mock-first rule with previews or design comps the owner can choose from. Eye can compare native captures. Halfhull’s automated board and fidelity tools require a web URL. |

## Changes in this revision

1. **Eye can enforce the dark body-copy floor.** Before the change a synthetic paragraph measured **6.1:1** with an Eye PASS and a weak-contrast warning. Use `--dark-body SELECTOR` to apply the **7:1** owner floor when the task affects dark body-copy readability. Matching sub-floor copy can carry forward its existing finding. The same regression tolerance applies to all text.
2. **Halfhull and Eye retain their own references.** Halfhull’s spec holds the approved mock. Eye’s baseline holds the pre-change screen. Halfhull now tells agents exactly when to capture the earlier render. Eye includes that crop in web review packets when it has `--ref` or recorded focus bounds. A saved crop follows the baseline’s bounds even when the candidate moves.
3. **One rubric reaches the author and reviewer.** no-mud owns the [design bar](../no-mud/references/design-bar.md). The M4 launcher and every Eye review mode read it directly. The former Eye rubric path resolves to the same file for existing users. Eye’s machine thresholds and coverage are documented separately in its [skill](../eye/SKILL.md).
4. **Use the measurements to decide what needs work.** Eye reports inferred spacing differences as warnings. Halfhull’s shape and drift readings point to crops for inspection. Fix differences that change readability, the approved design, or how the task works. Stop when the requested result works and the affected render holds up.

## Priorities after this revision

1. **Tie the final evidence to the requested page and state.** Check Eye’s URL, focus, and interaction state. Its optional gate tracks timestamps and warnings about page identity are shown in the proof. A recent check elsewhere can satisfy the timestamp. Use an actual wrong-page result to guide any automation of this check.
2. **Judge the choices and the live result.** Inspect the Halfhull board for meaningful options and the build for differences that affect the owner’s pick. Use M4 on a real brief when requested and judge the integrated render against the task.

## Verification

On the Mac, a Chromium smoke test rendered three Halfhull variants at 840×560 and 430×600, recorded a simulated pick, and found zero drift on the matching build. Moving the copy 60 px produced two drift regions at each size. Eye checked the matching build against the pre-change page at 840×560 and measured the copy at **6.12:1**, with `DARK_BODY_CONTRAST` and `TEXT_DIMMER`. Its review packet included the three crops. A signed-in Codex review completed and cited the same body-copy tag for a separate reading-order issue.

Moving the focus in a second fixture by 220 px kept the original crop byte-for-byte in the proof and review packet. Link checks confirmed all 16 installed Mac skill links point to this checkout. The checks also passed for Eye’s screenshot, browser, control-probe, and reviewer suites, along with the Halfhull and M4 launcher suites and all four skill frontmatter validations.

Follow-up checks confirmed that spacing differences can pass as warnings. Clipped copy and the measured 6.12:1 example still fail. Eye’s gate also accepts older saved spacing and small-delta findings and continues to block on a saved contrast regression past its tolerance.

These checks use synthetic content. The M4 launcher is tested with mocked MiniMax responses. A live authoring candidate was outside this verification.
