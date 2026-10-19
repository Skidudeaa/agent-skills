#!/bin/sh
# One command to keep this machine and GitHub in step:
# commit anything you changed (with an optional message), pull the other
# machine's changes, push yours. Usage: ./sync.sh ["what I changed"]
set -eu
cd "$(dirname "$0")"

if [ -n "$(git status --porcelain)" ]; then
    git add -A
    git commit -q -m "${1:-Update skills from $(hostname -s)}"
    echo "committed your changes"
fi
git pull --rebase -q
git push -q
echo "in sync with GitHub: $(git log -1 --format='%h %s')"
