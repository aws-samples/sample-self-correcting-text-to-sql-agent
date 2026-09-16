"""Amazon Redshift database connector."""

from __future__ import annotations

from typing import Any

import redshift_connector
import structlog

from src.connectors.base import BaseConnector

logger = structlog.get_logger()


class RedshiftConnector(BaseConnector):
    """Redshift connector using redshift_connector."""

    def __init__(self):
        self._conn = None

    def connect(self, credentials: dict) -> None:
        """Connect to Redshift."""
        self._conn = redshift_connector.connect(
            host=credentials["host"],
            port=int(credentials.get("port", 5439)),
            database=credentials["database"],
            user=credentials["user"],
            password=credentials.get("password", credentials.get("db_access_key", "")),
        )
        # Set search path to the configured schema (validated to prevent SQL injection)
        schema = credentials.get("schema", "public")
        if not re.match(r"^[a-zA-Z_][a-zA-Z0-9_]*$", schema):
            raise ValueError(f"Invalid schema name: {schema}")
        with self._conn.cursor() as cur:
            cur.execute(f"SET search_path TO {schema}")
        logger.info("redshift_connected", database=credentials["database"], schema=schema)

    def execute(self, sql: str, params: dict | None = None) -> list[dict[str, Any]]:
        """Execute SQL and return results as list of dicts."""
        cursor = self._conn.cursor()
        try:
            cursor.execute(sql, params)
            columns = [desc[0] for desc in cursor.description]
            results = [dict(zip(columns, row)) for row in cursor.fetchall()]
            logger.info("query_executed", rows=len(results))
            return results
        finally:
            cursor.close()

    def get_table_names(self) -> list[str]:
        """List tables in the current schema."""
        results = self.execute(
            "SELECT tablename FROM pg_tables WHERE schemaname = current_schema()"
        )
        return [row["tablename"] for row in results]

    def close(self) -> None:
        """Close connection."""
        if self._conn:
            self._conn.close()
            self._conn = None
