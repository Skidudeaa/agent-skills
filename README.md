# agent-skills

My skills for coding agents. One copy lives here, and **Claude Code**, **Codex** and
**Antigravity CLI (`agy`)** read it through symlinks, so a change made on one
machine reaches every agent on every machine after a sync.

| Skill | What it does | Status |
|---|---|---|
| [`trust-but-verify`](trust-but-verify/SKILL.md) | Challenges consequential assumptions and unsupported completion claims before the first reply. [Hook installation](trust-but-verify/references/usage.md) (uses portable `~/.agents/skills/...` path). | Ready |
| [`compact-session`](compact-session/SKILL.md) | Compact an in-flight coding session. Pin the interrupted operation, the next move and its expected result before using the host's native context compaction. The same record can resume work in another agent. | Ready |
| [`feature-forensics`](feature-forensics/SKILL.md) | Before changing an existing feature: work out what it was meant to do, what actually runs, and what earlier attempts tried, from code, git history and old agent sessions. | Ready |
| [`code-soak`](code-soak/SKILL.md) | Manual warm-context surgical harvest (`disable-model-invocation: true`) after a task is stable: turn learned causal knowledge into tightly bounded, proven adjacent fixes or regression guards without committing or persisting notes. | Ready |
| [`fracture-review`](fracture-review/SKILL.md) | Fresh-session engineering review of a frozen change or integration boundary. Uses `fracture-review` (installed into `~/.local/bin/` by `./install.sh`). | Ready |
| [`adjudicate`](adjudicate/SKILL.md) | Paid deep review through the `adjudicate` CLI (Fable over the Batch API). The CLI itself lives in the `adjudicate` repo. | Ready |
| [`ambition`](ambition/SKILL.md) | Prior-art-first design mandate: find the formal prior art first, research unknowns from primary sources, reject median first-pass proposals. | Ready |
| [`unreasonable`](unreasonable/SKILL.md) | They did it yesterday with exactly what you have. You saw ten seconds. You’re already behind. Find the method, beat the result and prove it. Rate the before and after in `~/.local/state/unreasonable/outcomes.md` and tally your calls with `python3 ~/.agents/skills/unreasonable/scripts/outcome.py`. | Ready |
| [`koth`](koth/SKILL.md) | King-of-the-hill: rival agents build the same feature; one metric picks the winner. | Ready |
| [`no-mud`](no-mud/SKILL.md) | Owner’s visual standard and proof discipline. Its [design bar](no-mud/references/design-bar.md) is shared by M4 authoring and Eye review. | Ready |
| [`eye`](eye/SKILL.md) | Rendered pixel and DOM checks with tagged proof. Set `--dark-body SEL` for the 7:1 dark body-copy floor. Visual review uses the owner’s signed-in ChatGPT account. Requires `uv` and Playwright 1.58.0 Chromium. | Ready |
| [`visual-frontend`](visual-frontend/SKILL.md) | MiniMax M4 authoring when requested. Produces a candidate patch for the calling agent to integrate and render. Runs on macOS and Linux with a MiniMax API key and provider access. | Available subject to MiniMax access |
| [`halfhull`](halfhull/SKILL.md) | Mock-first gate for UI changes bigger than one component. Three mock variants go on one board, the owner's pick is recorded as the spec, and `halfhull.py verify` measures the build against it. An edit guard locks production UI files while a pick is pending. Needs `uv` and the Playwright 1.58.0 Chromium build that `eye` uses. | Ready on macOS and the droplet (Ubuntu, as root). Trials 2026-12-10: Claude Code follows it in a repo with no setup. Codex follows it only with a pointer line: the one in `~/.codex/AGENTS.md` (added on both machines; it is per machine, not synced by this repo) or the one `halfhull.py init` puts in a repo's `AGENTS.md`. Codex must trust the edit guard once in `/hooks`. |
| [`relay`](relay/SKILL.md) | Artifact-relay orchestrator: drives a feature to verified completion through a designer/verifier handoff ledger that `~/.agents/skills/relay/scripts/relay.py` enforces. | Ready |
| [`moonshot`](moonshot/SKILL.md) | Moonshot Charter: one structural bet, a pre-registered proof of mechanism run against the current system, an isolated prototype, a bypass, and a credible simple fix; architecture only if the predicted difference survives. | Ready |
| [`frontier`](frontier/SKILL.md) | For a new model release: finds where earlier models gave up in a project, picks one hard target, pushes until two different approaches fail, and logs the limit in `FRONTIER.md`. Works in its own worktree. Start with `/goal /frontier` in Claude Code or `$frontier` in Codex. | Ready |
| [`phind-ui`](phind-ui/SKILL.md) | Dark Roast stack scaffolding for AI-assistant and operational web UI (vendor tarballs, adoption scripts, plus standalone non-Dark-Roast fallback in `references/standalone-fallback.md`). Pairs with `no-mud` and `eye`. | Ready |
| [`residual-investigator`](residual-investigator/SKILL.md) | Manual investigation doctrine and evidence compiler (`casefile`, `bullseye`, `residual-lab` installed into `~/.local/bin/` by `./install.sh`) for omission and lifecycle bugs. | Ready |
| [`audit-file`](audit-file/SKILL.md) | Read one file in isolation and find concrete failure paths or removable complexity. Use `audit-file <path> full` for all three passes in one report. Also accepts `local`, `connections` and `resolve`. The default is `local`. | Ready |
| [`audit-file-connections`](audit-file-connections/SKILL.md) | Check findings and proposed fixes against actual callers and consumers. Retract false positives and surface failures visible only across files. | Ready |
| [`audit-file-resolve`](audit-file-resolve/SKILL.md) | Settle open audit questions against current source. Separate safe cleanup, behavior changes and blocked work in one ranked plan. All three passes are read-only. | Ready |
| [`lessons`](lessons/SKILL.md) | Distilled universal catalog of hard-won lessons from past sessions; project-specific ops notes in `lessons/references/project-ops.md`; full war stories in `~/.claude/lessons-archive.md`. | Ready |
| [`extract`](extract/SKILL.md) | Surgical decomposition of a monolith source file into dependency-ordered, behavior-preserving files. | Ready |
| [`plan-handoff`](plan-handoff/SKILL.md) / [`plan-build`](plan-build/SKILL.md) | End a planning session with a zero-context `PLAN-<slug>.md`; start a build session from it (`disable-model-invocation: true`). | Ready |
| [`afterburn`](afterburn/SKILL.md) | Hostile post-completion audit in the same session: three task readings, done-claim prosecution against Claude Code's transcript and git (HELD requires a counter-case), two-armed revert check, hot-context dump, test-proven fixes, one isolated `afterburn/swing-*` structural swing (`--no-swing` skips it), and a machine-linted record. Needs `~/.agents/skills/afterburn/scripts/afterburn.py`. | Ready, 3.0 not yet run on a real task |
| [`cold-read`](cold-read/SKILL.md) | Test a finished handoff: a read-only reader (`cold-reader` agent) resumes its work on paper and spot-checks its claims. Claude Code only for now. | Ready |

