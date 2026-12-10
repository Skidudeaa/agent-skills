# Evaluation: handoff-compact (trytofly94) — 2026-11-05

Source: https://github.com/trytofly94/handoff-compact (reviewed at ff01a3c, v0.2.1, 2026-10-03)
Local clone used for review: /private/tmp/hc.hUPV/repo (temporary; re-clone if gone)

**Verdict: not adopted as-is.** Clean, small (343 lines), low-risk to trial, but mostly
redundant with afterburn + cold-read, and in one respect worse than native compaction.
Worth adopting only as a fork with the changes listed below.

## What it is

A Claude Code **mod** (not a skill). Hooks `session.compact` (`hooks/register.js:295`).
On every compaction, a tool-less `$.model.fork` writes a 9-section handoff
(goal / state+proof / in progress / next / decisions / ruled out / blocked / files / verify),
appends the last N prompts/answers, and **replaces the entire transcript with that one user
message** (`:311`). Fork returns empty -> falls back to native summary with the outline as
instructions.

Environment fit (checked 2026-11-05): CC 2.1.318 (needs >= 2.1.287 + mods enabled on
account), no PreCompact hook in `~/.claude/settings.json`, no `autoCompactWindow` set.
`bash tests/offline/run.sh` -> all passed.

## Why not as-is

- **Regression vs native compaction: no "all user messages".** Native compaction prompt
  includes an all-user-messages section (and Files/Code Sections with snippets) — from
  memory, UNVERIFIED against 2.1.318. This mod keeps only the last `keepVerbatim` (default
  10) prompts, each clipped to 1000 chars; answers clipped to 600 chars and newline-collapsed
  (`:159-160`). Labelled "verbatim"; it is truncated. Early standing constraints
  ("don't touch .claude/settings.json", "work on main") survive only if the fork chooses to
  put them in DECISIONS. That is exactly the failure that hurts long OMC sessions.
- **No validation of fork output.** Any non-empty text is accepted (`:202`). A degenerate
  handoff missing sections silently replaces the whole context. Same lesson as afterburn:
  self-graded prose is lenient.
- **Global blast radius.** Installs globally; README says hooks run in `claude -p`.
  `e.agentId` guard (`:296`) excludes in-process subagents only, not separate `claude -p`
  processes. OMC workers that load user plugins would get altered compaction. UNVERIFIED
  whether OMC worker launches load user plugins.
- **`trigger: self` is broken by design** (author admits: double summary). Ignore it.
- **Handoff files land in the wrong place.** `~/.claude/handoffs/<session-id>-<ts>.md`,
  outside any repo. My real handoffs are committed `HANDOFF-*.md` tested with cold-read;
  these would be write-only.

## What it does better

"RULED OUT" and "VERIFY command" sections are the part native compaction genuinely loses.
Already covered for important sessions by afterburn + cold-read, which ground claims in git;
this mod grounds nothing.

## Adoption path (if ever)

Fork, then:
1. `outlineFile` with a leading section:
   `0. USER DIRECTIVES: every standing instruction/constraint the user gave, verbatim, whole session.`
2. Raise/remove the 1000/600 char clips in `verbatimTail`; `keepVerbatim: 30` (max).
3. In `buildHandoff`, reject a fork reply missing any outline heading -> return null so it
   falls back to native summary (~5 lines).
4. Adapter sets `handoffDir` per repo so handoffs land next to the code.

Trial with `claude --plugin-dir <fork>` (shadows an installed copy, per-session only).
Do not install globally until OMC worker plugin loading is confirmed.
