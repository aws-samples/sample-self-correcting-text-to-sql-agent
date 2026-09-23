"""Unit tests for the two-stage semantic cache.

Stage 1 is embedding recall (SemanticCache.lookup, backed by MemoryDB vector
search). Stage 2 is an LLM verification gate (src.cache.verify) plus a
near-exact fast path, wired together in src.tools.cache_lookup._verified_lookup.
"""

from unittest.mock import MagicMock, patch

import pytest


class TestSemanticCache:
    """Tests for the Amazon MemoryDB (Valkey) semantic cache client (stage 1)."""

    @patch("redis.Redis")
    def test_cache_hit_returns_record(self, mock_redis_cls):
        """A match at/above the retrieve threshold returns the full record."""
        from src.cache.semantic_cache import SemanticCache

        mock_client = MagicMock()
        mock_redis_cls.return_value = mock_client

        # distance = 0.02 -> similarity = 0.98, above the 0.70 retrieve threshold
        mock_client.execute_command.return_value = [
            1,
            b"query:abc123",
            [
                b"score", b"0.02",
                b"question", b"what is APAC exposure",
                b"sql", b"SELECT 1",
                b"result", b'[{"exposure": 50000000}]',
                b"answer", b"Total APAC exposure is $50M.",
            ],
        ]

        cache = SemanticCache(endpoint="localhost", similarity_threshold=0.70)
        result = cache.lookup(question_embedding=[0.1] * 1024)

        assert result is not None
        # lookup now returns the full record (dict), not just the rows.
        assert result["question"] == "what is APAC exposure"
        assert result["result"] == [{"exposure": 50000000}]
        assert result["answer"] == "Total APAC exposure is $50M."
        assert result["similarity"] == pytest.approx(0.98)

    @patch("redis.Redis")
    def test_cache_miss_below_retrieve_threshold(self, mock_redis_cls):
        """A candidate below the loose retrieve threshold returns None."""
        from src.cache.semantic_cache import SemanticCache

        mock_client = MagicMock()
        mock_redis_cls.return_value = mock_client

        # distance = 0.40 -> similarity = 0.60, below the 0.70 retrieve threshold
        mock_client.execute_command.return_value = [
            1,
            b"query:abc123",
            [
                b"score", b"0.40",
                b"question", b"unrelated question",
                b"sql", b"",
                b"result", b"[]",
                b"answer", b"",
            ],
        ]

        cache = SemanticCache(endpoint="localhost", similarity_threshold=0.70)
        result = cache.lookup(question_embedding=[0.1] * 1024)

        assert result is None

    @patch("redis.Redis")
    def test_store_sets_ttl(self, mock_redis_cls):
        """Cached entries get a TTL."""
        from src.cache.semantic_cache import SemanticCache

        mock_client = MagicMock()
        mock_redis_cls.return_value = mock_client
        mock_pipe = MagicMock()
        mock_client.pipeline.return_value = mock_pipe

        cache = SemanticCache(endpoint="localhost", ttl_hours=24)
        cache.store(
            question="total APAC exposure",
            question_embedding=[0.1] * 1024,
            sql="SELECT SUM(notional_amount) FROM counterparty_exposure",
            result=[{"sum": 50000}],
            answer="Total APAC exposure is $50k.",
        )

        mock_pipe.expire.assert_called_once()
        ttl_arg = mock_pipe.expire.call_args[0][1]
        assert ttl_arg == 86400  # 24 * 3600

    @patch("redis.Redis")
    def test_graceful_on_connection_error(self, mock_redis_cls):
        """Cache errors don't crash the agent -- lookup returns None."""
        from src.cache.semantic_cache import SemanticCache

        mock_client = MagicMock()
        mock_redis_cls.return_value = mock_client
        mock_client.execute_command.side_effect = ConnectionError("connection refused")

        cache = SemanticCache(endpoint="localhost")
        result = cache.lookup(question_embedding=[0.1] * 1024)

        assert result is None


class TestNormalize:
    """Stage-1 query normalization applied before embedding."""

    def test_strips_leading_stem_and_punctuation(self):
        from src.cache.verify import normalize_question

        assert normalize_question("Show me total APAC exposure") == "total apac exposure"
        assert normalize_question("What is our net MTM by desk?") == "our net mtm by desk"

    def test_meaning_words_preserved(self):
        from src.cache.verify import normalize_question

        # normalization must NOT strip meaning-bearing words
        assert "inactive" in normalize_question("Which inactive counterparties?")
        assert "bottom" in normalize_question("Show bottom 10 counterparties")


