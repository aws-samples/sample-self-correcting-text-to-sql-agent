"""Semantic cache using ElastiCache Serverless (Valkey) with vector similarity."""

from __future__ import annotations

import hashlib
import json
import time
from typing import Any

import numpy as np
import redis
import structlog

logger = structlog.get_logger()


class SemanticCache:
    """
    Semantic similarity cache backed by ElastiCache Valkey.
    
    Uses embedding vectors to find semantically similar past queries,
    avoiding redundant LLM + DB calls for questions with the same intent.
    """

    def __init__(
        self,
        endpoint: str,
        port: int = 6379,
        similarity_threshold: float = 0.95,
        ttl_hours: int = 24,
        embedding_dimension: int = 1024,
    ):
        self._client = redis.Redis(
            host=endpoint,
            port=port,
            ssl=True,
            decode_responses=False,
        )
        self._threshold = similarity_threshold
        self._ttl = ttl_hours * 3600
        self._dimension = embedding_dimension
        logger.info("cache_initialized", endpoint=endpoint, threshold=similarity_threshold)

    def lookup(self, question_embedding: list[float]) -> dict[str, Any] | None:
        """
        Search cache for semantically similar question.
        Returns cached result if similarity >= threshold, else None.
        """
        # Use Valkey vector similarity search (VSS)
        query_vector = np.array(question_embedding, dtype=np.float32).tobytes()

        try:
            results = self._client.execute_command(
                "FT.SEARCH",
                "idx:queries",
                f"(*)=>[KNN 1 @embedding $query_vec AS score]",
                "PARAMS", "2", "query_vec", query_vector,
                "RETURN", "3", "score", "question", "result",
                "SORTBY", "score",
                "LIMIT", "0", "1",
                "DIALECT", "2",
            )

            if results and len(results) > 1:
                # Parse result: [total, doc_id, [field, value, ...]]
                fields = results[2]
                field_dict = dict(zip(fields[0::2], fields[1::2]))
                score = float(field_dict[b"score"])
                similarity = 1 - score  # VSS returns distance, we want similarity

                if similarity >= self._threshold:
                    cached_result = json.loads(field_dict[b"result"])
                    logger.info("cache_hit", similarity=similarity)
                    return cached_result

            logger.info("cache_miss")
            return None

        except Exception as e:
            logger.warning("cache_lookup_error", error=str(e))
            return None

    def store(
        self,
        question: str,
        question_embedding: list[float],
        sql: str,
        result: list[dict],
    ) -> None:
        """Store a question-result pair in the cache."""
        doc_id = f"query:{hashlib.sha256(question.encode()).hexdigest()[:16]}"
        vector = np.array(question_embedding, dtype=np.float32).tobytes()

        payload = {
            "question": question,
            "sql": sql,
            "result": json.dumps(result),
            "embedding": vector,
            "timestamp": int(time.time()),
        }

        try:
            pipe = self._client.pipeline()
            pipe.hset(doc_id, mapping=payload)
            pipe.expire(doc_id, self._ttl)
            pipe.execute()
            logger.info("cache_stored", doc_id=doc_id)
        except Exception as e:
            logger.warning("cache_store_error", error=str(e))

    def ensure_index(self) -> None:
        """Create the vector search index if it doesn't exist."""
        try:
            self._client.execute_command("FT.INFO", "idx:queries")
            logger.info("cache_index_exists")
        except redis.ResponseError:
            self._client.execute_command(
                "FT.CREATE", "idx:queries",
                "ON", "HASH",
                "PREFIX", "1", "query:",
                "SCHEMA",
                "question", "TEXT",
                "embedding", "VECTOR", "FLAT", "6",
                    "TYPE", "FLOAT32",
                    "DIM", str(self._dimension),
                    "DISTANCE_METRIC", "COSINE",
            )
            logger.info("cache_index_created")
