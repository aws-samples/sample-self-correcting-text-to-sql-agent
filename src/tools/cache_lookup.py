"""Semantic cache tools — lookup and write for the Text-to-SQL agent.

These tools let the agent check whether a semantically similar question
has been answered before (cache hit) and store new question→SQL→result
mappings after successful execution.
"""

from __future__ import annotations

import json
from typing import Any

import boto3
import numpy as np
import structlog
from strands import tool

from src.cache.semantic_cache import SemanticCache
from src.config import Settings

logger = structlog.get_logger()


def _get_settings() -> Settings:
    """Return a shared Settings instance."""
    return Settings()


def _build_cache(settings: Settings) -> SemanticCache:
    """Construct a SemanticCache from application settings."""
    return SemanticCache(
        endpoint=settings.cache_endpoint,
        port=settings.cache_port,
        similarity_threshold=settings.cache_similarity_threshold,
        ttl_hours=settings.cache_ttl_hours,
    )


def _embed(text: str, settings: Settings) -> list[float]:
    """Generate an embedding vector using Amazon Bedrock Titan Embeddings.

    Returns a list of floats representing the text embedding.
    """
    client = boto3.client("bedrock-runtime", region_name=settings.aws_region)
    response = client.invoke_model(
        modelId=settings.embedding_model_id,
        contentType="application/json",
        accept="application/json",
        body=json.dumps({"inputText": text}),
    )
    body = json.loads(response["body"].read())
    return body["embedding"]


# ---------------------------------------------------------------------------
# Strands Tools
# ---------------------------------------------------------------------------


@tool
def cache_lookup(question: str) -> dict[str, Any]:
    """Look up the semantic cache for a previously answered question.

    Embeds the incoming question, then performs a vector similarity search
    against cached question–result pairs.  Returns a cache hit (with the
    stored SQL and result) when the cosine similarity exceeds the
    configured threshold, or a cache miss otherwise.

    Args:
        question: The natural-language question to look up.

    Returns:
        On hit:  {"status": "hit", "sql": "…", "result": …, "similarity": 0.97}
        On miss: {"status": "miss", "question": "…"}
    """
    settings = _get_settings()
    logger.info("cache_lookup_start", question=question)

    try:
        cache = _build_cache(settings)
        cache.ensure_index()

        embedding = _embed(question, settings)
        cached = cache.lookup(question_embedding=embedding)

        if cached is not None:
            logger.info("cache_lookup_hit", question=question)
            return {
                "status": "hit",
                "sql": cached.get("sql", ""),
                "result": cached.get("result"),
                "question": cached.get("question", question),
            }

        logger.info("cache_lookup_miss", question=question)
        return {"status": "miss", "question": question}

    except Exception as exc:
        logger.error("cache_lookup_error", error=str(exc), question=question)
        # Treat cache failures as a miss so the agent can proceed.
        return {"status": "miss", "question": question, "error": str(exc)}


@tool
def cache_write(
    question: str,
    sql: str,
    result: str,
    query_type: str,
) -> dict[str, Any]:
    """Write a question–SQL–result triple into the semantic cache.

    Called after a successful SQL execution so that future semantically
    similar questions can be served directly from the cache.

    Args:
        question:   The original natural-language question.
        sql:        The generated SQL query that was executed.
        result:     The JSON-serialized query result (stringified rows).
        query_type: Classification of the query (e.g. "aggregation",
                    "lookup", "join").

    Returns:
        {"status": "cached", "question": "…", "query_type": "…"}
        or {"status": "cache_write_error", "error": "…"} on failure.
    """
    settings = _get_settings()
    logger.info("cache_write_start", question=question, query_type=query_type)

    try:
        cache = _build_cache(settings)
        cache.ensure_index()

        embedding = _embed(question, settings)

        # Deserialize the result string so it's stored as structured data.
        try:
            result_data = json.loads(result)
        except (json.JSONDecodeError, TypeError):
            result_data = [{"raw": result}]

        cache.store(
            question=question,
            question_embedding=embedding,
            sql=sql,
            result=result_data,
        )

        logger.info("cache_write_success", question=question)
        return {
            "status": "cached",
            "question": question,
            "query_type": query_type,
        }

    except Exception as exc:
        logger.error("cache_write_error", error=str(exc), question=question)
        return {"status": "cache_write_error", "error": str(exc)}
