#!/usr/bin/env bash
# Scan every commit's diff in the git history (not just current files) for secrets.
# Uses detect-secrets on a temporary dump of `git log -p --all`; fails if anything is found.
set -euo pipefail
cd "$(dirname "$0")/../.."
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
git log -p --all -- . ':!frontend/package-lock.json' > "$tmp/history.patch"
# Reviewed false positive (README setup text naming the variables, no value):
#   "fill the secrets: `GOOGLE_API_KEY`, ..." -> excluded by exact phrase only.
found="$(cd "$tmp" && "$OLDPWD/.venv/bin/detect-secrets" scan history.patch \
  --exclude-lines 'When asked, fill the secrets: `GOOGLE_API_KEY`' \
  | python3 -c 'import json,sys; print(len(json.load(sys.stdin)["results"].get("history.patch", [])))')"
echo "detect-secrets findings in history: $found"
[ "$found" = "0" ]
