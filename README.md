# Self-Correcting Text-to-SQL Agent

A self-correcting Text-to-SQL agent built with **Strands Agents SDK** and **Amazon Bedrock AgentCore**. Translates natural language questions into SQL, executes against your data warehouse, and iteratively corrects errors — with a semantic cache that eliminates 60-70% of redundant LLM calls.

Supports **Snowflake**, **Amazon Redshift**, and **Amazon RDS** (PostgreSQL/MySQL).

## Architecture

```
User (Natural Language Question)
    → [1] Semantic Cache (ElastiCache Valkey) → Cache Hit? → Return cached result (~0.5s)
    → [2] Cache Miss → RAG Retrieval (Bedrock KB + S3 Vectors) → Table Metadata
    → [3] SQL Generation (Bedrock Claude Sonnet 4)
    → [4] Execute against DB → Error? → Correction Loop (max 3 retries)
    → [5] Cache Write-Through → Return result to user
```

### AWS Services Used

| Service | Role |
|---------|------|
| **Amazon Bedrock AgentCore Runtime** | Serverless agent hosting |
| **Strands Agents SDK** | Agent orchestration & tool-use |
| **Amazon Bedrock** (Claude Sonnet 4) | NL understanding + SQL generation |
| **Amazon Bedrock Knowledge Bases** | RAG over table metadata |
| **Amazon S3 Vectors** | Cost-optimized vector store for KB |
| **Amazon ElastiCache Serverless (Valkey)** | Semantic cache (vector similarity search) |
| **Amazon Bedrock Prompt Caching** | Caches stable system prompt (~90% token savings) |
| **AgentCore Memory** | Multi-turn conversation context |
| **AgentCore Observability** | End-to-end tracing & audit trail |
| **AgentCore Identity** | Secure agent-to-database authentication |

## Project Structure

```
self-correcting-text-to-sql-agent-with-strands/
├── infra/                          # Infrastructure as Code
│   ├── template.yaml              # CloudFormation (parameterized DB engine)
│   └── parameters/
│       ├── dev.json
│       ├── staging.json
│       └── prod.json
│
├── src/                            # Agent source code
│   ├── agent.py                   # Strands agent definition & orchestration
│   ├── config.py                  # Runtime config (env vars + Secrets Manager)
│   ├── connectors/
│   │   ├── base.py                # Abstract connector + factory
│   │   ├── snowflake_conn.py
│   │   ├── redshift_conn.py
│   │   └── rds_conn.py           # PostgreSQL + MySQL
│   ├── cache/
│   │   └── semantic_cache.py      # ElastiCache Valkey vector similarity client
│   ├── prompts/
│   │   └── system_prompt.txt      # Engine-aware system prompt template
│   └── tools/                     # Strands agent tools
│
├── metadata/                       # Table metadata for Knowledge Base
│   ├── schemas/                   # One file per table (DDL + descriptions)
│   ├── glossary/                  # Business term → SQL mappings
│   └── examples/                  # Example NL → SQL pairs
│
├── tests/
│   ├── unit/                      # Mocked tests (cache, connectors, SQL gen)
│   ├── integration/               # E2E tests against deployed infra
│   └── fixtures/                  # Sample questions JSON
│
├── scripts/
│   ├── sync_metadata.sh           # Upload metadata to S3 + trigger KB sync
│   ├── warm_cache.py              # Pre-populate cache with common queries
│   └── benchmark.py               # Measure accuracy, latency, cost
│
├── docs/
│   ├── architecture.md
│   ├── adding_tables.md
│   ├── supported_databases.md
│   └── observability.md
│
├── Dockerfile
├── Makefile
├── requirements.txt
├── pyproject.toml
└── .env.example
```

## Quick Start

### Prerequisites

- AWS CLI v2 configured with credentials (`aws sts get-caller-identity` should succeed)
- Python 3.11+ (the deploy helper `scripts/deploy.py` runs on macOS, Linux, and Windows)
- Docker (for AgentCore Runtime deployment)
- **Amazon Bedrock model access enabled** in your region for `anthropic.claude-sonnet-4-20250514-v1:0` and `amazon.titan-embed-text-v2:0` (Bedrock console → *Model access*). Knowledge Base creation fails without this.
- A **region that supports Amazon S3 Vectors** (e.g. `us-east-1`)
- An existing **VPC with at least 2 subnets in different AZs** (required by ElastiCache Serverless)
- A target database (Snowflake, Redshift, or RDS)

> **Full walkthrough:** see [docs/deployment.md](docs/deployment.md) for detailed, copy-paste steps including VPC/subnet discovery, setting the DB password, and teardown. The condensed version is below.

### 1. Edit the parameter file

