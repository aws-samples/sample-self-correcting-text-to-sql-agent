"""Unit tests for SQL generation tool."""

import json
from unittest.mock import MagicMock, patch

import pytest


class TestGenerateSQL:
    """Tests for the generate_sql tool."""

    def test_simple_select_generated(self):
        """Test that a simple NL question produces a valid SELECT."""
        # Arrange
        question = "How many counterparties do we have?"
        metadata_context = "Table: public.counterparties with columns counterparty_id, legal_name, credit_rating"

        # Act - mock the Bedrock call
        with patch("src.tools.generate_sql._invoke_model") as mock_model:
            mock_model.return_value = "SELECT COUNT(*) AS counterparty_count FROM public.counterparties;"
            from src.tools.generate_sql import generate_sql

            result = generate_sql(question=question, context=metadata_context)

        # Assert
        assert "SELECT" in result.upper()
        assert "public.counterparties" in result

    def test_rejects_write_operations(self):
        """Test that DDL/DML statements are rejected."""
        dangerous_queries = [
            "DROP TABLE public.counterparty_exposure;",
            "DELETE FROM public.counterparty_exposure WHERE 1=1;",
            "INSERT INTO public.counterparty_exposure VALUES (...);",
            "UPDATE public.counterparty_exposure SET risk_rating = 'D';",
        ]
        for sql in dangerous_queries:
            with patch("src.tools.generate_sql._invoke_model") as mock_model:
                mock_model.return_value = sql
                from src.tools.generate_sql import generate_sql

                with pytest.raises(ValueError, match="read-only"):
                    generate_sql(question="delete everything", context="")

    def test_adds_limit_when_missing(self):
        """Test that a LIMIT clause is added if not present."""
        with patch("src.tools.generate_sql._invoke_model") as mock_model:
            mock_model.return_value = "SELECT * FROM public.counterparty_exposure"
            from src.tools.generate_sql import generate_sql

            result = generate_sql(question="show all exposures", context="")

        assert "LIMIT" in result.upper()


class TestCorrectSQL:
    """Tests for the SQL error correction tool."""

    def test_fixes_invalid_column(self):
        """Test correction when column doesn't exist."""
        original_sql = "SELECT expsure_date FROM public.counterparty_exposure"
        error_msg = 'column "expsure_date" does not exist'
        metadata = "Columns: exposure_id, exposure_date, risk_rating, notional_amount"

        with patch("src.tools.correct_sql._invoke_model") as mock_model:
            mock_model.return_value = "SELECT exposure_date FROM public.counterparty_exposure"
            from src.tools.correct_sql import correct_sql

            result = correct_sql(
                original_sql=original_sql,
                error_message=error_msg,
                context=metadata,
            )

        assert "exposure_date" in result
        assert "expsure_date" not in result

    def test_respects_max_retries(self):
        """Test that correction loop stops after max retries."""
        from src.tools.correct_sql import correct_sql_with_retry

        mock_execute = MagicMock(side_effect=Exception("syntax error"))

        with pytest.raises(Exception):
            correct_sql_with_retry(
                sql="BAD SQL",
                execute_fn=mock_execute,
                max_retries=3,
                context="",
            )

        assert mock_execute.call_count == 3
