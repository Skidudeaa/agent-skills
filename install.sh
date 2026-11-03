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

# Claude Code subagents a skill ships (cold-read/cold-reader.md): any <skill>/<name>.md whose
# frontmatter has "tools:" is linked as ~/.claude/agents/<name>.md, with the same move-aside rule.
mkdir -p "$HOME/.claude/agents"
for agent in "$repo"/*/*.md; do
    [ "$(basename "$agent")" = SKILL.md ] && continue
    head -6 "$agent" | grep -q '^tools:' || continue
    dest="$HOME/.claude/agents/$(basename "$agent")"
    if [ -L "$dest" ] && [ "$(readlink "$dest")" = "$agent" ]; then
        echo "ok       $dest"
        continue
    fi
    if [ -e "$dest" ] || [ -L "$dest" ]; then
        mkdir -p "$backup/agents"
        mv "$dest" "$backup/agents/"
        echo "moved    $dest -> $backup/agents/"
    fi
    ln -s "$agent" "$dest"
    echo "linked   $dest -> $agent"
done