Historical handoffs and evaluation logs live under `docs/archive/`.

---

## The only two commands you need

Run them from inside the repo folder (`~/jan25/agent-skills` on the Mac, `/root/agent-skills` on the droplet).

```bash
./sync.sh                      # get the latest from GitHub and send yours up
./sync.sh "what I changed"     # same, with a note describing your change
```

```bash
./install.sh                   # connect every skill, subagent, and ~/.local/bin CLI wrapper
```

**When to run which:**

- **Sat down at a machine:** `./sync.sh`
- **Finished editing a skill:** `./sync.sh "what I changed"`
- **Added, removed, or renamed a skill folder, or set up a new machine:** `./install.sh`

`install.sh` is safe to run any time. It skips links that are already right, prunes dangling links for skills removed from this repo, and installs `~/.local/bin/` wrappers for bundled CLIs (`fracture-review`, `casefile`, `bullseye`, `residual-lab`). If something unrelated is in the way, it moves it to `~/.local/share/agent-skills/replaced/<time>/` and never deletes it.

---

## Setting up a new machine (once)

**Mac:**

```bash
git clone git@github.com:Skidudeaa/agent-skills.git ~/jan25/agent-skills
cd ~/jan25/agent-skills && ./install.sh
```

If the clone fails with "Permission denied (publickey)", the Mac has no GitHub
SSH key. Use this instead:

```bash
gh repo clone Skidudeaa/agent-skills ~/jan25/agent-skills
```

If `gh` is missing, install it with `brew install gh`, then run `gh auth login`.

**Droplet:** already set up at `/root/agent-skills`.

---

## Using a skill

To compact ongoing work, enter `/compact-session` in Claude Code or Antigravity, or `$compact-session` in Codex. Follow the [command for your host](compact-session/references/hosts.md). The skill saves a self-contained Markdown file under `.compact-session/` in the working tree, with exact Git evidence alongside it. A fresh agent with the same checkout can also take over with `Read <checkpoint path> and continue.` The [optional hooks](compact-session/references/harness-hooks.md) can recover a lost checkpoint path by session ID. After automatic compaction without a checkpoint, they report Git state and can offer a read-only command to recover recent user instructions from that conversation.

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

   The folder name and `name:` must match. Keep `SKILL.md` under 24 KB, which is agy's limit. Put longer material in a `references/` folder and link to it from `SKILL.md`. Reference bundled scripts via `~/.agents/skills/<skill>/...` so moving the repo checkout never breaks commands or hooks.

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
| This repo | `~/jan25/agent-skills` (Mac), `/root/agent-skills` (droplet), private on GitHub |
| Shared skill hub (portable path used by scripts & hooks) | `~/.agents/skills/<skill>` → this repo |
| Claude Code skill links | `~/.claude/skills/<skill>` → this repo |
| agy skill links | `~/.gemini/config/skills/<skill>` → this repo |
| Codex skill links | `~/.codex/skills/<skill>` → this repo |
| Claude Code agents a skill ships | `~/.claude/agents/<name>.md` → `<skill>/<name>.md` in this repo (e.g. `cold-read/cold-reader.md`) |
| Bundled CLI wrappers | `~/.local/bin/{fracture-review,casefile,bullseye,residual-lab}` → `~/.agents/skills/...` |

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
3. Check that the folder has a `SKILL.md` whose `name:` matches the folder name and stays under 24 KB.

**"Permission denied" when running a script.**
Run `chmod +x install.sh sync.sh`.

**What changed recently?**
Run `git log --oneline -10`.
