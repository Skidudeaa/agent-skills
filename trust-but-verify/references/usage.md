# Running Trust but Verify

The hook runs automatically at the end of a turn with a shell command, file-edit event, plan, or recognized audit request. It asks the agent to challenge the assumption that matters most in one text-only pass. It includes up to four 96-character first-line previews of the agent's recent shell commands and their available exit codes. It retains an earlier known failure if the recent commands show none. An exit of `null` means the host supplied no numeric code. The hook discards the trace when it delivers the check.

From the checkout on macOS or Linux, register either or both hosts with Python 3.9+.

~~~sh
python3 trust-but-verify/scripts/install_hooks.py codex
python3 trust-but-verify/scripts/install_hooks.py claude
~~~

Codex asks you to trust new registrations in `/hooks`. Start a fresh session to load the settings. To remove the hook, remove the entries that run `trust-but-verify/scripts/hook.py` from `~/.codex/hooks.json` or `~/.claude/settings.json`.

During the check, the hook denies every tool call the host sends to `PreToolUse`. Codex handles some tools, including hosted web search, outside that event. For those tools the text-only instruction is the safeguard. [Codex hook coverage](https://learn.chatgpt.com/docs/hooks#tool-coverage) · [Claude Code hooks](https://code.claude.com/docs/en/hooks)
