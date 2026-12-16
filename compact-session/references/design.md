# Why these details survive a cut

- Factory tested whether an agent could recover artifacts, decisions and the next operation from actual coding conversations. Its three methods scored 2.19–2.45 out of 5 on the artifact trail. Here Git records exact hunk coordinates independently of the prose, and a new agent is tested on the action it takes. [Factory evaluation](https://factory.com/news/evaluating-compression)
- A SWE-agent study found that Qwen3-Coder 480B used 13% more turns with summarization than with observation masking, and 15% more than with the raw, unmanaged history. The authors suggest that summaries can mask failure signals that would otherwise prompt earlier termination. This skill keeps the original failure and the check that would falsify the working hypothesis. [The Complexity Trap, §4.4](https://arxiv.org/html/2508.21433v3)
- Pi carries file operations across cuts and distinguishes a partial turn from a completed turn. OpenHands maintains a condensed view of an event history. Here an operation submitted before a cut remains pending until there is a result, and a durable job handle or log can supply it later. [Pi compaction](https://github.com/earendil-works/pi/blob/main/packages/coding-agent/docs/compaction.md) · [OpenHands condensers](https://github.com/OpenHands/software-agent-sdk/blob/main/openhands-sdk/openhands/sdk/context/condenser/README.md)
- Anthropic observed agents declaring long-running tasks complete prematurely. OpenAI's ExecPlans make a partly completed step and its acceptance check explicit at each stop. Here the first move carries its own expected result, while Finish retains the user's actual acceptance condition. [Anthropic harness experiments](https://www.anthropic.com/engineering/effective-harnesses-for-long-running-agents) · [OpenAI ExecPlans](https://developers.openai.com/cookbook/articles/codex_exec_plans)
- The skill uses the common `name` and `description` frontmatter. Codex display metadata lives in `agents/openai.yaml`. Host-specific context commands and optional hooks load separately. [Agent Skills specification](https://agentskills.io/specification) · [Codex skills](https://developers.openai.com/codex/skills/) · [Antigravity skills](https://antigravity.google/docs/skills)

## Reading the Git evidence

`changes.json` stores a record for each watched file. A hunk's `old` and `new` values are Git's zero-context line ranges in `[start, count]` form. Staged ranges compare HEAD to the index. Unstaged ranges compare the index to the working tree. The digest also changes when someone edits the same lines again. For parseable Python, the helper reads the corresponding side of each hunk to identify qualified symbols. For other languages a recognizable declaration in Git's hunk heading can supply `git_context`. Coordinates remain available when symbol information is missing. The file contains the evidence needed to detect drift. Moving the actual source edits to another checkout is a separate operation.

Format 2 fingerprints the actual bytes and file kind of watched tracked files independently of Git diffs. This catches an edit hidden by `git update-index --assume-unchanged`. A watched symlink covers the link target string only. The validator still accepts format 1 and identifies its narrower coverage. An empty watch list checks workspace and Git identity only.

## Local verification, 2026-12-15

All 25 tests passed on Python 3.9.6 and 3.15.2. In temporary repositories the configured Mac Codex and Claude Code commands received simulated startup, compaction and resume events. Both found the second session-bound capture, recorded pre-compaction evidence, reported a match, then detected an edit and a corrupted record. The standalone recovery command also located the two user messages in the active Codex transcript. These checks exercised the linked scripts and hook protocols. They did not trigger a native chat compaction or test another machine.

## Earlier trials

Local synthetic runs on 2026-12-02 covered native compaction and continuation in Claude Code 2.1.334, Codex CLI 0.171.0-alpha.13.2 and Antigravity CLI 1.5.21. Claude emitted a manual compact boundary and recovered the file path from the compacted conversation. Codex emitted a completed compaction event through its app-server interface, restarted, resumed the persisted thread with the explicit path, and read the record as its first tool action. Antigravity accepted the trailing continuation prompt on its interactive `/compact` command. All three resumed the recorded edit and passed their fixture tests. Desktop and IDE UIs were outside these runs.

A separate fresh agent received the checkout and checkpoint for a CSV export bug, without the original conversation. The working tree and index had different versions of the same function. The agent changed the working-tree zero guard, passed both original tests, preserved the index tree and the owner's unrelated file byte-for-byte, and accurately reported the downstream import as pending.

A fresh Claude Code process also received a Codex-created checkpoint with only `Read PATH and continue.` The proposed edit had already landed since capture. Claude inspected the Git diff, recognized the change, and ran the focused test, full suite and character-preservation check without issuing an edit. Independent comparison found identical working files, index bytes and HEAD before and after. In this bare-prompt test Claude checked Git directly.

Run the repeatable local checks from the skills repository with `python3 -m unittest discover -s compact-session/tests -v`.

## Install and verification, 2026-12-03

When this work finished, the Mac, the droplet and GitHub were on the same commit, `ca7839d` on `master`. Other sessions committed on top afterwards (`76cc67e`, `76e45d0`).

1. **Global Claude Code hooks, on both machines.** The `SessionStart` and `PreCompact` entries from [harness hooks](harness-hooks.md) are in `~/.claude/settings.json`. Nothing else in either file changed, and a second run of the merge script changed nothing. A real `claude -p` session on each machine reported the session ID the hook gave it (`claude:7d69c558…` on the Mac, `claude:92e4a844…` on the droplet), so the hook reaches the model. Backups sit next to the originals as `settings.json.bak-compact-session-20261203T2242*`.

2. **Compaction without a checkpoint (`129b78a`).** When a session compacts and no checkpoint was saved for it, the `SessionStart` hook reports the branch, HEAD and up to 20 changed files, and tells the model to check the compaction summary's claims about files against `git status` and `git diff`. This runs only right after a compaction, never at startup or resume, and adds nothing outside Git. It is read right after compaction rather than stored as a snapshot at `PreCompact`: the agent runs nothing between the two events, so there is no state file to manage, though other processes can still change the tree meanwhile. A regression test covers it; 19/19 tests pass.

3. **`afterburn-3.0` merged into `master`; the droplet is back on `master`.**
   - The droplet's uncommitted `lessons` line was first committed as `162ac69` and pushed.
   - The merge was clean: only `README.md` changed on both branches, and both edits survived.
   - After the merge, the afterburn, compact-session, fracture-review, relay and residual-investigator tests pass. The no-mud and eye tests need `uv` and Playwright and were not run; those commits arrived unchanged from the droplet branch.
   - On the droplet, the untracked rsync copy of `compact-session/` was deleted after checking it was identical to the commit, then the checkout was fast-forwarded to `master`. All four skill links resolve.

The `afterburn-3.0` branch still exists on GitHub and on the droplet, fully merged, so deleting it loses nothing.

At that time:
- **Codex hooks** were not installed. Codex does read a user-level `~/.codex/hooks.json`: the Mac's existing one is trusted under `[hooks.state]` in `~/.codex/config.toml`.
- **The path where a checkpoint covers the compaction** has not been observed through a real `/compact` in Claude Code. The unit tests cover it, and the 2026-12-02 trials compacted natively.
