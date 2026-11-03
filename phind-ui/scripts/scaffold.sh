#!/usr/bin/env bash
# Scaffold a React + Vite + TypeScript app on the Dark Roast kernel and
# @dark-roast/companion-ui, entirely from the tarballs vendored in this skill.
# No registry copy of either package exists; everything resolves to ./vendor.
#
#   scaffold.sh <new-dir> [--theme <id>] [--kernel-only]
#
# --theme        palette companion (default night-shift; `black-label` is the plain default)
# --kernel-only  keep the kernel's minimal ConversationShell starter instead of
#                the companion composition (context rail, streaming, partial review)
set -euo pipefail

usage() { echo "usage: scaffold.sh <new-dir> [--theme <id>] [--kernel-only]" >&2; exit 2; }
[[ $# -ge 1 && $1 != --* ]] || usage
dest=$1; shift
theme=night-shift
companion=1
while [[ $# -gt 0 ]]; do
  case $1 in
    --theme) [[ $# -ge 2 ]] || usage; theme=$2; shift 2 ;;
    --kernel-only) companion=0; shift ;;
    *) usage ;;
  esac
done

skill=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
"$skill/scripts/verify-vendor.sh"
[[ ! -e $dest ]] || { echo "refusing: $dest already exists" >&2; exit 1; }

kernel_tgz=$(basename "$(ls "$skill"/vendor/dark-roast-theme-*.tgz)")
companion_tgz=$(basename "$(ls "$skill"/vendor/dark-roast-companion-ui-*.tgz)")

# `init` writes the --package spec verbatim into package.json, so it is
# relative to the new project, where the tarballs are copied next.
npx --yes --package "$skill/vendor/$kernel_tgz" dark-roast-theme \
  init "$dest" --theme "$theme" --package "file:./vendor/$kernel_tgz"
mkdir "$dest/vendor"
cp "$skill/vendor/$kernel_tgz" "$skill/vendor/$companion_tgz" "$skill/vendor/SHA256SUMS" "$dest/vendor/"

cd "$dest"
if [[ $companion == 1 ]]; then
  cp "$skill/assets/companion-bridge.css" src/companion-bridge.css
  cp "$skill/assets/companion/App.tsx" src/App.tsx
  cp "$skill/assets/companion/companion.css" src/companion.css
  npm pkg set "dependencies.@dark-roast/companion-ui=file:./vendor/$companion_tgz"
  node "$skill/scripts/patch-main.mjs" src/main.tsx
  npm install --no-audit --no-fund @fontsource/dm-sans @fontsource/fira-code
else
  node "$skill/scripts/patch-main.mjs" src/main.tsx --fonts-only
  npm install --no-audit --no-fund @fontsource/dm-sans @fontsource/fira-code
fi
npm run build

cat <<EOF

Scaffolded $dest (theme $theme). Tarballs are pinned in $dest/vendor; commit them.
  cd $dest && npm run dev            # dev server; conformance findings print to the console
  npm run build && npm run preview   # production bundle in dist/
EOF
