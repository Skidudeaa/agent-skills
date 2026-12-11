---
name: halfhull
description: Mock-first gate for UI work. Use before any UI change bigger than one component - redesigning, restyling, rearranging, making a screen "more cohesive", or building a new screen or page - and whenever the user says "halfhull", "mock it first", or asks for comps or variants. Builds three full-screen mock variants, puts them on one board for the user to pick from, records the pick as the spec, then measures the build against it. Use it even when the user describes the change in words only; do not start editing production UI files without it.
---

# Halfhull

A shipwright carved a half-hull model so the owner could agree to the shape
before any timber was cut, then built the ship to lines lifted off that model.
This skill does the same for a screen: the user approves a mock, the mock
becomes the spec, and the build is measured against it.

Why it exists: the user can direct small changes precisely but cannot easily
put the overall composition and feel of a screen into words. A mock is how they
find out whether you understood. Skipping it means building on a guess, and
agreeing in prose ("sure, I'll make it more cohesive") proves nothing.

Small tweaks to a single component skip this skill. It covers web screens:
anything with a URL.

Halfhull compares the build with the mock the user approved. [no-mud](../no-mud/SKILL.md) sets the visual bar for both. [Eye](../eye/SKILL.md) measures the build for visual regressions against the pre-change screen. When the user requests [visual-frontend](../visual-frontend/SKILL.md), M4 may draft the variants and the approved build. The user still picks the mock.

## The tool

One script keeps the gate's state, so every step is a command. Run it as
written; `python3` in front works too.

    ~/.agents/skills/halfhull/halfhull.py <command>

| Command | When |
|---|---|
| `init` | First use in a repository |
| `board <screen> <url with {v}>` | The three mocks exist. Captures them and writes the page the user picks from |
| `approve <screen> <a\|b\|c>` | The user named a variant |
| `verify <screen> <build-url>` | The build is up. Captures it like the mock and reports the drift |
| `accept <screen>` | The user accepted the build |
| `drop <screen>` | The user abandoned the mock |
| `status` | Where every screen stands |

## First use in a repository

Run this anywhere inside the repository; it sets up at the git root, where the
gate keeps its state. It is safe to run again and never replaces a file's
contents.

    ~/.agents/skills/halfhull/halfhull.py init

It adds `DESIGN.md` if the repo has none, git-ignores `.halfhull/`, adds a
one-line pointer to `AGENTS.md` and `CLAUDE.md`, and registers the edit guard
in `.claude/settings.json` and `.codex/hooks.json`. Tell the user that Codex
needs the new hook trusted once in `/hooks`. If `DESIGN.md` was just created,
tell the user its two Direction lines are a starting guess for them to correct.

## The gate

