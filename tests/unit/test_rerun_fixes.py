"""Unit tests for the fixes found in the Sonnet 4.6 AgentCore rerun:
history is cleared between questions, the final answer no longer overwrites the
cached SQL and rows, and PostgreSQL "column ... does not exist" is a schema error."""

from unittest.mock import MagicMock, patch


class TestStoreAnswer:
    @patch("redis.Redis")
    def test_existing_entry_keeps_sql_and_result(self, mock_redis_cls):
        from src.cache.semantic_cache import SemanticCache

        client = MagicMock()
        client.exists.return_value = 1
        pipe = MagicMock()
        client.pipeline.return_value = pipe
        mock_redis_cls.return_value = client

        SemanticCache(endpoint="localhost").store_answer(
            question="net MTM by desk", question_embedding=[0.1] * 1024, answer="Repo leads."
        )

        mapping = pipe.hset.call_args.kwargs["mapping"]
        assert mapping["answer"] == "Repo leads."
        assert "sql" not in mapping and "result" not in mapping
        pipe.expire.assert_called_once()

    @patch("redis.Redis")
    def test_new_entry_is_created(self, mock_redis_cls):
        from src.cache.semantic_cache import SemanticCache

        client = MagicMock()
        client.exists.return_value = 0
        pipe = MagicMock()
        client.pipeline.return_value = pipe
        mock_redis_cls.return_value = client

        SemanticCache(endpoint="localhost").store_answer(
            question="q", question_embedding=[0.1] * 1024, answer="a"
        )

        mapping = pipe.hset.call_args.kwargs["mapping"]
        assert mapping["question"] == "q"
        assert mapping["answer"] == "a"
        assert "embedding" in mapping


class TestAnswerQuestionIsolation:
    def test_history_cleared_before_each_question(self):
        import src.agent as agent_mod

        agent = MagicMock()
        agent.messages = ["old question", "old answer"]
        agent.return_value = "fresh answer"

        with patch.object(agent_mod, "_get_settings"), \
             patch.object(agent_mod, "_verified_lookup", return_value=None), \
             patch.object(agent_mod, "_build_cache") as build, \
             patch.object(agent_mod, "_embed", return_value=[0.1] * 1024):
            out = agent_mod.answer_question(agent, "new question")

        assert agent.messages == []
        assert out["source"] == "agent"
        build.return_value.store_answer.assert_called_once()
        build.return_value.store.assert_not_called()


class TestPostgresSchemaErrors:
    def test_column_does_not_exist_is_schema(self):
        from src.tools.correct_sql import _classify_error

        assert _classify_error('column "x" does not exist') == "schema"
        assert _classify_error("function sum(text) does not exist") == "schema"
        assert _classify_error("ambiguous column name: desk") == "schema"
