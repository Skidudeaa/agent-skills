# agent-skills

My skills for coding agents. One copy lives here, and **Claude Code**, **Codex** and
**Antigravity CLI (`agy`)** read it through symlinks, so a change made on one
machine reaches every agent on every machine after a sync.

| Skill | What it does | Status |
|---|---|---|
| [trust-but-verify](trust-but-verify/SKILL.md) | Challenges consequential assumptions and unsupported completion claims before the first reply. [Hook installation](trust-but-verify/references/usage.md). | Ready |
| [`compact-session`](compact-session/SKILL.md) | Compact an in-flight coding session. Pin the interrupted operation, the next move and its expected result before using the host's native context compaction. The same record can resume work in another agent. | Ready |
| `feature-forensics` | Before changing an existing feature: work out what it was meant to do, what actually runs, and what earlier attempts tried, from code, git history and old agent sessions. | Ready |
| `code-soak` | After a task is stable, in the same session: turn what you just learned into small, proven fixes or regression guards nearby. | Ready |
| `fracture-review` | Fresh-session engineering review of a frozen change or integration boundary. Needs `fracture-review/scripts/fracture_review.py`. | Ready |
| `adjudicate` | Paid deep review through the `adjudicate` CLI (Fable over the Batch API). The CLI itself lives in the `adjudicate` repo. | Ready |
| `ambition` | Raises the bar on a task: prior art first, research the unknowns, then design ambitiously. | Ready |
| `koth` | King-of-the-hill: rival agents build the same feature; one metric picks the winner. | Ready |
| `no-mud` | UI quality bar and required proof. | Ready |
| [`eye`](eye/SKILL.md) | Audit rendered pixels with `eye.py check URL --focus SEL`. Compare with a clean-tree render or an explicit `--ref`, inspect tagged screenshots and measured colors in the proof page, and run `gate` to catch unchecked UI changes. For screenshots, use `measure`, `review`, or `ab`. Visual judgments use the owner’s signed-in ChatGPT account through `eye_codex.py` or the managed Codex worker in OMC. Requires `uv` and the Playwright 1.58.0 Chromium build for web checks. | Ready |
| [`visual-frontend`](visual-frontend/SKILL.md) | Use MiniMax M4 for frontend design and candidate patches, with the no-mud standard, Eye render proof, and independent Codex review. Runs on macOS and Linux with a MiniMax API key. | Ready |
| [`halfhull`](halfhull/SKILL.md) | Mock-first gate for UI changes bigger than one component. Three mock variants go on one board, the owner's pick is recorded as the spec, and `halfhull.py verify` measures the build against it. An edit guard locks production UI files while a pick is pending. Needs `uv` and the Playwright 1.58.0 Chromium build that `eye` uses. | Ready on macOS and the droplet (Ubuntu, as root). Trials 2026-12-10: Claude Code follows it in a repo with no setup. Codex follows it only with a pointer line: the one in `~/.codex/AGENTS.md` (added on both machines; it is per machine, not synced by this repo) or the one `halfhull.py init` puts in a repo's `AGENTS.md`. Codex must trust the edit guard once in `/hooks`. |
| `relay` | Artifact-relay orchestrator: drives a feature to verified completion through a designer/verifier handoff ledger that `relay/scripts/relay.py` enforces. | Ready |
| `moonshot` | Moonshot Charter: one structural bet, a pre-registered proof of mechanism run against the current system, an isolated prototype, a bypass, and a credible simple fix; architecture only if the predicted difference survives. | Ready |
| `phind-ui` | Dark Roast stack scaffolding for AI-assistant and operational web UI (vendor tarballs, adoption scripts). Pairs with `no-mud`. | Ready |
| `phind-ux` | Design system and interaction grammar salvaged from the Phind VS Code extension. | Ready |
| `residual-investigator` | Manual investigation doctrine and evidence compiler for omission and lifecycle bugs. | Ready |
| `audit-file-local` / `audit-file-connections` / `audit-file-resolve-unverified` | Three-step single-file audit: isolate, correlate with real app connections, resolve unverified questions into patch decisions. | Ready |
| `lessons` | Distilled catalog of hard-won lessons from past sessions; war stories in `~/.claude/lessons-archive.md`. | Ready |
| `wiki` | LLM Wiki: persistent markdown knowledge base that compounds across sessions. | Ready |
| `extract` | Surgical decomposition of a monolith source file into dependency-ordered, behavior-preserving files. | Ready |
| `plan-handoff` / `plan-build` | End a planning session with a zero-context `PLAN-<slug>.md`; start a build session from it. | Ready |
| `afterburn` | Right after a task is "done", in the same session: list three readings of the task and flag the ones that weren't built, check the done-claim against the session transcript and git (every HELD verdict needs a counter-case), run a two-way revert check on the tests, dump what you learned before it's lost, fix everything a test can prove (any size, no asking), then take one structural swing at the root cause on a local `afterburn/swing-*` branch that the agent never merges or pushes (`--no-swing` skips it), and write a record that a script checks, swing verdict included. Needs `afterburn/scripts/afterburn.py`; reads Claude Code transcripts only. | Ready, 3.0 not yet run on a real task |
| `cold-read` | Test a finished handoff: a read-only reader (`cold-reader` agent) resumes its work on paper and spot-checks its claims. Claude Code only for now. | Ready |

Evaluated third-party tools, not adopted: `handoff-compact` mod — see `EVAL-2026-11-05-handoff-compact.md`.

---

## The only two commands you need

