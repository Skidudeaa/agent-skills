#!/bin/sh
# Link every skill in this repo (any folder with a SKILL.md) into every agent's
# skill folder: the shared ~/.agents/skills hub (Codex and agy read it, and
# older links point into it) first, then Claude Code, agy and Codex. Safe to run
# again: correct links are left alone. Anything else in the way is moved to
# ~/.local/share/agent-skills/replaced/<time>/, never deleted. It is moved out of
# the skill folder because a leftover copy there still loads as a duplicate skill.
set -eu
repo=$(cd "$(dirname "$0")" && pwd -P)
backup="$HOME/.local/share/agent-skills/replaced/$(date -u +%Y%m%dT%H%M%SZ)"

for target in "$HOME/.agents/skills" "$HOME/.claude/skills" "$HOME/.gemini/config/skills" "$HOME/.codex/skills"; do
    mkdir -p "$target"
    for skill in "$repo"/*/SKILL.md; do
        [ -f "$skill" ] || continue
        src=$(dirname "$skill")
        name=$(basename "$src")
        dest="$target/$name"
        if [ -L "$dest" ] && [ -d "$dest" ] && [ "$(cd "$dest" && pwd -P)" = "$src" ]; then
            echo "ok       $dest"
            continue
        fi
        if [ -e "$dest" ] || [ -L "$dest" ]; then
            saved="$backup$(dirname "$dest")"
            mkdir -p "$saved"
            mv "$dest" "$saved/"
            echo "moved    $dest -> $saved/$name"
        fi
        ln -s "$src" "$dest"
        echo "linked   $dest -> $src"
    done
done
