"""SQL execution tool — runs a query against the configured database engine
and returns the result set.

Uses the connector factory from ``src.connectors.base`` so the same tool
transparently supports Snowflake, Redshift, and RDS (PostgreSQL / MySQL).
"""

from __future__ import annotations

import json
from typing import Any

import structlog
from strands import tool

from src.config import Settings
from src.connectors.base import get_connector

logger = structlog.get_logger()


def _get_settings() -> Settings:
    return Settings()


def _serialize_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Make every value JSON-serializable (dates, Decimals, etc.)."""
    clean: list[dict[str, Any]] = []
    for row in rows:
        clean.append({k: _safe_value(v) for k, v in row.items()})
    return clean


def _safe_value(value: Any) -> Any:
    """Convert non-JSON-native types to strings."""
    if value is None:
        return None
    if isinstance(value, (str, int, float, bool)):
        return value
    # datetime, date, Decimal, bytes, etc.
    return str(value)


# ---------------------------------------------------------------------------
# Strands Tool
# ---------------------------------------------------------------------------


@tool
def execute_sql(sql: str) -> dict[str, Any]:
    """Execute a SQL query against the configured database and return results.

    Establishes a connection through the appropriate database connector
    (Snowflake, Redshift, or RDS), executes the provided SQL statement,
    and returns the result rows with column names.  The connector is
    always properly closed, even on error.

    Args:
        sql: The SQL query to execute.  Should be a read-only SELECT
             statement (DML/DDL will be rejected by the read-only role).

    Returns:
        On success:
            {
                "status": "success",
                "rows": [{"col1": val, …}, …],
                "columns": ["col1", "col2", …],
                "row_count": 42,
            }
        On error:
            {
                "status": "error",
                "error_message": "…",
                "sql": "<the failing SQL>",
            }
    """
    settings = _get_settings()
    logger.info("execute_sql_start", sql_preview=sql[:200])

    connector = None
    try:
        # Obtain the right connector for the engine
        connector = get_connector(settings.database_engine)
        credentials = settings.get_db_credentials()
        connector.connect(credentials)

        # Execute
        rows = connector.execute(sql)

        # Normalise to list[dict]
        if rows and isinstance(rows, list):
            if isinstance(rows[0], dict):
                result_rows = _serialize_rows(rows)
                columns = list(rows[0].keys())
            else:
                # Fallback for tuple-style drivers
                result_rows = [{"value": _safe_value(r)} for r in rows]
                columns = ["value"]
        else:
            result_rows = []
            columns = []

        logger.info("execute_sql_success", row_count=len(result_rows))
        return {
            "status": "success",
            "rows": result_rows,
            "columns": columns,
            "row_count": len(result_rows),
        }

    except Exception as exc:
        logger.error("execute_sql_error", error=str(exc), sql_preview=sql[:200])
        return {
            "status": "error",
            "error_message": str(exc),
            "sql": sql,
        }

    finally:
        if connector is not None:
            try:
                connector.close()
            except Exception as close_exc:
                logger.warning("connector_close_error", error=str(close_exc))
