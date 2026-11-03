#!/usr/bin/env bash
# Fail unless the vendored tarballs match the recorded SHA-256 digests.
# dark-roast-theme-5.14.0.tgz is byte-identical to the artifact pinned in
# dark-roast-theme/governance/conversation-shell-promotion.json.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../vendor"
if command -v sha256sum >/dev/null; then sha256sum --quiet -c SHA256SUMS
else shasum -a 256 --quiet -c SHA256SUMS
fi