class TestVerifyGate:
    """Stage-2 LLM verification gate."""

    def _mk_client(self, reply: str):
        import io

        client = MagicMock()
        payload = {"content": [{"text": reply}]}
        body = MagicMock()
        body.read.return_value = __import__("json").dumps(payload).encode()
        client.invoke_model.return_value = {"body": body}
        return client

    def test_verify_yes(self):
        from src.cache.verify import verify_match

        client = self._mk_client("YES")
        assert verify_match("q a", "q b", "model", "us-east-1", client=client) is True

    def test_verify_no(self):
        from src.cache.verify import verify_match

        client = self._mk_client("NO")
        assert verify_match("q a", "q b", "model", "us-east-1", client=client) is False

    def test_verify_fails_closed_on_error(self):
        from src.cache.verify import verify_match

        client = MagicMock()
        client.invoke_model.side_effect = RuntimeError("bedrock down")
        # An error must be treated as "not a match" so we never serve a wrong answer.
        assert verify_match("q a", "q b", "model", "us-east-1", client=client) is False


class TestVerifiedLookup:
    """The two-stage orchestration: recall + fast-path/verify."""

    def _settings(self):
        from src.config import Settings

        return Settings(
            cache_endpoint="localhost",
            cache_retrieve_threshold=0.70,
            cache_exact_match_threshold=0.97,
            cache_verification_enabled=True,
            cache_verify_model_id="model",
            aws_region="us-east-1",
        )

    @patch("src.tools.cache_lookup.verify_match")
    @patch("src.tools.cache_lookup._build_cache")
    @patch("src.tools.cache_lookup._embed")
    def test_fast_path_skips_verification(self, mock_embed, mock_build, mock_verify):
        """A near-exact similarity is served WITHOUT an LLM verification call."""
        from src.tools.cache_lookup import _verified_lookup

        mock_embed.return_value = [0.1] * 1024
        cache = MagicMock()
        cache.lookup.return_value = {
            "question": "total apac exposure", "sql": "SELECT 1",
            "result": [{"x": 1}], "answer": "A", "similarity": 0.985,
        }
        mock_build.return_value = cache

        out = _verified_lookup("Show me total APAC exposure", self._settings())
        assert out is not None
        assert out["match_type"] == "exact"
        mock_verify.assert_not_called()  # fast path: no LLM call

    @patch("src.tools.cache_lookup.verify_match", return_value=True)
    @patch("src.tools.cache_lookup._build_cache")
    @patch("src.tools.cache_lookup._embed")
    def test_paraphrase_served_when_verified(self, mock_embed, mock_build, mock_verify):
        from src.tools.cache_lookup import _verified_lookup

        mock_embed.return_value = [0.1] * 1024
        cache = MagicMock()
        cache.lookup.return_value = {
            "question": "total apac exposure", "sql": "SELECT 1",
            "result": [{"x": 1}], "answer": "A", "similarity": 0.82,
        }
        mock_build.return_value = cache

        out = _verified_lookup("aggregate exposure across APAC counterparties", self._settings())
        assert out is not None
        assert out["match_type"] == "verified"
        mock_verify.assert_called_once()

    @patch("src.tools.cache_lookup.verify_match", return_value=False)
    @patch("src.tools.cache_lookup._build_cache")
    @patch("src.tools.cache_lookup._embed")
    def test_distractor_rejected_when_not_verified(self, mock_embed, mock_build, mock_verify):
        """A retrieved-but-unverified candidate (antonym distractor) is a miss."""
        from src.tools.cache_lookup import _verified_lookup

        mock_embed.return_value = [0.1] * 1024
        cache = MagicMock()
        cache.lookup.return_value = {
            "question": "top 10 counterparties by exposure", "sql": "SELECT 1",
            "result": [{"x": 1}], "answer": "A", "similarity": 0.91,
        }
        mock_build.return_value = cache

        out = _verified_lookup("bottom 10 counterparties by exposure", self._settings())
        assert out is None  # verified False -> not served
        mock_verify.assert_called_once()

    @patch("src.tools.cache_lookup._build_cache")
    @patch("src.tools.cache_lookup._embed")
    def test_no_candidate_is_miss(self, mock_embed, mock_build):
        from src.tools.cache_lookup import _verified_lookup

        mock_embed.return_value = [0.1] * 1024
        cache = MagicMock()
        cache.lookup.return_value = None
        mock_build.return_value = cache

        assert _verified_lookup("anything", self._settings()) is None
