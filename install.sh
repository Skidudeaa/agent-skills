#!/bin/sh
# Link every skill in this repo (any folder with a SKILL.md) into Claude Code
# and Antigravity CLI. Safe to run again: correct links are left alone, and
# anything else already in the way is renamed to <name>.old, never deleted.
set -eu
repo=$(cd "$(dirname "$0")" && pwd -P)

for target in "$HOME/.claude/skills" "$HOME/.gemini/config/skills"; do
    mkdir -p "$target"
    for skill in "$repo"/*/SKILL.md; do
        [ -f "$skill" ] || continue
        src=$(dirname "$skill")
        name=$(basename "$src")
        dest="$target/$name"
        if [ -L "$dest" ] && [ "$(cd "$dest" && pwd -P)" = "$src" ]; then
            echo "ok       $dest"
            continue
        fi
        if [ -e "$dest" ] || [ -L "$dest" ]; then
            mv "$dest" "$dest.old"
            echo "moved    $dest -> $dest.old"
        fi
        ln -s "$src" "$dest"
        echo "linked   $dest -> $src"
    done
done
