#!/bin/sh
# Self-test for hook.sh: fires on handoff*.md basenames only, and exits non-zero when jq is missing.
set -u
h="$(cd "$(dirname "$0")" && pwd)/hook.sh"
fail=0
check() {  # $1 = path, $2 = fire|quiet
    out=$(printf '{"tool_name":"Edit","tool_input":{"file_path":"%s"}}' "$1" | "$h")
    if [ "$2" = fire ] && ! printf '%s' "$out" | grep -q 'Handoff edited'; then echo "FAIL should fire: $1"; fail=1; fi
    if [ "$2" = quiet ] && [ -n "$out" ]; then echo "FAIL should be quiet: $1"; fail=1; fi
}
check /r/.handoffs/t/HANDOFF.md fire
check /r/HANDOFF.md fire
check /r/notes/handoff-2026.md fire
check /r/.handoffs/INDEX.md quiet
check /r/.handoffs/t/census-findings.md quiet
check /r/handoffs-tooling/x.md quiet
# jq missing: run with a PATH that has sh, basename and tr but no jq.
nojq=$(mktemp -d); for t in sh basename tr cat; do ln -s "$(command -v $t)" "$nojq/$t"; done
if echo '{"tool_input":{"file_path":"/r/HANDOFF.md"}}' | PATH="$nojq" "$h" 2>/dev/null; then echo "FAIL: handoff edit exits 0 without jq"; fail=1; fi
if ! echo '{"tool_input":{"file_path":"/r/x.css"}}' | PATH="$nojq" "$h" 2>/dev/null; then echo "FAIL: non-handoff edit errors without jq"; fail=1; fi
rm -rf "$nojq"
[ $fail = 0 ] && echo "hook self-test: 8/8 ok"
exit $fail
