"""Unit tests for semantic cache."""

from unittest.mock import MagicMock, patch

import pytest


class TestSemanticCache:
    """Tests for the ElastiCache Valkey semantic cache client."""

    @patch("redis.Redis")
    def test_cache_hit_returns_result(self, mock_redis_cls):
        """Test that a high-similarity match returns cached result."""
        from src.cache.semantic_cache import SemanticCache

        mock_client = MagicMock()
        mock_redis_cls.return_value = mock_client

        # Simulate FT.SEARCH returning a close match (distance = 0.02 → similarity = 0.98)
        mock_client.execute_command.return_value = [
            1,  # total results
            b"query:abc123",
            [b"score", b"0.02", b"question", b"what is APAC exposure", b"result", b'[{"exposure": 50000000}]'],
        ]

        cache = SemanticCache(endpoint="localhost", similarity_threshold=0.95)
        result = cache.lookup(question_embedding=[0.1] * 1024)

        assert result is not None
        assert result == [{"exposure": 50000000}]

    @patch("redis.Redis")
    def test_cache_miss_on_low_similarity(self, mock_redis_cls):
        """Test that a low-similarity match returns None."""
        from src.cache.semantic_cache import SemanticCache

        mock_client = MagicMock()
        mock_redis_cls.return_value = mock_client

        # Simulate low similarity (distance = 0.20 → similarity = 0.80, below threshold)
        mock_client.execute_command.return_value = [
            1,
            b"query:abc123",
            [b"score", b"0.20", b"question", b"unrelated question", b"result", b'[]'],
        ]

        cache = SemanticCache(endpoint="localhost", similarity_threshold=0.95)
        result = cache.lookup(question_embedding=[0.1] * 1024)

        assert result is None

    @patch("redis.Redis")
    def test_store_sets_ttl(self, mock_redis_cls):
        """Test that cached entries get a TTL."""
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
        )

        mock_pipe.expire.assert_called_once()
        ttl_arg = mock_pipe.expire.call_args[0][1]
        assert ttl_arg == 86400  # 24 * 3600

    @patch("redis.Redis")
    def test_graceful_on_connection_error(self, mock_redis_cls):
        """Test that cache errors don't crash the agent."""
        from src.cache.semantic_cache import SemanticCache

        mock_client = MagicMock()
        mock_redis_cls.return_value = mock_client
        mock_client.execute_command.side_effect = ConnectionError("connection refused")

        cache = SemanticCache(endpoint="localhost")
        result = cache.lookup(question_embedding=[0.1] * 1024)

        # Should return None gracefully, not raise
        assert result is None