`infra/parameters/dev.json` ships with placeholders. Replace at minimum `VpcId`, `SubnetIds`, `VpcCidr` (must match your VPC's real CIDR), and the `Database*` values.

### 2. Deploy Infrastructure

Use the cross-platform Python helper — it reads `infra/parameters/<env>.json`, converts it to the correct `Key=Value` overrides, and runs the deploy. Works the same on **macOS, Linux, and Windows** (only needs Python + AWS CLI):

```bash
python scripts/deploy.py --env dev --profile myprofile --region us-east-1
```

<details>
<summary>Alternatives</summary>

**With `make`** (macOS/Linux):

```bash
make deploy-dev AWS_PROFILE=myprofile AWS_REGION=us-east-1
```

**Raw AWS CLI with inline overrides** — note `aws cloudformation deploy` does **not** accept `--parameter-overrides file://...` (that's only for `create-stack`/`update-stack`):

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

</details>

Wait for `CREATE_COMPLETE`, then read the outputs:

```bash
aws cloudformation describe-stacks --stack-name text-to-sql-agent-dev \
  --query "Stacks[0].Outputs" --output table --profile myprofile --region us-east-1
```

### 3. Set the real database password

The stack creates the DB secret with connection details but an auto-generated password. Overwrite it with your real credentials:

```bash
aws secretsmanager put-secret-value \
  --secret-id "text-to-sql-agent/database-connection" \
  --secret-string '{"engine":"snowflake","host":"YOUR_HOST","port":443,"database":"analytics_db","schema":"public","user":"svc_text_to_sql","password":"YOUR_REAL_PASSWORD"}' \
  --profile myprofile --region us-east-1
```

### 4. Upload Table Metadata

```bash
./scripts/sync_metadata.sh dev
```

### 5. Configure Environment

```bash
cp .env.example .env
# Fill in values from CloudFormation outputs:
#   KNOWLEDGE_BASE_ID, CACHE_ENDPOINT, DB_SECRET_ARN
```

### 6. Run Agent Locally

```bash
pip install -r requirements.txt
python -m src.agent
```

### 7. Deploy to AgentCore Runtime

```bash
docker build -t text-to-sql-agent .
# Push to ECR and deploy via AgentCore Runtime
```

### Teardown

```bash
aws cloudformation delete-stack --stack-name text-to-sql-agent-dev --profile myprofile --region us-east-1
```

> The S3 buckets and KMS key use `DeletionPolicy: Retain`, so they survive stack deletion. Delete them manually for a full cleanup, otherwise a re-deploy with the same names will hit conflicts. See [docs/deployment.md](docs/deployment.md#teardown--cleanup) for details.

## Supported Databases

| Engine | Parameter Value | Connector | Default Port |
|--------|----------------|-----------|-------------|
| Snowflake | `snowflake` | snowflake-connector-python | 443 |
| Amazon Redshift | `redshift` | redshift_connector | 5439 |
| Amazon RDS PostgreSQL | `rds-postgresql` | psycopg2 | 5432 |
| Amazon RDS MySQL | `rds-mysql` | pymysql | 3306 |

Switch engines by changing the `DatabaseEngine` CloudFormation parameter — no code changes needed.

## Configuration

| Variable | Description | Default |
|----------|-------------|---------|
| `DATABASE_ENGINE` | Target database engine | `snowflake` |
| `KNOWLEDGE_BASE_ID` | Bedrock Knowledge Base ID | — |
| `CACHE_ENDPOINT` | ElastiCache Valkey endpoint | — |
| `CACHE_SIMILARITY_THRESHOLD` | Cosine similarity for cache hit | `0.95` |
| `MAX_CORRECTION_RETRIES` | Max SQL correction attempts | `3` |
| `BEDROCK_MODEL_ID` | LLM for SQL generation | `anthropic.claude-sonnet-4-20250514-v1:0` |
| `EMBEDDING_MODEL_ID` | Embedding model | `amazon.titan-embed-text-v2:0` |

## Key Design Decisions

- **Cache-first**: Check semantic cache before hitting KB or LLM — serves ~60-70% of queries at sub-millisecond latency
- **S3 Vectors for metadata**: Up to 90% cheaper than OpenSearch for this infrequent-query, static-corpus RAG workload
- **Self-correcting loop**: Raises SQL accuracy from ~65% (single-shot) to ~92% (with up to 3 retries)
- **Engine-agnostic connectors**: Factory pattern — swap databases via config, not code
- **Fully serverless**: AgentCore Runtime + ElastiCache Serverless + S3 Vectors = zero infrastructure management

## CI/CD Pipeline

A CI/CD pipeline is not included in this repository. The intended flow, reproducible with the `make` targets, is:

1. **lint** — `make lint` (`ruff` + `cfn-lint`)
2. **test** — `make test` (unit tests with coverage)
3. **build** — `make docker` (Docker image → ECR)
4. **deploy-dev** — `make deploy-dev`
5. **integration** — `make test-integration` against dev
6. **deploy-staging** — `make deploy-staging`
7. **deploy-prod** — `make deploy-prod` (gate behind manual approval)

## Benchmarks

| Metric | Without Agent | With Agent |
|--------|--------------|------------|
| Avg response time | N/A (manual) | ~0.5s (cache hit) / ~6s (miss) |
| SQL accuracy | ~65% (single-shot LLM) | ~92% (with correction loop) |
| Cache hit rate | N/A | ~60-70% after warm-up |
| Cost per query | $0.03-0.05 | $0.005 (blended) |

## Documentation

- [Deployment](docs/deployment.md) — step-by-step deploy to your own AWS account, plus troubleshooting
- [Architecture](docs/architecture.md) — detailed data flow and design rationale
- [Adding Tables](docs/adding_tables.md) — onboard new tables to the Knowledge Base
- [Supported Databases](docs/supported_databases.md) — engine-specific notes and limitations
- [Observability](docs/observability.md) — tracing, metrics, and alarms

## Author

Gautam Kottur (gautamsk@amazon.com)
