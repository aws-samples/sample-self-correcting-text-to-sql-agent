"""Unit tests for the SQL generation and SQL correction tools."""

import importlib
from types import SimpleNamespace
from unittest.mock import patch

import pytest


def _settings(knowledge_base_id: str = "", max_retries: int = 3) -> SimpleNamespace:
    return SimpleNamespace(
        aws_region="us-east-1",
        bedrock_model_id="us.anthropic.claude-sonnet-4-6",
        database_engine="rds-postgresql",
        knowledge_base_id=knowledge_base_id,
        max_correction_retries=max_retries,
    )


class TestParseModelOutput:
    """Tests for extracting SQL from the model response."""

    def test_sql_fence_and_explanation(self):
        from src.tools.generate_sql import _parse_model_output

        out = _parse_model_output(
            "```sql\nSELECT COUNT(*) FROM public.counterparties\n```\nCounts counterparties."
        )
        assert out == {
            "sql": "SELECT COUNT(*) FROM public.counterparties",
            "explanation": "Counts counterparties.",
        }

    def test_plain_fence(self):
        from src.tools.generate_sql import _parse_model_output

        out = _parse_model_output("```\nSELECT 1\n```")
        assert out["sql"] == "SELECT 1"

    def test_no_fence_falls_back_to_whole_text(self):
        from src.tools.generate_sql import _parse_model_output

        out = _parse_model_output("  SELECT 1  ")
        assert out == {"sql": "SELECT 1", "explanation": ""}


class TestGenerateSQL:
    """Tests for the generate_sql tool (Bedrock calls mocked)."""

    def test_returns_generated_sql(self):
        mod = importlib.import_module("src.tools.generate_sql")

        with patch.object(mod, "_get_settings", return_value=_settings()), \
             patch.object(mod, "_invoke_model") as mock_model:
            mock_model.return_value = {
                "sql": "SELECT COUNT(*) AS counterparty_count FROM public.counterparties",
                "explanation": "Counts rows.",
            }
            result = mod.generate_sql(
                question="How many counterparties do we have?",
                schema_context="Table: public.counterparties (counterparty_id, legal_name)",
            )

        assert result["status"] == "generated"
        assert "public.counterparties" in result["sql"]
        assert result["schema_passages"] == 0
        prompt = mock_model.call_args.args[0]
        assert "How many counterparties do we have?" in prompt
        assert "rds-postgresql" in prompt
        assert "Table: public.counterparties" in prompt

    def test_merges_knowledge_base_context(self):
        mod = importlib.import_module("src.tools.generate_sql")

        with patch.object(mod, "_get_settings", return_value=_settings("KB123")), \
             patch.object(mod, "_retrieve_schema_context", return_value="KB: trades.mark_to_market") as kb, \
             patch.object(mod, "_invoke_model", return_value={"sql": "SELECT 1", "explanation": ""}) as mock_model:
            result = mod.generate_sql(question="net MTM by desk", schema_context="agent hint")

        kb.assert_called_once()
        prompt = mock_model.call_args.args[0]
        assert "agent hint" in prompt and "KB: trades.mark_to_market" in prompt
        assert result["schema_passages"] == 1

    def test_model_error_returns_error_status(self):
        mod = importlib.import_module("src.tools.generate_sql")

        with patch.object(mod, "_get_settings", return_value=_settings()), \
             patch.object(mod, "_invoke_model", side_effect=RuntimeError("throttled")):
            result = mod.generate_sql(question="anything", schema_context="")

        assert result == {"status": "error", "error_message": "throttled"}


class TestCorrectSQL:
    """Tests for the SQL error classification / correction tool."""

    @pytest.mark.parametrize(
        ("message", "expected"),
        [
            ('syntax error at or near "FORM"', "syntax"),
            ('relation "public.trade" does not exist', "schema"),
            ("Unknown column 'expsure_date' in 'field list'", "schema"),
            ('invalid input syntax for type date: "yesterday"', "filter"),
            ("canceling statement due to statement timeout", "timeout"),
            ("permission denied for table trades", "permission"),
            ("something unexpected happened", "unknown"),
        ],
    )
    def test_classifies_errors(self, message, expected):
        from src.tools.correct_sql import _classify_error

        assert _classify_error(message) == expected

    def test_returns_retry_with_hint(self):
        mod = importlib.import_module("src.tools.correct_sql")

        with patch.object(mod, "_get_settings", return_value=_settings(max_retries=3)):
            result = mod.correct_sql(
                error_message='relation "public.trade" does not exist',
                failed_sql="SELECT trade_id FROM public.trade",
                attempt=1,
            )

        assert result["status"] == "retry"
        assert result["error_type"] == "schema"
        assert result["correction_hint"]
        assert result["failed_sql"] == "SELECT trade_id FROM public.trade"
        assert result["max_retries"] == 3

    def test_stops_after_max_retries(self):
        mod = importlib.import_module("src.tools.correct_sql")

        with patch.object(mod, "_get_settings", return_value=_settings(max_retries=3)):
            last_allowed = mod.correct_sql(error_message="syntax error", failed_sql="BAD", attempt=3)
            exceeded = mod.correct_sql(error_message="syntax error", failed_sql="BAD", attempt=4)

        assert last_allowed["status"] == "retry"
        assert exceeded["status"] == "max_retries"
        assert exceeded["attempts_made"] == 4
