# Benchmark Runbook — Throwaway RDS PostgreSQL

Run these in your own terminal (they need AWS CLI configured with valid credentials for your account). Uses the **risk-analytics** schema (counterparties, portfolios, counterparty_exposure, trades). Replace `<...>` placeholders.
Set a shell variable up front so you don't repeat values:

```bash
export AWS_REGION=us-east-1          # match your deployed stack's region
export PGPASSWORD=<your-master-password>   # the master password you'll set below (placeholder)
```

---

## Step 1 — Create the RDS PostgreSQL instance

```bash
# Find your default VPC's security group (or reuse the one the stack made)
aws ec2 describe-security-groups \
  --filters Name=group-name,Values=default \
  --query 'SecurityGroups[0].GroupId' --output text

# Create a small, single-AZ Postgres instance (publicly accessible so you can seed it)
aws rds create-db-instance \
  --db-instance-identifier text-to-sql-bench \
  --db-instance-class db.t3.medium \
  --engine postgres \
  --engine-version 16 \
  --allocated-storage 20 \
  --storage-type gp3 \
  --master-username agent_user \
  --master-user-password "$PGPASSWORD" \
  --db-name analytics_db \
  --publicly-accessible \
  --backup-retention-period 0 \
  --no-multi-az \
  --vpc-security-group-ids <sg-id>

# Wait until available (~5-8 min)
aws rds wait db-instance-available --db-instance-identifier text-to-sql-bench

# Get the endpoint
aws rds describe-db-instances \
  --db-instance-identifier text-to-sql-bench \
  --query 'DBInstances[0].Endpoint.Address' --output text
```

> **Security group ingress:** the SG must allow inbound TCP 5432 from your IP:
> ```bash
> MYIP=$(curl -s https://checkip.amazonaws.com)
> aws ec2 authorize-security-group-ingress --group-id <sg-id> \
>   --protocol tcp --port 5432 --cidr ${MYIP}/32
> ```

---

## Step 2 — Load schema + seed data

```bash
cd /path/to/self-correcting-text-to-sql-agent-with-strands
export RDS_HOST=<endpoint-from-step-1>

# Schema
psql -h $RDS_HOST -U agent_user -d analytics_db -f 01_schema.sql

# Seed (installs faker-free; uses only psycopg2)
pip install psycopg2-binary
python 02_seed_data.py --host $RDS_HOST --port 5432 \
  --dbname analytics_db --user agent_user --password "$PGPASSWORD"
```

Expected: 150 counterparties, 40 portfolios, 8,000 exposure records, 6,000 trades.

---

## Step 3 — Point the deployed secret at this RDS (fixes the engine mismatch)

Your secret currently says `engine: snowflake` with placeholder host. Overwrite it:

```bash
# Get the secret ARN from stack outputs
aws cloudformation describe-stacks --stack-name text-to-sql-agent-dev \
  --query "Stacks[0].Outputs[?OutputKey=='DatabaseSecretArn'].OutputValue" --output text

aws secretsmanager put-secret-value \
  --secret-id <DatabaseSecretArn> \
  --secret-string '{
    "engine": "rds-postgresql",
    "host": "<RDS_HOST>",
    "port": 5432,
    "database": "analytics_db",
    "schema": "public",
    "user": "agent_user",
    "password": "<YOUR-DB-PASSWORD>"
  }'
```

> Replace `<YOUR-DB-PASSWORD>` with a strong, unique password you generate yourself. Do not reuse the literal placeholder. Store it only in AWS Secrets Manager (as above) — never commit it to source or paste it into shared docs.

---

## Step 4 — Configure .env

```bash
copy .env.example .env
```

Edit `.env`:
```
DATABASE_ENGINE=rds-postgresql
AWS_REGION=us-east-1
KNOWLEDGE_BASE_ID=<KnowledgeBaseId from outputs>
CACHE_ENDPOINT=<CacheEndpoint from outputs>
CACHE_PORT=6379
DB_SECRET_ARN=<DatabaseSecretArn from outputs>
BEDROCK_MODEL_ID=anthropic.claude-sonnet-4-20250514-v1:0
EMBEDDING_MODEL_ID=amazon.titan-embed-text-v2:0
CACHE_RETRIEVE_THRESHOLD=0.70
CACHE_EXACT_MATCH_THRESHOLD=0.97
CACHE_VERIFICATION_ENABLED=true
CACHE_VERIFY_MODEL_ID=us.anthropic.claude-haiku-4-5-20251001-v1:0
MAX_CORRECTION_RETRIES=3
```

---

## Step 5 — Sync the Knowledge Base metadata

```bash
# Find the metadata bucket
aws cloudformation describe-stacks --stack-name text-to-sql-agent-dev \
  --query "Stacks[0].Outputs" --output table   # look for the metadata bucket name

aws s3 sync ./metadata/ s3://<metadata-bucket>/table-metadata/

# Find the KB data source id, then ingest
aws bedrock-agent list-data-sources --knowledge-base-id <KnowledgeBaseId>
aws bedrock-agent start-ingestion-job \
  --knowledge-base-id <KnowledgeBaseId> \
  --data-source-id <DataSourceId>

# Wait for COMPLETE
aws bedrock-agent get-ingestion-job \
  --knowledge-base-id <KnowledgeBaseId> \
  --data-source-id <DataSourceId> \
  --ingestion-job-id <job-id>
```

---

## Step 6 — Install deps and run the benchmark

```bash
pip install -r requirements.txt
python scripts/benchmark.py --questions tests/fixtures/sample_questions.json --runs 2
```

Copy the entire output and paste it back into the chat. I'll drop the real
accuracy / latency / cache numbers into the blog draft.

---

## Step 7 — TEAR DOWN (do this right after — stops billing)

```bash
# Delete the throwaway RDS
aws rds delete-db-instance --db-instance-identifier text-to-sql-bench \
  --skip-final-snapshot --delete-automated-backups

# When you're fully done with the agent infra too, delete the whole stack
# (this stops the Amazon MemoryDB charge, which is the biggest ongoing cost)
aws cloudformation delete-stack --stack-name text-to-sql-agent-dev
```

⚠️ The Amazon MemoryDB cache bills continuously (~$90/mo minimum). Don't leave the stack running after you've captured your numbers.
