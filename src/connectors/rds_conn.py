"""Amazon RDS connectors (PostgreSQL and MySQL)."""

from __future__ import annotations

from typing import Any

import structlog

from src.connectors.base import BaseConnector

logger = structlog.get_logger()


class RDSPostgreSQLConnector(BaseConnector):
    """RDS PostgreSQL connector using psycopg2."""

    def __init__(self):
        self._conn = None

    def connect(self, credentials: dict) -> None:
        """Connect to RDS PostgreSQL."""
        import psycopg2
        import psycopg2.extras

        self._conn = psycopg2.connect(
            host=credentials["host"],
            port=int(credentials.get("port", 5432)),
            dbname=credentials["database"],
            user=credentials["user"],
            password=credentials.get("password", credentials.get("db_access_key", "")),
            options=f"-c search_path={credentials.get('schema', 'public')}",
        )
        self._conn.set_session(readonly=True)
        logger.info("rds_postgresql_connected", database=credentials["database"])

    def execute(self, sql: str, params: dict | None = None) -> list[dict[str, Any]]:
        """Execute SQL and return results."""
        import psycopg2.extras

        cursor = self._conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
        try:
            cursor.execute(sql, params)
            results = [dict(row) for row in cursor.fetchall()]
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


class RDSMySQLConnector(BaseConnector):
    """RDS MySQL connector using pymysql."""

    def __init__(self):
        self._conn = None

    def connect(self, credentials: dict) -> None:
        """Connect to RDS MySQL."""
        import pymysql

        self._conn = pymysql.connect(
            host=credentials["host"],
            port=int(credentials.get("port", 3306)),
            database=credentials["database"],
            user=credentials["user"],
            password=credentials.get("password", credentials.get("db_access_key", "")),
            cursorclass=pymysql.cursors.DictCursor,
        )
        logger.info("rds_mysql_connected", database=credentials["database"])

    def execute(self, sql: str, params: dict | None = None) -> list[dict[str, Any]]:
        """Execute SQL and return results."""
        cursor = self._conn.cursor()
        try:
            cursor.execute(sql, params)
            results = cursor.fetchall()
            logger.info("query_executed", rows=len(results))
            return list(results)
        finally:
            cursor.close()

    def get_table_names(self) -> list[str]:
        """List tables in the current schema."""
        results = self.execute("SHOW TABLES")
        # SHOW TABLES returns single-column results with dynamic key
        return [list(row.values())[0] for row in results]

    def close(self) -> None:
        """Close connection."""
        if self._conn:
            self._conn.close()
            self._conn = None
