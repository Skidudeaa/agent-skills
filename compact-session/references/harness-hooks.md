# Optional project hooks

Use these when the same conversation should recover its checkpoint across native compaction or resume. A project can use the skill entirely by path. A new chat, a different host, or a capture made without a session ID can resume from the exact `state.md` path printed by capture.

Merge the relevant entries into the project's existing configuration. The commands below use the personal skill locations installed by this repository on macOS or Linux. Substitute an absolute path to `scripts/hook.py` for another installation. Each host runs only its own project configuration. Each command exits 0 when `hook.py` is missing: `python3` exits 2 on a missing file, and on Claude Code a `PreCompact` exit 2 blocks compaction, so a skill link left dangling by a checkout without `compact-session/` would otherwise block every compaction. The links point into the repository's working tree, so a saved edit to `hook.py` is live for the next session before any test or commit.

## Claude Code

In `.claude/settings.local.json` for a personal project setting, `.claude/settings.json` for a shared one, or `~/.claude/settings.json` for every project, merge these entries. `/hooks` is a read-only browser; add or remove entries in the JSON file. `SessionStart` reports the runtime ID at startup, after `/clear` and in a forked session, and reintroduces the matching path after resume or compaction. When no checkpoint covers a compaction, it instead reports the branch, HEAD and up to 20 changed paths, read right after compaction, so the native summary's file claims can be checked. `PreCompact` observes both manual and automatic compaction. [Claude Code hooks](https://code.claude.com/docs/en/hooks#sessionstart)

```json
{
  "hooks": {
    "SessionStart": [{
      "matcher": "^(startup|clear|fork|compact|resume)$",
      "hooks": [{"type": "command", "command": "f=\"$HOME/.claude/skills/compact-session/scripts/hook.py\"; [ ! -f \"$f\" ] || python3 \"$f\" claude", "timeout": 5}]
    }],
    "PreCompact": [{
      "hooks": [{"type": "command", "command": "f=\"$HOME/.claude/skills/compact-session/scripts/hook.py\"; [ ! -f \"$f\" ] || python3 \"$f\" claude", "timeout": 5}]
    }]
  }
}
```

## Codex

In `.codex/hooks.json` in a trusted project, or the user-level `~/.codex/hooks.json`, merge these entries into any existing ones. Use `/hooks` to review and trust the new definition; trust is recorded under `[hooks.state]` in `~/.codex/config.toml`. A local root session receives `SessionStart` with source `compact` before the next model request, including after automatic compaction. [Codex hooks](https://developers.openai.com/codex/hooks)

```json
{
  "hooks": {
    "SessionStart": [{
      "matcher": "^(startup|clear|fork|compact|resume)$",
      "hooks": [{"type": "command", "command": "f=\"$HOME/.codex/skills/compact-session/scripts/hook.py\"; [ ! -f \"$f\" ] || python3 \"$f\" codex", "timeout": 5}]
    }],
    "PreCompact": [{
      "hooks": [{"type": "command", "command": "f=\"$HOME/.codex/skills/compact-session/scripts/hook.py\"; [ ! -f \"$f\" ] || python3 \"$f\" codex", "timeout": 5}]
    }]
  }
}
```

## Antigravity

In `.agents/hooks.json`, merge this named hook for the App, CLI or IDE. `SessionStart` runs once for a new conversation and supplies its `conversationId`. Antigravity's published event list has no compaction event or resume-specific trigger. For a current conversation use `/compact Read PATH and continue.` with the actual path when continuation is wanted. This config uses only the session-start event. [Antigravity hooks](https://antigravity.google/docs/hooks) · [Antigravity compact](https://antigravity.google/docs/commands/compact)

```json
{
  "compact-session": {
    "SessionStart": [{"type": "command", "command": "f=\"$HOME/.gemini/config/skills/compact-session/scripts/hook.py\"; [ ! -f \"$f\" ] || python3 \"$f\" antigravity", "timeout": 5}]
  }
}
```

## Bind a capture to this conversation

When saving, include the exact `--session-id` value supplied by the startup hook. It combines a host name and an opaque runtime ID, for example `--session-id claude:abc123`. The lookup requires that ID and the same worktree root and selects the newest matching `meta.json` by capture time. An ambiguous time, an unrelated session, a different worktree, or a sessionless record supplies no path. The hook never opens a chat transcript or calls a model. To find and validate a lost path from the receiving checkout, run `python3 "$SKILL_DIR/scripts/validate_state.py" --session-id "$SESSION_ID"` with the exact hook value. The first output line gives the path if a unique match exists. On repeat saves, supply the current ID again alongside `--prior`. Use `--unbound` only for a deliberate handoff by path. An unbound save leaves any older bound checkpoint discoverable by its original session.

On Claude Code and Codex, `PreCompact` captures the current branch, HEAD, and the staged and unstaged hunk evidence for the original watch list. It atomically publishes the observation time, trigger and resulting evidence in `precompact.json` beside the matching checkpoint. This file describes the latest pre-compaction observation. `changes.json` describes the checkout when the agent wrote **Now** and **Next**.

For a matched record, the session-start hook runs `validate_state.py --check-resume` against the original capture. It gives the agent the checkpoint path, the result (match, drift or error), and the command for a manual recheck. A two-second validation timeout returns a retry instruction and allows the session to proceed. A match covers only the compared evidence. Live jobs, unobserved external state and later user instructions still need to be checked when they affect the next move.

## Automatic compaction without a saved record

A hook cannot deduce the task's next action from Git. [Claude Code PreCompact](https://code.claude.com/docs/en/hooks#precompact) accepts plain-text summary instructions, so the hook asks the native compactor to retain user corrections, permission limits, pending operations and the next action. [Codex PreCompact](https://developers.openai.com/codex/hooks/#precompact) ignores plain text, so the Codex command stays silent. Neither creates a Markdown record on its own.

On `SessionStart(compact)` without a matching checkpoint, Git status uses two positions. `M.` is staged, `.M` is unstaged, `MM` is both and `??` is untracked. Untracked directories can appear as a single entry.

When the host supplies an absolute transcript path, the post-compaction message also gives an optional `recover.py` command. Use it only if the summary has lost user steering. The command reads the indicated local file, checks the session ID and prints up to three recent user text entries as historical context, capped at 2,000 characters each with truncation flags. It never saves a transcript copy. Messages may contain private details. Keep them within the task and omit sensitive details from the checkpoint. Transcript formats can change and some hosts omit the path. Missing history or a truncated instruction is a gap to reconcile before acting.

## Optional project instructions

These two lines are optional project instructions for `AGENTS.md`. If your Claude Code project already has a root `CLAUDE.md`, it can import the shared file with a line containing `@AGENTS.md`. Claude Code also supports putting the two lines directly in `CLAUDE.md`. [Claude project instructions](https://code.claude.com/docs/en/memory#share-one-file-with-other-coding-tools)

```text
Before compacting an active coding task, use compact-session to record the exact operation, evidence, and first next action. Include the session ID supplied by the project hook when available.
On continuation, read the checkpoint identified for this conversation, verify its assumptions against current state, and take the first still-authorized action. Honor recorded waits and later user instructions.
```
