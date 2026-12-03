# Compact in the current chat

Substitute the actual saved path for `PATH` in every user-facing command. Use the shortest unambiguous path and quote paths with spaces in the prose instruction. If the user asked only to prepare a checkpoint, stop after saving it.

| Host | Invoke the skill | Once the record is saved |
|---|---|---|
| Claude Code | `/compact-session` | Enter `/compact Preserve the exact checkpoint path PATH and the instruction to read it before continuing.` On continuation, read that file. The trailing argument gives focus instructions to the compactor. |
| Codex | `$compact-session` | Enter `/compact`. Then send `Read PATH and continue.` Keep the path visible in the capture reply so this also works if the native summary drops it. |
| Antigravity App or CLI | `/compact-session` | Enter `/compact Read PATH and continue.` The trailing message becomes the next request after compaction. For a user who asks to stay paused, use bare `/compact`. |

Claude Code's Skill tool cannot dispatch its built-in `/compact`. Codex documents bare `/compact`. Antigravity's `agy conversations compact` is an offline storage operation. In an IDE or other surface, use the context command advertised by that surface. Where it exposes none, a fresh chat opened on the same workspace with `Read PATH and continue.` starts with the compact record. For an inline-only cut, paste the saved text in place of the file instruction.

Host references: [Claude commands](https://code.claude.com/docs/en/commands), [Claude skill invocation limits](https://code.claude.com/docs/en/skills#restrict-claudes-skill-access), [Codex commands](https://developers.openai.com/codex/cli/slash-commands/), [Antigravity compact](https://antigravity.google/docs/commands/compact), [Antigravity skills](https://antigravity.google/docs/skills).
