#!/usr/bin/env bash
# Usage: ./scripts/deploy.sh "Your Name you@example.com" you@example.com
set -euo pipefail
REGION=eu-central-1
STACK=stockmacro
UA="$1"; MAIL="$2"

sam build --template infra/template.yaml
sam deploy --stack-name $STACK --region $REGION --resolve-s3 --capabilities CAPABILITY_IAM \
  --parameter-overrides SecUserAgent="$UA" AlertEmail="$MAIL"

BUCKET=$(aws cloudformation describe-stacks --stack-name $STACK --region $REGION \
  --query "Stacks[0].Outputs[?OutputKey=='LakeBucketName'].OutputValue" --output text)
aws s3 cp config/watchlist.csv    s3://$BUCKET/config/watchlist.csv
aws s3 cp config/tag_mapping.csv  s3://$BUCKET/config/tag_mapping.csv
aws s3 cp glue/curate_job.py      s3://$BUCKET/glue/curate_job.py
aws s3 cp glue/transform.py       s3://$BUCKET/glue/transform.py
echo "Bucket: $BUCKET  -> now run sql/ddl.sql in Athena (replace <BUCKET>), then start the state machine."
