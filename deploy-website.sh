#!/usr/bin/env bash
# Build the browser version and publish it to the gh-pages branch (GitHub Pages website).
set -euo pipefail
cd "$(dirname "$0")/frontend" && PYTHON=python3 npm run build:hosted
tmp=$(mktemp -d); cp -r hosted/dist/. "$tmp/"; touch "$tmp/.nojekyll"
cd "$tmp" && git init -q -b gh-pages && git add -A && git commit -q -m "Website build" \
  && git push -q -f "$(cd "$OLDPWD/.." && git remote get-url origin)" gh-pages
echo "Published to gh-pages"
