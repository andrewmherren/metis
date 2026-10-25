#!/bin/bash
# The nightly backup (TECH_SPEC D86): a custom-format dump of the app's database, streamed
# into the backup bucket in another region, then a heartbeat metric. The alarm fires when a
# day goes by without one. Run by the backup task (terraform/app/backups.tf); its role may
# only write here and send the metric.
set -euo pipefail
: "${BACKUP_BUCKET:?}" "${BACKUP_REGION:?}" "${METRIC_NAMESPACE:?}" "${PGPASSWORD:?}"

key="nightly/$(date -u +%Y-%m-%dT%H%M%SZ).dump"
echo "Dumping the database to s3://${BACKUP_BUCKET}/${key}"
# pg_dump 18 reads a Postgres 17 server too, so this doesn't change at the 18 upgrade.
pg_dump --host=127.0.0.1 --username=app --dbname=app --format=custom --no-owner |
  aws s3 cp - "s3://${BACKUP_BUCKET}/${key}" --region "$BACKUP_REGION" --no-progress \
    --expected-size 21474836480 # up to 20 GB: sizes the upload's parts

size=$(aws s3api head-object --bucket "$BACKUP_BUCKET" --key "$key" --region "$BACKUP_REGION" \
  --query ContentLength --output text)
if [[ ! $size =~ ^[0-9]+$ ]] || ((size < 1024)); then
  echo "The dump is missing or too small (${size} bytes)" >&2
  exit 1
fi
aws cloudwatch put-metric-data --namespace "$METRIC_NAMESPACE" --metric-name backup-succeeded \
  --value 1 --unit Count
echo "Backed up: ${size} bytes"
