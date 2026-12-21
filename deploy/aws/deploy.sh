#!/usr/bin/env bash
# One-command deploy of the tankfound site to your AWS account (S3 + CloudFront).
# Needs: AWS CLI v2 signed in to your account (aws configure / aws sso login), Node 22, Python 3.12+.
# Usage: deploy/aws/deploy.sh [region] [stack-name]
set -euo pipefail
REGION="${1:-ap-south-1}"
STACK="${2:-tankfound-site}"
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"

echo "1/4 Building the site"
(cd "$ROOT/frontend" && npm ci --no-audit --no-fund && npm run build:hosted)

echo "2/4 Creating or updating the AWS stack $STACK in $REGION"
aws cloudformation deploy --region "$REGION" --stack-name "$STACK" \
  --template-file "$ROOT/deploy/aws/site.yaml" --no-fail-on-empty-changeset

out() { aws cloudformation describe-stacks --region "$REGION" --stack-name "$STACK" \
  --query "Stacks[0].Outputs[?OutputKey=='$1'].OutputValue" --output text; }
BUCKET="$(out BucketName)"; DIST="$(out DistributionId)"; URL="$(out SiteURL)"

echo "3/4 Uploading to s3://$BUCKET"
bash "$ROOT/deploy/aws/upload.sh" "$ROOT/frontend/hosted/dist" "$BUCKET" "$DIST"

echo "4/4 Done. The site is at: $URL"
echo "(The first deployment of CloudFront can take 5-10 minutes before the address answers.)"
