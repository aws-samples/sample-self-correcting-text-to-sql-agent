#!/usr/bin/env bash
# Upload metadata documents to S3 and trigger Knowledge Base sync.
# Usage: ./scripts/sync_metadata.sh <env>
# Example: ./scripts/sync_metadata.sh dev

set -euo pipefail

ENV="${1:-dev}"
STACK_NAME="text-to-sql-agent-${ENV}"

echo "📦 Syncing metadata to ${ENV} environment..."

# Get the S3 bucket name from CloudFormation outputs
BUCKET=$(aws cloudformation describe-stacks \
    --stack-name "${STACK_NAME}" \
    --query 'Stacks[0].Outputs[?OutputKey==`MetadataSourceBucketName`].OutputValue' \
    --output text)

if [ -z "$BUCKET" ] || [ "$BUCKET" = "None" ]; then
    echo "❌ Error: Could not find MetadataSourceBucketName in stack ${STACK_NAME}"
    exit 1
fi

echo "   Bucket: ${BUCKET}"

# Upload metadata files
echo "   Uploading schemas..."
aws s3 sync metadata/schemas/ "s3://${BUCKET}/schemas/" --delete

echo "   Uploading glossary..."
aws s3 sync metadata/glossary/ "s3://${BUCKET}/glossary/" --delete

echo "   Uploading examples..."
aws s3 sync metadata/examples/ "s3://${BUCKET}/examples/" --delete

# Trigger Knowledge Base ingestion sync
KB_ID=$(aws cloudformation describe-stacks \
    --stack-name "${STACK_NAME}" \
    --query 'Stacks[0].Outputs[?OutputKey==`KnowledgeBaseId`].OutputValue' \
    --output text)

DATA_SOURCE_ID=$(aws bedrock-agent list-data-sources \
    --knowledge-base-id "${KB_ID}" \
    --query 'dataSourceSummaries[0].dataSourceId' \
    --output text)

echo "   Triggering KB sync (KB: ${KB_ID}, DataSource: ${DATA_SOURCE_ID})..."
aws bedrock-agent start-ingestion-job \
    --knowledge-base-id "${KB_ID}" \
    --data-source-id "${DATA_SOURCE_ID}"

echo "✅ Metadata sync complete. Ingestion job started."
echo "   Monitor progress: aws bedrock-agent list-ingestion-jobs --knowledge-base-id ${KB_ID}"
