# Architecture

## Overview

The Text-to-SQL agent is a serverless, self-correcting system that converts natural language questions into SQL and executes them against a configured database (Snowflake, Redshift, or RDS).

## Data Flow

```
┌──────────────┐     ┌──────────────────────────────────┐     ┌────────────┐
│   User       │────▶│   AgentCore Runtime               │────▶│  Database  │
│   (NL Query) │     │   (Strands Agent)                 │     │  (SF/RS/RDS)│
└──────────────┘     └──────────────────────────────────┘     └────────────┘
                              │          │          │
                     ┌────────┘          │          └────────┐
                     ▼                   ▼                   ▼
              ┌─────────────┐  ┌─────────────────┐  ┌────────────────┐
              │ ElastiCache │  │ Bedrock KB      │  │ Bedrock LLM    │
              │ (Sem Cache) │  │ + S3 Vectors    │  │ (Claude Sonnet)│
              └─────────────┘  └─────────────────┘  └────────────────┘
```

## Step-by-Step Flow

### 1. Semantic Cache Lookup
- Incoming question is embedded using Titan Embeddings V2
- The embedding is searched against ElastiCache Valkey using vector similarity (FT.SEARCH)
- If cosine similarity ≥ 0.95, return cached SQL + results immediately (~0.5s)
- If cache miss, proceed to step 2

### 2. Metadata Retrieval (RAG)
- Query Bedrock Knowledge Base with the natural language question
- KB retrieves relevant table schemas, column descriptions, and business glossary
- S3 Vectors provides the vector store (cost-optimized for this infrequent access pattern)
- Retrieved context is passed to the LLM

### 3. SQL Generation
- Claude Sonnet 4 generates SQL using:
  - The original question
  - Retrieved metadata context
  - Engine-specific guidelines (Snowflake/Redshift/PostgreSQL/MySQL)
- Safety check: reject any DML/DDL statements
- Add LIMIT 100 if not present

### 4. Execution + Error Correction Loop
- Execute SQL against the configured database
- If execution succeeds → proceed to step 5
- If execution fails:
  - Classify error (syntax / invalid column / bad filter / timeout)
  - Feed error + original context back to LLM
  - Generate corrected SQL
  - Retry (max 3 attempts)

### 5. Cache Write-Through
- On successful execution, store:
  - Question embedding (vector)
  - Original question (text)
  - Generated SQL
  - Query results
  - TTL based on query type

### 6. Response
- Format results as natural language summary + data table
- Return to user

## Cost Optimization

| Layer | Mechanism | Savings |
|-------|-----------|---------|
| Prompt caching | Bedrock caches system prompt + tool definitions | ~90% input token cost |
| Semantic cache | ElastiCache Valkey serves repeated questions | ~60-70% of queries avoid LLM |
| S3 Vectors | Cheaper than OpenSearch for infrequent metadata queries | ~90% vector store cost |
| Correction loop | Avoids user re-asking on failures | Reduces total interactions |

## Security

- Agent runs with read-only database access (AgentCore Identity)
- Snowflake/Redshift credentials stored in Secrets Manager
- All traffic within VPC (PrivateLink for Snowflake)
- Full audit trail via AgentCore Observability
- Input/output guardrails available via Bedrock Guardrails
