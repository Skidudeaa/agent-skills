#!/bin/sh
# Link every skill in this repo (any folder with a SKILL.md) into every agent's
# skill folder: the shared ~/.agents/skills hub first, then Claude Code, agy and
# Codex. Also installs Claude Code subagents and ~/.local/bin CLI wrappers for
# skills that ship command-line tools, and prunes dangling symlinks that pointed
# into this repo for removed or renamed skills.
#
# Safe to run again: correct links/wrappers are left alone. Anything else in the
# way is moved to ~/.local/share/agent-skills/replaced/<time>/, never deleted.
set -eu
repo=$(cd "$(dirname "$0")" && pwd -P)
backup="$HOME/.local/share/agent-skills/replaced/$(date -u +%Y%m%dT%H%M%SZ)"

for target in "$HOME/.agents/skills" "$HOME/.claude/skills" "$HOME/.gemini/config/skills" "$HOME/.codex/skills"; do
    mkdir -p "$target"

    # Prune symlinks pointing into this repo (or dangling via ~/.agents/skills) for removed/renamed skills.
    for existing in "$target"/*; do
        [ -L "$existing" ] || continue
        dest_raw=$(readlink "$existing")
        case "$dest_raw" in
            "$repo"/*)
                [ -f "$dest_raw/SKILL.md" ] && continue
                rm "$existing"
                echo "pruned   $existing (-> $dest_raw, no SKILL.md)"
                ;;
            "$HOME/.agents/skills"/*)
                [ -e "$existing" ] && continue
                rm "$existing"
                echo "pruned   $existing (dangling -> $dest_raw)"
                ;;
        esac
    done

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

# Claude Code subagents a skill ships (e.g. cold-read/cold-reader.md): any <skill>/<name>.md whose
# frontmatter has "tools:" is linked as ~/.claude/agents/<name>.md, with the same move-aside rule.
mkdir -p "$HOME/.claude/agents"
for agent in "$repo"/*/*.md; do
    [ -f "$agent" ] || continue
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

# ~/.local/bin launchers for skills whose SKILL.md invokes bare CLI names.
mkdir -p "$HOME/.local/bin"
install_wrapper() {
    bin_name=$1
    rel_script=$2
    [ -f "$repo/$rel_script" ] || return 0
    dest="$HOME/.local/bin/$bin_name"
    expected=$(printf '#!/bin/sh\nexec python3 "$HOME/.agents/skills/%s" "$@"\n' "$rel_script")
    if [ -f "$dest" ] && [ ! -L "$dest" ] && [ "$(cat "$dest")" = "$expected" ] && [ -x "$dest" ]; then
        echo "ok       $dest"
        return 0
    fi
    if [ -e "$dest" ] || [ -L "$dest" ]; then
        # Update our own older wrapper in place; move anything unrelated aside.
        if [ -f "$dest" ] && grep -q "skills/$rel_script" "$dest" 2>/dev/null; then
            :
        else
            mkdir -p "$backup/bin"
            mv "$dest" "$backup/bin/"
            echo "moved    $dest -> $backup/bin/"
        fi
    fi
    printf '%s\n' "$expected" > "$dest"
    chmod +x "$dest"
    echo "wrapper  $dest -> ~/.agents/skills/$rel_script"
}

install_wrapper fracture-review fracture-review/scripts/fracture_review.py
install_wrapper casefile        residual-investigator/scripts/casefile.py
install_wrapper bullseye        residual-investigator/scripts/bullseye.py
install_wrapper residual-lab    residual-investigator/scripts/residual_lab.py
