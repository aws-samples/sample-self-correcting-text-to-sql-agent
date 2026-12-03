# Self-Correcting Text-to-SQL Agent

A self-correcting Text-to-SQL agent built with **Strands Agents SDK** and **Amazon Bedrock AgentCore**. Translates natural language questions into SQL, executes against your data warehouse, and iteratively corrects errors — with a **two-stage semantic cache** that serves repeated and paraphrased questions without re-running the SQL-generation pipeline.

Supports **Snowflake**, **Amazon Redshift**, and **Amazon RDS** (PostgreSQL/MySQL).

## Architecture

```
User (Natural Language Question)
    → [1] Two-stage semantic cache (MemoryDB (Valkey)):
          stage 1 embedding recall (cosine ≥ 0.70) → stage 2 LLM verify (Haiku)
          → verified hit? → return cached answer (LLM SQL pipeline bypassed)
    → [2] Cache Miss → RAG Retrieval (Bedrock KB + S3 Vectors) → Table Metadata
    → [3] SQL Generation (Bedrock Claude Sonnet 4.6)
    → [4] Execute against DB → Error? → Correction Loop (max 3 retries)
    → [5] Cache Write-Through → Return result to user
```

### Two-stage cache — why two stages

A cache keyed on embedding similarity alone cannot be both safe and useful in
this domain. Measured on a labeled eval set, genuine paraphrases embed at cosine
~0.75–0.93 with Titan Embeddings V2, while antonym/negation distractors that
share vocabulary but ask for the opposite thing ("inactive" vs "active",
"bottom 10" vs "top 10", "matured in the last 90 days" vs "mature in the next
90 days") embed as high as 0.92–0.95. **No single similarity threshold separates
them** — a threshold loose enough to catch paraphrases also serves wrong answers.

So the cache uses two stages:

1. **Stage 1 — recall (embedding).** Embed the question (with light
   normalization) and retrieve the nearest cached question at a deliberately
   loose cosine threshold (`0.70`). This casts a wide net that includes real
   paraphrases and some distractors.
2. **Stage 2 — precision (LLM verification).** A low-cost, fast model
   (Claude Haiku) answers one yes/no question: would the same SQL answer satisfy
   both questions? Only a **YES** serves the cached answer. A near-exact match
   (cosine ≥ `0.97`) skips this call and is served directly (fast path).

On the eval set this took the cache from an unusable **0%** safe hit rate
(single threshold at 0.95) to **~77% hit rate at 0% false positives**. See
[benchmark/RESULTS.md](benchmark/RESULTS.md) for the full four-design comparison.

### AWS Services Used

| Service | Role |
|---------|------|
| **Amazon Bedrock AgentCore Runtime** | Managed agent hosting in VPC mode (see [docs/agentcore.md](docs/agentcore.md)) |
| **Strands Agents SDK** | Agent orchestration & tool-use |
| **Amazon Bedrock** (Claude Sonnet 4.6) | NL understanding + SQL generation |
| **Amazon Bedrock** (Claude Haiku 4.5) | Stage-2 cache-match verification (low-cost yes/no check) |
| **Amazon Bedrock Knowledge Bases** | RAG over table metadata |
| **Amazon S3 Vectors** | Cost-optimized vector store for KB |
| **Amazon MemoryDB (Valkey)** | Semantic cache (vector similarity search) |
| **Amazon ECR** | Container image for AgentCore Runtime |
| **AgentCore Observability** | A trace for every question, in the CloudWatch generative AI observability console |
| **AWS Secrets Manager** | Database credentials, read by the agent at runtime |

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
│   ├── runtime_app.py             # AgentCore Runtime entry point (wraps answer_question)
│   ├── config.py                  # Runtime config (env vars + Secrets Manager)
│   ├── connectors/
│   │   ├── base.py                # Abstract connector + factory
│   │   ├── snowflake_conn.py
│   │   ├── redshift_conn.py
│   │   └── rds_conn.py           # PostgreSQL + MySQL
│   ├── cache/
│   │   └── semantic_cache.py      # MemoryDB (Valkey) vector similarity client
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
│   ├── benchmark.py               # Measure accuracy, latency, cost
│   ├── deploy_agentcore.py        # Create/update/delete the AgentCore Runtime
│   └── invoke_agentcore.py        # Send questions to the deployed runtime
│
├── docs/
│   ├── architecture.md
│   ├── adding_tables.md
│   ├── supported_databases.md
│   ├── observability.md
│   └── agentcore.md               # Deploy and test on AgentCore Runtime
│
├── Dockerfile                     # Local container
├── Dockerfile.agentcore           # linux/arm64 image for AgentCore Runtime
├── Makefile
├── requirements.txt
├── pyproject.toml
└── .env.example
```

## Quick Start

### Prerequisites

- AWS CLI v2 configured with credentials (`aws sts get-caller-identity` should succeed)
- Python 3.11+ with `boto3` installed (`pip install -r requirements.txt`) — the deploy helper `scripts/deploy.py` uses the AWS SDK directly and runs on macOS, Linux, and Windows
- Docker with `buildx` (to build the linux/arm64 image for AgentCore Runtime)
- **Amazon Bedrock model access enabled** in your region for Claude Sonnet 4.6 (`us.anthropic.claude-sonnet-4-6`), Claude Haiku 4.5 (`us.anthropic.claude-haiku-4-5-20251001-v1:0`), and `amazon.titan-embed-text-v2:0` (Bedrock console → *Model access*). Knowledge Base creation fails without this.
- A **region that supports Amazon S3 Vectors** (e.g. `us-east-1`)
- An existing **VPC with at least 2 subnets in different AZs** (required by Amazon MemoryDB)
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

The stack's subnets must be private subnets with a NAT gateway or VPC endpoints, in Availability Zones that AgentCore Runtime supports. See [docs/agentcore.md](docs/agentcore.md) for the full steps and troubleshooting.

```bash
REPO_URI=$(aws cloudformation describe-stacks --stack-name text-to-sql-agent-dev \
  --query "Stacks[0].Outputs[?OutputKey=='AgentImageRepositoryUri'].OutputValue" --output text)
aws ecr get-login-password | docker login --username AWS --password-stdin ${REPO_URI%%/*}
docker buildx build --platform linux/arm64 -f Dockerfile.agentcore -t $REPO_URI:latest --push .

python scripts/deploy_agentcore.py --stack-name text-to-sql-agent-dev --region us-east-1
python scripts/invoke_agentcore.py --runtime-arn <RUNTIME_ARN> --prompt "What is our total exposure to APAC counterparties?"
```

### Teardown

```bash
aws cloudformation delete-stack --stack-name text-to-sql-agent-dev --profile myprofile --region us-east-1
```

> The two S3 buckets and the S3 Vectors bucket use `DeletionPolicy: Retain`, so they survive stack deletion. Delete them manually for a full cleanup, otherwise a re-deploy with the same names will hit conflicts. The KMS key is deleted with the stack (scheduled for deletion after a waiting period). See [docs/deployment.md](docs/deployment.md#teardown--cleanup) for details.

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
| `CACHE_ENDPOINT` | MemoryDB (Valkey) endpoint | — |
| `CACHE_RETRIEVE_THRESHOLD` | Stage-1 cosine similarity to retrieve a candidate (loose) | `0.70` |
| `CACHE_EXACT_MATCH_THRESHOLD` | At/above this, serve without LLM verification (fast path) | `0.97` |
| `CACHE_VERIFICATION_ENABLED` | Enable the stage-2 LLM verification gate | `true` |
| `CACHE_VERIFY_MODEL_ID` | Model for stage-2 verification | `us.anthropic.claude-haiku-4-5-20251001-v1:0` |
| `MAX_CORRECTION_RETRIES` | Max SQL correction attempts | `3` |
| `BEDROCK_MODEL_ID` | LLM for SQL generation | `us.anthropic.claude-sonnet-4-6` |
| `EMBEDDING_MODEL_ID` | Embedding model | `amazon.titan-embed-text-v2:0` |

## Key Design Decisions

- **Two-stage cache-first**: Check the semantic cache before hitting the KB or the SQL-generation LLM. Stage 1 retrieves a candidate by embedding similarity (loose, `0.70`); stage 2 confirms it with a low-cost Haiku yes/no call before serving. A near-exact repeat (`≥0.97`) is served with no LLM call at all. Measured at ~77% hit rate / 0% false positives on a labeled paraphrase eval set — a single embedding threshold could not do this safely.
- **S3 Vectors for metadata**: Up to 90% cheaper than OpenSearch for this infrequent-query, static-corpus RAG workload
- **Self-correcting loop**: Raises SQL accuracy from ~65% (single-shot) to ~92% (with up to 3 retries)
- **Engine-agnostic connectors**: Factory pattern — swap databases via config, not code
- **Managed hosting**: the agent runs on AgentCore Runtime in your VPC; MemoryDB is the one always-on component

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

Measured on a labeled evaluation set (8 base questions, 26 paraphrases, 24
antonym/negation distractors) and a small end-to-end run. These are honest,
reproducible numbers on a modest sample — not extrapolated production rates. See
[benchmark/RESULTS.md](benchmark/RESULTS.md) for methodology and the full data.

**Cache design comparison (paraphrase eval set):**

| Cache design | Hit rate | False-positive rate |
|--------------|----------|---------------------|
| Single threshold, Titan @0.95 | 0% | 0% |
| Single threshold, Titan normalized @0.93 | 15% | 0% |
| Cohere Embed v3 (best point) | 19% | 8% |
| **Two-stage (Titan recall @0.70 + Haiku verify)** | **77%** | **0%** |

**End-to-end (8-question set, Claude Sonnet 4.6):**

| Metric | Value |
|--------|-------|
| SQL accuracy | 8/8 correct, checked against the database (cold run) |
| Cold latency (cache miss, full pipeline) | 14.2 s mean (11.1–18.6 s) |
| Warm latency (near-exact fast-path hit) | 170 ms mean (about 85× faster) |
| Through AgentCore Runtime (client round trip) | 17.0 s cold, 400 ms warm |
| Sonnet usage per cold question | 5 calls, about 21k input and 1.7k output tokens |
| Verified paraphrase hit (stage-2 Haiku) | adds ~0.6s vs a fast-path hit; still far below the cold path |

> Caveats: the eval set is small (50 probes) and measures the embedding +
> verification behavior on labeled pairs, not a production hit rate on live
> traffic. The 85× warm figure is a best case (near-exact repeats). Numbers
> will vary with your data, question mix, and model versions.

## Documentation

- [Deployment](docs/deployment.md) — step-by-step deploy to your own AWS account, plus troubleshooting
- [AgentCore Runtime](docs/agentcore.md) — build, deploy, and test the agent on AgentCore Runtime with Observability
- [Architecture](docs/architecture.md) — detailed data flow and design rationale
- [Adding Tables](docs/adding_tables.md) — onboard new tables to the Knowledge Base
- [Supported Databases](docs/supported_databases.md) — engine-specific notes and limitations
- [Observability](docs/observability.md) — tracing, metrics, and alarms

## Contributing

Contributions are welcome — see [CONTRIBUTING.md](CONTRIBUTING.md). For questions
or issues, please open a GitHub issue on this repository.
