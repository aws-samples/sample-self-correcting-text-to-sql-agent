# Deployment Guide

This guide walks through deploying the Text-to-SQL Agent stack to **your own AWS account** from your local machine. It covers the gotchas that are easy to miss (parameter file syntax, VPC discovery, Bedrock model access, the DB password, and cleanup of retained resources).

The stack (`infra/template.yaml`) provisions:

- 2x S3 buckets (metadata source + access logs) — `DeletionPolicy: Retain`
- S3 Vectors bucket (`DeletionPolicy: Retain`) + index (vector store for the Knowledge Base)
- Bedrock Knowledge Base + S3 data source
- Amazon MemoryDB (Valkey) semantic cache
- KMS CMK + Secrets Manager secret for DB credentials
- IAM roles (Knowledge Base service role, agent execution role, AgentCore Runtime role)
- ECR repository and security group for AgentCore Runtime
- CloudWatch log group

> **Cost note:** Amazon MemoryDB and the Bedrock Knowledge Base bill continuously while the stack exists. Tear it down when you are done (see [Teardown & Cleanup](#teardown--cleanup)).

---

## 1. Prerequisites

Install / confirm on your machine:

| Requirement | Check |
|---|---|
| AWS CLI v2 | `aws --version` |
| Python 3.11+ with boto3 (runs the cross-platform deploy helper) | `python --version` and `python -c "import boto3"` |
| Docker with `buildx` (only for AgentCore Runtime; builds a linux/arm64 image) | `docker buildx version` |

The deploy helper `scripts/deploy.py` is pure Python and deploys via the AWS SDK (boto3) — no `jq`, no `make`, and no AWS CLI needed for the deploy step itself (it calls the CloudFormation API directly through a change set). Install `boto3` first with `pip install -r requirements.txt`. It works identically on macOS, Linux, and Windows. (The AWS CLI is still handy for the verification and secret-setup commands below.)

In your AWS account:

- **Permissions** to create IAM roles, KMS keys, S3 buckets, Secrets Manager secrets, MemoryDB, ECR repositories, security groups, and Bedrock and AgentCore resources.
- **Bedrock model access** enabled in your region for:
  - Claude Sonnet 4.6 (`us.anthropic.claude-sonnet-4-6`), for SQL generation
  - Claude Haiku 4.5 (`us.anthropic.claude-haiku-4-5-20251001-v1:0`), for cache verification
  - `amazon.titan-embed-text-v2:0`, for embeddings

  Enable them in the Bedrock console under **Model access**. The Claude IDs are cross-Region inference profiles, so the models must be available in us-east-1, us-east-2, and us-west-2. Knowledge Base creation fails without embedding-model access.
- A **region that supports Amazon S3 Vectors** (`us-east-1` is a safe default).

---

## 2. Configure AWS credentials

Being logged into the console is not enough — the CLI needs credentials. Set up a named profile:

```bash
aws configure --profile myprofile
```

Enter your Access Key, Secret Key, and default region. Then confirm which account you're pointed at:

```bash
aws sts get-caller-identity --profile myprofile
```

> Double-check the `Account` value — you don't want to deploy into the wrong account. If you use temporary/SSO credentials, sign in however your org requires (`aws sso login`, env vars, etc.).

---

## 3. Discover your VPC and subnets

Amazon MemoryDB requires a VPC and **at least 2 subnets in different Availability Zones**.

```bash
# VPCs (note the VpcId and its CIDR)
aws ec2 describe-vpcs --profile myprofile --region us-east-1 \
  --query "Vpcs[].{VpcId:VpcId,Cidr:CidrBlock,Default:IsDefault}" --output table

# Subnets in your chosen VPC (pick two with different AZ values)
aws ec2 describe-subnets --profile myprofile --region us-east-1 \
  --filters "Name=vpc-id,Values=vpc-XXXX" \
  --query "Subnets[].{SubnetId:SubnetId,AZ:AvailabilityZone,Cidr:CidrBlock}" --output table
```

Record: the **VpcId**, the **VPC CIDR** (e.g. `172.31.0.0/16`), and **two subnet IDs** in different AZs.

---

## 4. Edit the parameter file

Open `infra/parameters/dev.json` and replace the placeholders:

| Parameter | Value |
|---|---|
| `VpcId` | your VPC id (replaces `vpc-REPLACE_ME`) |
| `SubnetIds` | two subnet ids, comma-separated (replaces the `REPLACE_ME` subnets) |
| `VpcCidr` | your VPC's **actual** CIDR — the default `10.0.0.0/16` likely won't match, and a mismatch means the cache security group won't allow VPC access |
| `DatabaseEngine` | `snowflake` \| `redshift` \| `rds-postgresql` \| `rds-mysql` |
| `DatabaseHost` | your real DB endpoint (replaces `your-account.us-east-1`) |
| `DatabasePort` | `443` Snowflake · `5439` Redshift · `5432` Postgres · `3306` MySQL |
| `DatabaseName` / `DatabaseSchema` / `DatabaseUser` | your DB details |

---

## 5. Deploy the stack

> **Important:** `aws cloudformation deploy` does **not** accept `--parameter-overrides file://parameters/dev.json`. That `file://` form only works with `create-stack`/`update-stack`. Use the Python helper (which converts the JSON for you) or pass inline overrides.

**Option A — Python helper (recommended; macOS/Linux/Windows):**

```bash
python scripts/deploy.py --env dev --profile myprofile --region us-east-1
```

It reads `infra/parameters/dev.json`, warns if any value still contains `REPLACE_ME`, and runs the deploy. Add `--dry-run` to preview the exact `aws` command without executing it.

**Option B — `make` (macOS/Linux):**

```bash
make deploy-dev AWS_PROFILE=myprofile AWS_REGION=us-east-1
```

**Option C — raw AWS CLI with inline overrides:**

```bash
aws cloudformation deploy \
  --template-file infra/template.yaml \
  --stack-name text-to-sql-agent-dev \
  --parameter-overrides \
    VpcId=vpc-XXXX SubnetIds=subnet-AAAA,subnet-BBBB VpcCidr=172.31.0.0/16 \
    DatabaseEngine=snowflake DatabaseHost=your-real-host DatabasePort=443 \
    DatabaseName=analytics_db DatabaseSchema=public DatabaseUser=svc_text_to_sql \
  --capabilities CAPABILITY_NAMED_IAM \
  --profile myprofile --region us-east-1
```

Deployment takes roughly 5–10 minutes (MemoryDB and the Knowledge Base are the slow parts).

---

## 6. Verify

```bash
aws cloudformation describe-stacks --stack-name text-to-sql-agent-dev \
  --profile myprofile --region us-east-1 \
  --query "Stacks[0].StackStatus" --output text
```

Wait for `CREATE_COMPLETE`, then read the outputs you'll need for the app:

```bash
aws cloudformation describe-stacks --stack-name text-to-sql-agent-dev \
  --profile myprofile --region us-east-1 \
  --query "Stacks[0].Outputs" --output table
```

Note `KnowledgeBaseId`, `SemanticCacheEndpoint`, `DatabaseSecretArn`, and `MetadataSourceBucketName`.

---

## 7. Set the real database password

The DB secret is created with connection details but an **auto-generated** password that won't match your real database. Overwrite it:

```bash
aws secretsmanager put-secret-value \
  --secret-id "text-to-sql-agent/database-connection" \
  --secret-string '{"engine":"snowflake","host":"YOUR_HOST","port":443,"database":"analytics_db","schema":"public","user":"svc_text_to_sql","password":"YOUR_REAL_PASSWORD"}' \
  --profile myprofile --region us-east-1
```

Adjust the JSON keys to match your engine (e.g. add `snowflake_warehouse` / `snowflake_role` for Snowflake).

---

## 8. Upload metadata and sync the Knowledge Base

```bash
./scripts/sync_metadata.sh dev
```

This uploads `metadata/` to the source bucket and starts a Bedrock ingestion job.

> **Windows:** `sync_metadata.sh` is a bash script — run it via Git Bash or WSL, or perform the two steps manually: upload with `aws s3 sync metadata/ s3://<MetadataSourceBucketName>/`, then start ingestion with `aws bedrock-agent start-ingestion-job --knowledge-base-id <id> --data-source-id <id>`.

Monitor with:

```bash
aws bedrock-agent list-ingestion-jobs --knowledge-base-id <KnowledgeBaseId> \
  --profile myprofile --region us-east-1
```

---

## 9. Configure and run the app locally

```bash
cp .env.example .env
# Set AWS_PROFILE=myprofile and paste in the CFN outputs:
#   KNOWLEDGE_BASE_ID, CACHE_ENDPOINT, DB_SECRET_ARN
pip install -r requirements.txt
python -m src.agent
```

The agent reads DB credentials from Secrets Manager at runtime using `DB_SECRET_ARN`.

To host the agent on Amazon Bedrock AgentCore Runtime instead, follow [docs/agentcore.md](agentcore.md).

---

## Teardown & Cleanup

If you deployed the agent to AgentCore Runtime, delete the runtime first:

```bash
python scripts/deploy_agentcore.py --stack-name text-to-sql-agent-dev --region us-east-1 --delete
```

AgentCore can take up to 8 hours to remove the network interfaces it created. If the stack deletion fails on the runtime security group, wait and retry.

```bash
aws cloudformation delete-stack --stack-name text-to-sql-agent-dev \
  --profile myprofile --region us-east-1
```

**Retained resources.** The two S3 buckets and the S3 Vectors bucket use `DeletionPolicy: Retain`, so they survive stack deletion. CloudFormation deletes the S3 Vectors index, and it schedules the KMS key for deletion after a 30-day waiting period (run `aws kms cancel-key-deletion` within that window if you need the key). If you plan to re-deploy with the same stack/project name, you must remove them first or the re-deploy will fail with name-collision errors. Retained resources to clean up manually:

- S3 buckets: `text-to-sql-agent-metadata-source-<acct>-<region>`, `text-to-sql-agent-access-logs-<acct>-<region>`
- S3 Vectors bucket: `text-to-sql-agent-vectors-<acct>`

Empty the S3 buckets, including old object versions and delete markers (the buckets are versioned), then delete them. Delete the S3 Vectors bucket after its index is gone.

---

## Troubleshooting

| Symptom | Cause / Fix |
|---|---|
| `Unable to locate credentials` | CLI has no credentials for the profile. Re-run `aws configure --profile ...` or refresh SSO/temporary creds. |
| Deploy fails immediately with `--parameter-overrides` error | You used `file://...json` with `deploy`. Use `make deploy-dev` or inline `Key=Value` overrides. |
| `AWS::EarlyValidation::PropertyValidation` failure | A resource property is invalid before creation. Check the change set / stack events for the offending resource. |
| KnowledgeBase `CREATE_FAILED` mentioning `s3vectors:...` not authorized | The KB role needs the correct S3 Vectors IAM actions (plural: `GetVectors`, `PutVectors`, `DeleteVectors`) scoped to the index ARN. |
| KnowledgeBase `CREATE_FAILED` on embedding model | Bedrock model access not enabled for the embedding model in this region. |
| Stack stuck in `ROLLBACK_FAILED` / `DELETE_FAILED` on the KMS alias | KMS key policy must allow `kms:CreateAlias`/`UpdateAlias`/`DeleteAlias`. Delete the stack with `--retain-resources SecretsEncryptionKeyAlias`, then clean up the alias/key manually. |
| Re-deploy fails with bucket/index already exists | Leftover retained resources from a prior deploy. See [Teardown & Cleanup](#teardown--cleanup). |
