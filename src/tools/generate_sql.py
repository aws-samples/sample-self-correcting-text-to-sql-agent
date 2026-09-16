"""SQL generation tool — retrieves schema context from a Bedrock Knowledge
Base and uses an LLM to translate a natural-language question into SQL.

The tool follows a two-step Retrieve-then-Generate pattern:
1.  Call the Bedrock KB *Retrieve* API to fetch relevant table/column
    metadata that matches the question.
2.  Send the retrieved context together with the question to the Bedrock
    model to produce a syntactically correct SQL statement for the
    configured database engine.
"""

from __future__ import annotations

import json
from typing import Any

import boto3
import structlog
from strands import tool

from src.config import Settings

logger = structlog.get_logger()


def _get_settings() -> Settings:
    return Settings()


_SQL_GENERATION_PROMPT = """\
You are an expert SQL analyst.  Given the database schema context and a
natural-language question, generate a single, syntactically correct
{engine} SQL query that answers the question.

RULES:
- Use ONLY the tables and columns described in the schema context.
- Do NOT use SELECT *; always enumerate columns explicitly.
- Add a LIMIT 1000 unless the question explicitly asks for all rows.
- Output ONLY the SQL query inside a ```sql code fence, followed by a
  one-sentence explanation.

SCHEMA CONTEXT:
{schema_context}

QUESTION: {question}
"""


def _retrieve_schema_context(
    question: str,
    settings: Settings,
) -> str:
    """Retrieve relevant table/column metadata from the Bedrock Knowledge Base.

    Uses the *Retrieve* API so we get raw passages that can be injected
    into the generation prompt (as opposed to RetrieveAndGenerate which
    would produce a final answer).
    """
    client = boto3.client(
        "bedrock-agent-runtime",
        region_name=settings.aws_region,
    )

    response = client.retrieve(
        knowledgeBaseId=settings.knowledge_base_id,
        retrievalQuery={"text": question},
        retrievalConfiguration={
            "vectorSearchConfiguration": {
                "numberOfResults": 10,
            }
        },
    )

    passages: list[str] = []
    for result in response.get("retrievalResults", []):
        text = result.get("content", {}).get("text", "")
        if text:
            passages.append(text.strip())

    context = "\n\n---\n\n".join(passages) if passages else ""
    logger.info(
        "schema_context_retrieved",
        passages=len(passages),
        chars=len(context),
    )
    return context


def _invoke_model(
    prompt: str,
    settings: Settings,
) -> dict[str, str]:
    """Call the Bedrock model (Converse API) to generate SQL from the prompt.

    Returns {"sql": "…", "explanation": "…"}.
    """
    client = boto3.client("bedrock-runtime", region_name=settings.aws_region)

    response = client.converse(
        modelId=settings.bedrock_model_id,
        messages=[
            {
                "role": "user",
                "content": [{"text": prompt}],
            }
        ],
        inferenceConfig={
            "maxTokens": 2048,
            "temperature": 0.0,
        },
    )

    raw_text: str = (
        response["output"]["message"]["content"][0]["text"]
    )

    return _parse_model_output(raw_text)


def _parse_model_output(text: str) -> dict[str, str]:
    """Extract the SQL block and explanation from the model's response."""
    sql = ""
    explanation = ""

    if "```sql" in text:
        parts = text.split("```sql", 1)
        after = parts[1]
        sql_block, *rest = after.split("```", 1)
        sql = sql_block.strip()
        if rest:
            explanation = rest[0].strip()
    elif "```" in text:
        parts = text.split("```", 1)
        after = parts[1]
        sql_block, *rest = after.split("```", 1)
        sql = sql_block.strip()
        if rest:
            explanation = rest[0].strip()
    else:
        # Fallback: treat the whole response as SQL
        sql = text.strip()

    return {"sql": sql, "explanation": explanation}


# ---------------------------------------------------------------------------
# Strands Tool
# ---------------------------------------------------------------------------


@tool
def generate_sql(question: str, schema_context: str) -> dict[str, Any]:
    """Generate a SQL query from a natural-language question.

    The tool first retrieves relevant table and column metadata from the
    Bedrock Knowledge Base, merges it with any caller-supplied schema
    context, then asks the configured LLM to produce an executable SQL
    statement for the target database engine.

    Args:
        question:       The user's natural-language question.
        schema_context: Additional schema hints already known by the agent
                        (may be empty; KB retrieval supplements this).

    Returns:
        {
            "status": "generated",
            "sql": "<the SQL query>",
            "explanation": "<one-sentence explanation>",
            "schema_passages": <number of KB passages used>,
        }
        or {"status": "error", "error_message": "…"} on failure.
    """
    settings = _get_settings()
    logger.info("generate_sql_start", question=question)

    try:
        # Step 1 — Retrieve schema metadata from Knowledge Base
        kb_context = ""
        if settings.knowledge_base_id:
            kb_context = _retrieve_schema_context(question, settings)

        # Merge caller-supplied context with KB-retrieved context
        merged_context = "\n\n".join(
            part for part in [schema_context, kb_context] if part
        )

        if not merged_context:
            logger.warning("generate_sql_no_context", question=question)
            merged_context = (
                "No schema context available. Generate your best guess "
                "and note that the query may need correction."
            )

        # Step 2 — Generate SQL via Bedrock model
        prompt = _SQL_GENERATION_PROMPT.format(
            engine=settings.database_engine,
            schema_context=merged_context,
            question=question,
        )

        result = _invoke_model(prompt, settings)

        logger.info(
            "generate_sql_success",
            sql_length=len(result["sql"]),
            question=question,
        )
        return {
            "status": "generated",
            "sql": result["sql"],
            "explanation": result["explanation"],
            "schema_passages": len(kb_context.split("---")) if kb_context else 0,
        }

    except Exception as exc:
        logger.error("generate_sql_error", error=str(exc), question=question)
        return {"status": "error", "error_message": str(exc)}
