"""End-to-end integration test for the Text-to-SQL agent."""

import os

import pytest

pytestmark = pytest.mark.integration


@pytest.fixture
def knowledge_base_id():
    """Get KB ID from environment."""
    kb_id = os.environ.get("KNOWLEDGE_BASE_ID")
    if not kb_id:
        pytest.skip("KNOWLEDGE_BASE_ID not set — run against deployed environment")
    return kb_id


@pytest.fixture
def cache_endpoint():
    """Get cache endpoint from environment."""
    endpoint = os.environ.get("CACHE_ENDPOINT")
    if not endpoint:
        pytest.skip("CACHE_ENDPOINT not set — run against deployed environment")
    return endpoint


class TestAgentEndToEnd:
    """End-to-end tests — require deployed infrastructure."""

    def test_simple_count_query(self, knowledge_base_id, cache_endpoint):
        """Test a basic count query executes successfully."""
        from src.agent import create_agent

        agent = create_agent()
        result = agent("How many counterparties are there?")

        # Should contain a number in the response
        assert any(char.isdigit() for char in str(result))

    def test_cache_hit_on_repeat_question(self, cache_endpoint):
        """Test that asking the same question twice hits cache."""
        from src.cache.semantic_cache import SemanticCache

        cache = SemanticCache(endpoint=cache_endpoint)

        # Store a known result
        question = "what is our total APAC exposure"
        embedding = [0.1] * 1024  # simplified
        cache.store(
            question=question,
            question_embedding=embedding,
            sql="SELECT SUM(notional_amount) FROM public.counterparty_exposure WHERE region='APAC'",
            result=[{"sum": 150000000}],
        )

        # Lookup should hit
        result = cache.lookup(question_embedding=embedding)
        assert result is not None
        assert result[0]["sum"] == 150000000

    def test_error_correction_on_typo(self, knowledge_base_id):
        """Test that the agent corrects a deliberate schema typo."""
        from src.agent import create_agent

        agent = create_agent()

        # A question that might initially generate wrong column name
        result = agent("Show me the expsure_date and notional for recent exposures")

        # Should succeed (agent corrects ordr_date → order_date)
        assert "error" not in str(result).lower() or "exposure_date" in str(result)
