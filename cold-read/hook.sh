#!/bin/sh
# PostToolUse(Write|Edit|MultiEdit): after any edit to a handoff, remind the writer that it is not done
# until /cold-read has tested it. Matches the basename handoff*.md only, so .handoffs/INDEX.md and
# companion notes stay quiet. Fails loud without jq: a reminder that silently never fires looks like success.
payload=$(cat)
# Cheap pre-filter so a machine without jq is only bothered on handoff edits, not on every edit.
case "$payload" in *[Hh][Aa][Nn][Dd][Oo][Ff][Ff]*) ;; *) exit 0 ;; esac
command -v jq >/dev/null || { echo 'cold-read hook: jq missing' >&2; exit 2; }
f=$(printf '%s' "$payload" | jq -r '.tool_input.file_path // .tool_response.filePath // empty')
base=$(basename -- "$f" | tr 'A-Z' 'a-z')
case "$base" in
  handoff*.md) ;;
  *) exit 0 ;;
esac
jq -n --arg f "$f" '{hookSpecificOutput: {hookEventName: "PostToolUse", additionalContext: ("Handoff edited: " + $f + ". Before calling it done, run /cold-read " + $f + " and put its Cold-read: line at the top.")}}'