Run them from inside the repo folder (`~/agent-skills` on the Mac, `/root/agent-skills` on the droplet).

```bash
./sync.sh                      # get the latest from GitHub and send yours up
./sync.sh "what I changed"     # same, with a note describing your change
```

```bash
./install.sh                   # connect every skill to Claude Code, agy and Codex
```

**When to run which:**

- **Sat down at a machine:** `./sync.sh`
- **Finished editing a skill:** `./sync.sh "what I changed"`
- **Added a new skill folder, or set up a new machine:** `./install.sh`

`install.sh` is safe to run any time. It skips links that are already right. If something else is in the way, it moves it to `~/.local/share/agent-skills/replaced/<time>/` and never deletes it. It moves it out of the skill folder because a leftover copy there would still load as a second copy of the skill.

---

## Setting up a new machine (once)

**Mac:**

```bash
git clone git@github.com:Skidudeaa/agent-skills.git ~/agent-skills
cd ~/agent-skills && ./install.sh
```

If the clone fails with "Permission denied (publickey)", the Mac has no GitHub
SSH key. Use this instead:

```bash
gh repo clone Skidudeaa/agent-skills ~/agent-skills
```

If `gh` is missing, install it with `brew install gh`, then run `gh auth login`.

**Droplet:** already set up at `/root/agent-skills`.

---

## Using a skill

To compact ongoing work, enter `/compact-session` in Claude Code or Antigravity, or `$compact-session` in Codex. Follow the [command for your host](compact-session/references/hosts.md). The skill saves a self-contained Markdown file under `.compact-session/` in the working tree, with exact Git evidence alongside it. A fresh agent with the same checkout can also take over with `Read <checkpoint path> and continue.` For project-specific automation, see the [hook configurations](compact-session/references/harness-hooks.md).

**Claude Code:**
- Type `/feature-forensics` followed by what you want.
- Or just describe the job, for example "fix the export button that broke after the rename". Claude picks the skill up on its own.

**Antigravity CLI:**
- Interactive: type `/feature-forensics` inside `agy`.
- One-off from the shell: `agy -p "/feature-forensics why does the export button no longer work"`
- See which skills agy loaded: `agy -p "/skills"`
- Reload after editing a skill, without restarting agy: type `/skills reload` inside `agy`.

---

## Adding a new skill

1. Make a folder named after the skill, with a `SKILL.md` inside:

   ```
   my-skill/
   └── SKILL.md
   ```

2. Start `SKILL.md` with this header. The description is what tells the agent when to use the skill, so make it specific.

   ```markdown
   ---
   name: my-skill
   description: Use when ... (say what it does and when to use it)
   ---

   # My Skill

   Steps for the agent go here.
   ```

   The folder name and `name:` must match. Keep `SKILL.md` under 24 KB, which is agy's limit. Put longer material in a `references/` folder and link to it from `SKILL.md`.

3. Connect it and share it:

   ```bash
   ./install.sh
   ./sync.sh "add my-skill"
   ```

---

## Antigravity CLI (`agy`) cheat sheet

| I want to... | Command |
|---|---|
| Install agy on a new machine (official Google installer) | `curl -fsSL https://antigravity.google/cli/install.sh \| bash` |
| Check the version | `agy --version` |
| Continue my last conversation | `agy -c` |
| Resume a specific conversation | `agy --conversation <id>` |
| List available models | `agy models` |
| Update | agy updates itself in the background; `agy update` forces it |

**Where agy keeps things:** conversations, login and settings are in `~/.gemini/antigravity-cli/`. Global skills are in `~/.gemini/config/skills/`.

**Use the official installer, not the snap.** The `snap install antigravity-cli` package is an unofficial community build. Its sandbox blocks agy from reading hidden folders such as `~/.claude` and `~/.codex`, and it has no `rg`, `sqlite3` or `jq`. The droplet was moved off the snap on 2026-10-18, and a backup of the old snap data is at `/root/archive/agy-migration-2026-10-18/`.

---

## Where things live

| Thing | Location |
|---|---|
| This repo | `~/agent-skills` (Mac), `/root/agent-skills` (droplet), private on GitHub |
| Shared skill hub (Codex and agy read it; older links point into it) | `~/.agents/skills/<skill>` → this repo |
| Claude Code skill links | `~/.claude/skills/<skill>` → this repo |
| agy skill links | `~/.gemini/config/skills/<skill>` → this repo |
| Codex skill links | `~/.codex/skills/<skill>` → this repo |
| Claude Code agents a skill ships | `~/.claude/agents/<name>.md` → `<skill>/<name>.md` in this repo (e.g. `cold-read/cold-reader.md`) |

Edit the files in this repo, never through the links' targets somewhere else. The links mean there is only one copy.

---

## When something goes wrong

**`./sync.sh` says there is a conflict.**
Both machines changed the same lines.
1. Open the file it names and look for the `<<<<<<<` and `>>>>>>>` markers.
2. Keep the version you want and delete the markers.
3. Run `git add -A && git rebase --continue`, then `./sync.sh` again.

If you'd rather give up and keep GitHub's version, run `git rebase --abort && git reset --hard origin/master`. This throws away your unsynced local edits.

**A skill doesn't show up in Claude Code or agy.**
1. Run `./install.sh`.
2. Restart the agent, or type `/skills reload` inside `agy`.
3. Check that the folder has a `SKILL.md` whose `name:` matches the folder name.

**"Permission denied" when running a script.**
Run `chmod +x install.sh sync.sh`.

**What changed recently?**
Run `git log --oneline -10`.
