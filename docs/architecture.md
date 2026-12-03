# Architecture

## Overview

The Text-to-SQL agent is a serverless, self-correcting system that converts natural language questions into SQL and executes them against a configured database (Snowflake, Redshift, or RDS).

## Data Flow

```
┌──────────────┐     ┌──────────────────────────────────┐     ┌────────────┐
│   User       │────▶│   AgentCore Runtime (VPC mode)    │────▶│  Database  │
│   (NL Query) │     │   (Strands Agent)                 │     │  (SF/RS/RDS)│
└──────────────┘     └──────────────────────────────────┘     └────────────┘
                              │          │          │
                     ┌────────┘          │          └────────┐
                     ▼                   ▼                   ▼
              ┌─────────────┐  ┌─────────────────┐  ┌────────────────┐
              │ MemoryDB    │  │ Bedrock KB      │  │ Bedrock LLM    │
              │ (Sem Cache) │  │ + S3 Vectors    │  │ (Sonnet 4.6)   │
              └─────────────┘  └─────────────────┘  └────────────────┘
```

## Step-by-Step Flow

### 1. Two-Stage Semantic Cache Lookup

The cache is checked before the KB or the SQL-generation LLM. It runs in two stages
because embedding similarity alone cannot separate genuine paraphrases from
questions that share vocabulary but ask for the opposite thing.

**Stage 1 — recall (embedding):**
- The incoming question is normalized (lowercased, leading stem stripped) and embedded with Titan Embeddings V2
- The embedding is searched against MemoryDB (Valkey) using vector similarity (FT.SEARCH)
- The nearest cached question is retrieved when cosine similarity ≥ `0.70` (a deliberately loose net); otherwise it is a cache miss → step 2

**Stage 2 — precision (LLM verification):**
- If the candidate's similarity ≥ `0.97` (near-exact repeat), it is served immediately with **no** LLM call (fast path, about 170 ms in our benchmark)
- Otherwise a low-cost, fast model (Claude Haiku 4.5) is asked one yes/no question: would the same SQL answer satisfy both the incoming and the cached question? It is instructed to watch for meaning-flipping words (active/inactive, top/bottom, next/last, collateralized/uncollateralized, counts vs sums, differing groupings)
- Only a **YES** serves the cached answer; a **NO** is treated as a miss → step 2. Verification fails closed (any error → miss), so the agent never serves a wrong cached answer on a cache fault

On a labeled eval set this design measured ~77% hit rate at 0% false positives,
versus 0% safe hits for any single embedding threshold. See
`benchmark/RESULTS.md`.

### 2. Metadata Retrieval (RAG)
- Query Bedrock Knowledge Base with the natural language question
- KB retrieves relevant table schemas, column descriptions, and business glossary
- S3 Vectors provides the vector store (cost-optimized for this infrequent access pattern)
- Retrieved context is passed to the LLM

### 3. SQL Generation
- Claude Sonnet 4.6 generates SQL using:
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
| Semantic cache | Two-stage cache serves repeated + verified-paraphrase questions | Hits bypass the full SQL-generation pipeline; a near-exact hit costs no LLM call, a verified paraphrase costs one low-cost Haiku call instead of Sonnet + correction loop |
| S3 Vectors | Billed by storage and queries, with no always-on compute | Low cost for a small, rarely queried metadata corpus |
| Correction loop | Avoids user re-asking on failures | Reduces total interactions |

> The semantic-cache saving depends on how many incoming questions repeat or
> paraphrase earlier ones — it is a function of your traffic, not a fixed rate.
> The stage-2 verification adds one small Haiku call on non-exact candidate hits;
> this is far cheaper than the Sonnet SQL-generation + correction pipeline it
> avoids, but it is not free, so the cache wins on repeated/paraphrased traffic
> rather than on every query.

## Security

- Agent runs with read-only database access; credentials come from Secrets Manager at runtime
- Snowflake/Redshift credentials stored in Secrets Manager
- All traffic within VPC (PrivateLink for Snowflake)
- A trace for every question in AgentCore Observability (see docs/agentcore.md)
- Input/output guardrails available via Bedrock Guardrails
