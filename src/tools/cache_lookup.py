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
from src.cache.verify import normalize_question, verify_match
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
        similarity_threshold=settings.cache_retrieve_threshold,
        ttl_hours=settings.cache_ttl_hours,
    )


def _embed(text: str, settings: Settings) -> list[float]:
    """Generate an embedding vector using Amazon Bedrock Titan Embeddings.

    Returns a list of floats representing the text embedding.

    The text is normalized first (see ``normalize_question``) so paraphrases
    that differ only in their leading stem embed closer together. Both the
    lookup and the write paths embed via this function, so stored vectors and
    query vectors are normalized consistently.
    """
    client = boto3.client("bedrock-runtime", region_name=settings.aws_region)
    response = client.invoke_model(
        modelId=settings.embedding_model_id,
        contentType="application/json",
        accept="application/json",
        body=json.dumps({"inputText": normalize_question(text)}),
    )
    body = json.loads(response["body"].read())
    return body["embedding"]


def _verified_lookup(question: str, settings: Settings) -> dict[str, Any] | None:
    """Two-stage cache retrieval: embedding recall + LLM verification.

    Stage 1 (recall): embed ``question`` and retrieve the nearest cached record
    at the loose retrieve threshold (``cache_retrieve_threshold``).
    Stage 2 (precision): decide whether the candidate may be served:
      * similarity >= ``cache_exact_match_threshold`` -> near-exact repeat,
        served immediately WITHOUT an LLM call (fast path);
      * otherwise, if verification is enabled, a cheap LLM confirms the
        candidate truly asks for the same thing before it is served;
      * if verification is disabled, only the fast path can produce a hit.

    Returns the cached record (with a ``verified`` flag and ``match_type``) on a
    confirmed hit, or None. Never raises -- cache problems degrade to a miss so
    the agent can always fall through to the full pipeline.
    """
    try:
        cache = _build_cache(settings)
        cache.ensure_index()
        embedding = _embed(question, settings)
        candidate = cache.lookup(question_embedding=embedding)
    except Exception as exc:
        logger.warning("cache_retrieve_error", error=str(exc), question=question)
        return None

    if candidate is None:
        return None

    similarity = candidate.get("similarity") or 0.0
    cached_question = candidate.get("question", "")

    # Fast path: a near-exact repeat is served without spending an LLM call.
    if similarity >= settings.cache_exact_match_threshold:
        candidate["verified"] = True
        candidate["match_type"] = "exact"
        logger.info("cache_fastpath_hit", similarity=similarity)
        return candidate

    # Stage 2: LLM verification gate for looser (paraphrase) candidates.
    if not settings.cache_verification_enabled:
        return None

    verified = verify_match(
        incoming_question=question,
        cached_question=cached_question,
        model_id=settings.cache_verify_model_id,
        region=settings.aws_region,
    )
    if verified:
        candidate["verified"] = True
        candidate["match_type"] = "verified"
        logger.info("cache_verified_hit", similarity=similarity)
        return candidate

    logger.info("cache_verify_rejected", similarity=similarity)
    return None


# ---------------------------------------------------------------------------
# Strands Tools
# ---------------------------------------------------------------------------


@tool
def cache_lookup(question: str) -> dict[str, Any]:
    """Look up the semantic cache for a previously answered question.

    Runs the two-stage cache: a loose embedding similarity search retrieves the
    nearest cached question, then a cheap LLM verification gate confirms the
    candidate truly asks for the same thing before it is reported as a hit
    (a near-exact match skips verification via the fast path). This prevents
    serving a cached answer for a question that merely shares vocabulary but
    asks for the opposite thing.

    Args:
        question: The natural-language question to look up.

    Returns:
        On hit:  {"status": "hit", "sql": "…", "result": …, "similarity": 0.97}
        On miss: {"status": "miss", "question": "…"}
    """
    settings = _get_settings()
    logger.info("cache_lookup_start", question=question)

    try:
        cached = _verified_lookup(question, settings)

        if cached is not None:
            logger.info("cache_lookup_hit", question=question)
            return {
                "status": "hit",
                "sql": cached.get("sql", ""),
                "result": cached.get("result"),
                "answer": cached.get("answer", ""),
                "question": cached.get("question", question),
                "similarity": cached.get("similarity"),
                "match_type": cached.get("match_type"),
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
    answer: str = "",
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
        answer:     The final natural-language answer returned to the user.
                    Storing it lets a future high-confidence hit be served
                    directly without re-invoking the LLM.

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
            answer=answer,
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
