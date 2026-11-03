#!/usr/bin/env bash
# Add the Dark Roast kernel and @dark-roast/companion-ui to an EXISTING npm
# project from the tarballs vendored in this skill. Installs dependencies and
# copies the bridge stylesheet; it does not touch your source. The imports to
# add are printed at the end.
#
#   adopt.sh <project-dir> [--no-companion]
set -euo pipefail

usage() { echo "usage: adopt.sh <project-dir> [--no-companion]" >&2; exit 2; }
[[ $# -ge 1 && $1 != --* ]] || usage
project=$1; shift
companion=1
while [[ $# -gt 0 ]]; do
  case $1 in --no-companion) companion=0; shift ;; *) usage ;; esac
done

skill=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
"$skill/scripts/verify-vendor.sh"
[[ -f $project/package.json ]] || { echo "refusing: $project/package.json not found" >&2; exit 1; }

kernel_tgz=$(basename "$(ls "$skill"/vendor/dark-roast-theme-*.tgz)")
companion_tgz=$(basename "$(ls "$skill"/vendor/dark-roast-companion-ui-*.tgz)")

mkdir -p "$project/vendor"
cp "$skill/vendor/$kernel_tgz" "$project/vendor/"
packages=("./vendor/$kernel_tgz" @fontsource/dm-sans @fontsource/fira-code)
if [[ $companion == 1 ]]; then
  cp "$skill/vendor/$companion_tgz" "$project/vendor/"
  packages+=("./vendor/$companion_tgz")
fi
(cd "$project" && npm install --no-audit --no-fund "${packages[@]}")

bridge=""
if [[ $companion == 1 ]]; then
  bridge_dir=$project/src
  [[ -d $bridge_dir ]] || bridge_dir=$project
  cp "$skill/assets/companion-bridge.css" "$bridge_dir/companion-bridge.css"
  bridge="import '@dark-roast/companion-ui/css';
import './companion-bridge.css';   // copied to $bridge_dir/"
fi

cat <<EOF

Installed into $project (tarballs pinned under vendor/; commit them).
Entry-module imports, in this order:

import '@fontsource/dm-sans/400.css';
import '@fontsource/dm-sans/500.css';
import '@fontsource/dm-sans/700.css';
import '@fontsource/fira-code/400.css';
import 'dark-roast-theme/css/night-shift';            // palette (--dr-*); omit if you map your own palette
import 'dark-roast-theme/system/css';                 // contracts, primitives, recipes (--oi-*)
import 'dark-roast-theme/system/mappings/dark-roast'; // the one seam; or your own @layer oi.mapping file
$bridge
import './your-product.css';                         // @layer product { ... } reading --oi-* only

Then put class="dark-roast-night-shift oi-root" data-oi-surface="canvas" data-oi-density="standard" on <body>.
EOF
