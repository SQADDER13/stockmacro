#!/usr/bin/env bash
# Deploy to AWS Academy Learner Lab (run in AWS CloudShell; credentials are pre-configured there).
# Usage: ./scripts/deploy.sh "Your Name you@example.com"
set -euo pipefail
REGION=us-east-1          # Learner Lab only allows us-east-1 / us-west-2
STACK=stockmacro
UA="$1"

ACCOUNT=$(aws sts get-caller-identity --query Account --output text)
DEPLOY_BUCKET="stockmacro-deploy-$ACCOUNT-$REGION"
aws s3api head-bucket --bucket "$DEPLOY_BUCKET" --region $REGION 2>/dev/null || \
  aws s3 mb "s3://$DEPLOY_BUCKET" --region $REGION

# 'package' zips the Lambda folders and uploads them; no SAM CLI needed
aws cloudformation package --template-file infra/template.yaml \
  --s3-bucket "$DEPLOY_BUCKET" --output-template-file /tmp/packaged.yaml --region $REGION
aws cloudformation deploy --template-file /tmp/packaged.yaml --stack-name $STACK --region $REGION \
  --capabilities CAPABILITY_AUTO_EXPAND --parameter-overrides SecUserAgent="$UA"

BUCKET=$(aws cloudformation describe-stacks --stack-name $STACK --region $REGION \
  --query "Stacks[0].Outputs[?OutputKey=='LakeBucketName'].OutputValue" --output text)
aws s3 cp config/watchlist.csv    s3://$BUCKET/config/watchlist.csv
aws s3 cp config/tag_mapping.csv  s3://$BUCKET/config/tag_mapping.csv
echo "Bucket: $BUCKET  -> now run sql/ddl.sql in Athena (replace <BUCKET>), then invoke the two functions (see README)."
