# Running Trust but Verify

The hook adds one text-only check before the reply. It runs on the first shell, native file-edit, or plan event, as well as on a recognized audit or plan request or in plan mode. You can also request it directly with `$trust-but-verify` in Codex or `/trust-but-verify` in Claude Code.

The agent considers one assumption that could change the outcome or the user's next action. It uses the evidence already in the turn and incorporates any material correction into its first answer.

From the checkout on macOS or Linux (after running `./install.sh` so `~/.agents/skills/trust-but-verify` is linked), register either or both hosts with Python 3.9+. The installer points through `~/.agents/skills/trust-but-verify/scripts/hook.py` with a missing-file guard and automatically migrates stale checkout paths:

~~~sh
python3 ~/.agents/skills/trust-but-verify/scripts/install_hooks.py codex
python3 ~/.agents/skills/trust-but-verify/scripts/install_hooks.py claude
~~~

Codex asks you to trust new registrations in `/hooks`. Start a fresh session to load the settings. To remove the hook, remove the entries that run `trust-but-verify/scripts/hook.py` from `~/.codex/hooks.json` or `~/.claude/settings.json`.

The check uses evidence the agent already has. The hook adds context to the active turn and uses `Stop` to clear its temporary state. [Codex hooks](https://learn.chatgpt.com/docs/hooks) · [Claude Code hooks](https://code.claude.com/docs/en/hooks)