0. **Capture the existing screen with Eye before creating or wiring mock routes.** Follow [no-mud’s proof steps](../no-mud/SKILL.md#rendered-proof) for the affected states and viewports. Reuse each check’s output directory and options after building. If the UI tree is already dirty, preserve the last known pre-change screen as an explicit `--ref`. A new screen starts with Eye’s absolute checks.

1. **Hard stop.** Make no edits to production UI files until the user approves
   a mock. Once a board exists the edit guard enforces this: edits to UI files
   outside `mockups/` are refused until the user picks or drops.

2. **Comps, only on request.** When the user asks for "comps" or a new visual
   direction, produce 3 image comps from their screenshot. They differ in
   layout geometry and density, never only in color, and they keep every
   existing field and control. Use the image generation available in the session.
   When it is unavailable, continue to step 3. Comps guide the rendered mock that the user will approve.

3. **Mock, the default entry point.** Build 3 full-screen variants at
   `/mockups/<screen>/{a,b,c}`. Register that route only when the app runs in
   dev mode, so it never ships. If the app has no dev mode to hide it behind
   (a static site), keep the mocks in `.halfhull/mockups/<screen>/`, which is
   git-ignored, and serve that folder yourself. Use the app's real components, tokens and
   realistic data, because placeholder content makes every layout look fine.
   Each variant takes a different structural position (grouping, density,
   hierarchy). Then put them on the board, with one line of tradeoff each:

       ~/.agents/skills/halfhull/halfhull.py board <screen> "http://localhost:5173/mockups/<screen>/{v}" \
         --tradeoff a="..." --tradeoff b="..." --tradeoff c="..."

   Read its `looked at` lines first: a login page or an error page there means
   nothing below counts. It then compares the layouts. Recolors do not count:
   if it prints `SAME SHAPE` for a pair, replace one of the two and run it
   again. It writes one self-contained page, `.halfhull/<screen>/board.html`,
   with the three variants side by side at every viewport.

   Show the user the board where they can see it. On their Mac, `open` it. On
   a server, serve the folder over the tailnet the way no-mud's proof step 5
   says and give them the URL. Reply with the board and the three tradeoffs,
   then stop and wait.

   If the user asks for a change to a variant instead of picking, edit the
   mock and run `board` again.

4. **Record the pick.** Only after the user names a variant in their own
   words:

       ~/.agents/skills/halfhull/halfhull.py approve <screen> <a|b|c>

   It copies the captures the user looked at to `docs/halfhull/<screen>/` with
   a `spec.json` (variant, URL, tradeoffs, capture settings). Commit that
   folder. It is the spec, and it outlives the scratch route.

5. **Build.** Implement only the approved variant in production files. Follow
   `DESIGN.md` and never do anything on its ban list. no-mud's bar applies.

6. **Verify, 2 fix passes at most.**

       ~/.agents/skills/halfhull/halfhull.py verify <screen> <build-url>

   It captures the build with the settings stored in the spec, so mock and
   build are always captured the same way. It reports numbered drift regions,
   each with a reason and a crop: mock on the left, build on the right, full
   size. A region is a wrong surface, content out of place, ink in the wrong
   colour, a line of type or a control at the wrong size, or spacing that
   pushed what follows up or down. Anything the build adds past the end of the
   mock is compared too. Open the crops, not the full pages. A full-page image
   is scaled down when you read it and hides exactly the drift you are looking
   for. Exit 1 means drift; exit 2 means the capture could not run.

   Compare layout geometry, grouping, spacing rhythm, token use and missing
   states. Fix real drift. Ignore different copy, sub-pixel and font-rendering
   differences; chasing them wastes the user's time. The tool counts the fix
   passes (reading an unchanged build again is free) and says when both are
   used. Then report what still differs, with
   the crops, and stop. The user makes the final call on feel.

   Report Halfhull drift against the approved mock and Eye results against
   the pre-change screen. For a new screen, report the absolute Eye results.
   Inspect the build with no-mud for hierarchy and states outside the captures.
   Small changes in tone or type size and behavior such as hover, focus, and
   motion need their own evidence.

7. **Clean up.** After the user accepts the build:

       ~/.agents/skills/halfhull/halfhull.py accept <screen>

   Then delete the mocks: `/mockups/<screen>/` and its route, or
   `.halfhull/mockups/<screen>/`.

8. **Ban-list ratchet.** When the user rejects a variant or criticizes a mock,
   distill the mistake into one general rule and add it to the ban list in
   `DESIGN.md`. If it overlaps or contradicts an existing line, edit that
   line. This is how the user's taste gets written down without them writing
   a manifesto.

## Capture options

`board` takes these and the spec remembers them; `verify` reuses them.

- `--state FILE` or `HALFHULL_STATE`: saved login for screens behind
  authentication. Without it the capture shows the login page. Create it once,
  signing in by hand in the window that opens:
  `uvx playwright@1.58.0 codegen --save-storage=.halfhull/auth.json <login-url>`.
  The file holds live session cookies. Never commit it.
- `--viewports`: defaults to `"desktop:1440x900 tablet:1366x1024"`. Add
  `phone:390x844` when the screen is used on a phone.
- `--wait-for SELECTOR`: for data that arrives late.

A screen that scrolls inside a pane (an app shell) is captured whole: the tool
grows the window until the pane shows everything and prints `expanded`. If it
prints `WARNING ... NOT in the capture`, part of the screen is missing from the
image; say so when you report.

The browser is the pinned Playwright build that eye uses. Once per machine:

    uvx playwright@1.58.0 install chromium

On a headless Linux server add `--with-deps`, as root. If a command fails,
read its error and fix the cause; do not skip step 6.

## The edit guard

`init` registers `halfhull.py guard` as a pre-edit hook for Claude Code and
Codex. It does three things and nothing else:

- While a board waits for the user's pick, it refuses edits to UI files
  that are not in a `mockups` folder or the `.halfhull/` scratch folder. The
  refusal says how to proceed.
- With no gate open, it reminds you of this skill once per session, on the
  first UI file you edit.
- While you build an approved variant, it stays silent.

It reads the editing tools and shell commands. For the shell its rule is
blunt on purpose: a redirect into a UI file, or any command that is not
plainly read-only and names one (`cp`, `mv`, `git checkout`, `sed -i`, a
one-line script), counts as an edit. Reading, diffing and staging stay open.
A script that writes files without naming them is invisible to it, and you
can close the gate yourself with `drop` or `approve`; neither is yours to do
without the user's word. It lets everything through if it cannot run.
`HALFHULL_UI` narrows what counts as a UI file, for example
`frontend/*,static/*`.

## Files this skill keeps in a repository

- `DESIGN.md` - direction and the ban list.
- `docs/halfhull/<screen>/` - approved mock PNGs and `spec.json`, committed.
- `.halfhull/` - boards, scratch captures, verify proof, gate state and any
  saved login. It ignores itself in git, because the login file holds live
  session cookies.
- `.claude/settings.json`, `.codex/hooks.json` - the edit guard registration.
