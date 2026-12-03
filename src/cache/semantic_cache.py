"""Semantic cache using Amazon MemoryDB (Valkey) with server-side vector similarity search."""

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
    Semantic similarity cache backed by Amazon MemoryDB for Valkey.

    Uses embedding vectors to find semantically similar past queries,
    avoiding redundant LLM + DB calls for questions with the same intent.

    MemoryDB exposes the vector search module (FT.CREATE / FT.SEARCH), so the
    KNN similarity search runs server-side. ElastiCache Serverless does not
    expose this module, which is why MemoryDB is the backing store here.
    """

    def __init__(
        self,
        endpoint: str,
        port: int = 6379,
        similarity_threshold: float = 0.70,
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
        Retrieve the nearest cached question by vector similarity.

        This is STAGE 1 (recall) of the two-stage cache. It returns the single
        nearest cached record when its cosine similarity is at or above the
        (deliberately loose) retrieve threshold, or None if nothing is close
        enough. The returned record ALWAYS includes the stored ``question`` and
        the computed ``similarity`` so the caller can run STAGE 2 (an LLM
        verification gate) before serving the answer. Because the threshold is
        loose, a returned record is a *candidate*, not a confirmed hit -- the
        caller must verify it (or treat a near-exact similarity as a fast-path
        hit). See ``src/tools/cache_lookup.py``.
        """
        # Use Valkey vector similarity search (VSS)
        query_vector = np.array(question_embedding, dtype=np.float32).tobytes()

        try:
            results = self._client.execute_command(
                "FT.SEARCH",
                "idx:queries",
                f"(*)=>[KNN 1 @embedding $query_vec AS score]",
                "PARAMS", "2", "query_vec", query_vector,
                "RETURN", "5", "score", "question", "sql", "result", "answer",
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
                    logger.info("cache_hit", similarity=similarity)
                    # Return the full record so callers can read sql/result/question.
                    # Values come back as bytes; decode and JSON-parse the result payload.
                    def _dec(key):
                        v = field_dict.get(key)
                        return v.decode() if isinstance(v, (bytes, bytearray)) else v
                    return {
                        "question": _dec(b"question"),
                        "sql": _dec(b"sql"),
                        "result": json.loads(field_dict[b"result"]),
                        "answer": _dec(b"answer"),
                        "similarity": similarity,
                    }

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
        answer: str = "",
    ) -> None:
        """Store a question-result pair in the cache."""
        doc_id = f"query:{hashlib.sha256(question.encode()).hexdigest()[:16]}"
        vector = np.array(question_embedding, dtype=np.float32).tobytes()

        payload = {
            "question": question,
            "sql": sql,
            "result": json.dumps(result),
            "answer": answer,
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

    def store_answer(
        self,
        question: str,
        question_embedding: list[float],
        answer: str,
    ) -> None:
        """Set the final answer for a question without touching its SQL or rows.

        If the agent already cached the SQL and result for this question,
        only the answer field is added. Otherwise a new entry is created with
        empty SQL and result fields.
        """
        doc_id = f"query:{hashlib.sha256(question.encode()).hexdigest()[:16]}"
        vector = np.array(question_embedding, dtype=np.float32).tobytes()
        try:
            exists = self._client.exists(doc_id)
            pipe = self._client.pipeline()
            if exists:
                pipe.hset(doc_id, mapping={"answer": answer, "timestamp": int(time.time())})
            else:
                pipe.hset(doc_id, mapping={
                    "question": question,
                    "sql": "",
                    "result": json.dumps([]),
                    "answer": answer,
                    "embedding": vector,
                    "timestamp": int(time.time()),
                })
            pipe.expire(doc_id, self._ttl)
            pipe.execute()
            logger.info("cache_answer_stored", doc_id=doc_id, merged=bool(exists))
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
                # sql and result are stored on the hash and returned by lookup().
                # They must be declared in the index schema, otherwise FT.SEARCH
                # RETURN fails with "Unknown field found: result".
                "sql", "TEXT",
                "result", "TEXT",
                "answer", "TEXT",
                "embedding", "VECTOR", "FLAT", "6",
                    "TYPE", "FLOAT32",
                    "DIM", str(self._dimension),
                    "DISTANCE_METRIC", "COSINE",
            )
            logger.info("cache_index_created")
