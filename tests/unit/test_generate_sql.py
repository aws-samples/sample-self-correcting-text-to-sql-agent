"""Unit tests for SQL generation tool."""

import json
from unittest.mock import MagicMock, patch

import pytest


class TestGenerateSQL:
    """Tests for the generate_sql tool."""

    def test_simple_select_generated(self):
        """Test that a simple NL question produces a valid SELECT."""
        # Arrange
        question = "How many orders do we have?"
        metadata_context = "Table: public.orders with columns order_id, status, total_amount"

        # Act - mock the Bedrock call
        with patch("src.tools.generate_sql._invoke_model") as mock_model:
            mock_model.return_value = "SELECT COUNT(*) AS order_count FROM public.orders;"
            from src.tools.generate_sql import generate_sql

            result = generate_sql(question=question, context=metadata_context)

        # Assert
        assert "SELECT" in result.upper()
        assert "public.orders" in result

    def test_rejects_write_operations(self):
        """Test that DDL/DML statements are rejected."""
        dangerous_queries = [
            "DROP TABLE public.orders;",
            "DELETE FROM public.orders WHERE 1=1;",
            "INSERT INTO public.orders VALUES (...);",
            "UPDATE public.orders SET status = 'cancelled';",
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
            mock_model.return_value = "SELECT * FROM public.orders"
            from src.tools.generate_sql import generate_sql

            result = generate_sql(question="show all orders", context="")

        assert "LIMIT" in result.upper()


class TestCorrectSQL:
    """Tests for the SQL error correction tool."""

    def test_fixes_invalid_column(self):
        """Test correction when column doesn't exist."""
        original_sql = "SELECT oder_date FROM public.orders"
        error_msg = 'column "oder_date" does not exist'
        metadata = "Columns: order_id, order_date, status, total_amount"

        with patch("src.tools.correct_sql._invoke_model") as mock_model:
            mock_model.return_value = "SELECT order_date FROM public.orders"
            from src.tools.correct_sql import correct_sql

            result = correct_sql(
                original_sql=original_sql,
                error_message=error_msg,
                context=metadata,
            )

        assert "order_date" in result
        assert "oder_date" not in result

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
