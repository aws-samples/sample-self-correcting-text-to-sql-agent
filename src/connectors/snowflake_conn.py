"""Snowflake database connector."""

from __future__ import annotations

from typing import Any

import snowflake.connector
import structlog

from src.connectors.base import BaseConnector

logger = structlog.get_logger()


class SnowflakeConnector(BaseConnector):
    """Snowflake connector using snowflake-connector-python."""

    def __init__(self):
        self._conn = None

    def connect(self, credentials: dict) -> None:
        """Connect to Snowflake."""
        self._conn = snowflake.connector.connect(
            account=credentials["host"],
            user=credentials["user"],
            password=credentials.get("password", credentials.get("db_access_key", "")),
            warehouse=credentials.get("snowflake_warehouse", "ANALYTICS_WH"),
            database=credentials["database"],
            schema=credentials["schema"],
            role=credentials.get("snowflake_role", "ANALYST_READONLY"),
        )
        logger.info("snowflake_connected", database=credentials["database"])

    def execute(self, sql: str, params: dict | None = None) -> list[dict[str, Any]]:
        """Execute SQL and return results."""
        cursor = self._conn.cursor(snowflake.connector.DictCursor)
        try:
            cursor.execute(sql, params)
            results = cursor.fetchall()
            logger.info("query_executed", rows=len(results))
            return results
        finally:
            cursor.close()

    def get_table_names(self) -> list[str]:
        """List tables in the current schema."""
        results = self.execute("SHOW TABLES")
        return [row["name"] for row in results]

    def close(self) -> None:
        """Close connection."""
        if self._conn:
            self._conn.close()
            self._conn = None
