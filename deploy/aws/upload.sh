#!/usr/bin/env bash
# Upload a built site folder to the bucket with the right content types and caching, then refresh CloudFront.
# Usage: upload.sh SITE_DIR BUCKET DISTRIBUTION_ID
set -euo pipefail
SITE="$1"; BUCKET="$2"; DIST="$3"
# everything except the page itself: cached for an hour (file names are not versioned)
aws s3 sync "$SITE" "s3://$BUCKET" --delete --exclude "index.html" --exclude "*.wasm" --exclude "*.mjs" \
  --cache-control "public, max-age=3600"
# types some tools guess wrongly
aws s3 cp "$SITE" "s3://$BUCKET" --recursive --exclude "*" --include "*.wasm" \
  --content-type application/wasm --cache-control "public, max-age=3600"
aws s3 cp "$SITE" "s3://$BUCKET" --recursive --exclude "*" --include "*.mjs" \
  --content-type text/javascript --cache-control "public, max-age=3600"
aws s3 cp "$SITE/engine-bridge.py" "s3://$BUCKET/engine-bridge.py" --content-type "text/plain; charset=utf-8" \
  --cache-control "public, max-age=3600"
# the page: always revalidated so a new version shows at once
aws s3 cp "$SITE/index.html" "s3://$BUCKET/index.html" --content-type "text/html; charset=utf-8" \
  --cache-control "no-cache"
aws cloudfront create-invalidation --distribution-id "$DIST" --paths "/*" --query Invalidation.Id --output text
