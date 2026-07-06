"""Abstract base class for database connectors."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any


class BaseConnector(ABC):
    """Interface for database connections (read-only execution)."""

    @abstractmethod
    def connect(self, credentials: dict) -> None:
        """Establish connection to the database."""
        ...

    @abstractmethod
    def execute(self, sql: str, params: dict | None = None) -> list[dict[str, Any]]:
        """Execute a SQL query and return results as list of dicts."""
        ...

    @abstractmethod
    def get_table_names(self) -> list[str]:
        """List available tables in the configured schema."""
        ...

    @abstractmethod
    def close(self) -> None:
        """Close the database connection."""
        ...

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


def get_connector(engine: str) -> BaseConnector:
    """Factory: return the appropriate connector for the engine."""
    match engine:
        case "snowflake":
            from src.connectors.snowflake_conn import SnowflakeConnector
            return SnowflakeConnector()
        case "redshift":
            from src.connectors.redshift_conn import RedshiftConnector
            return RedshiftConnector()
        case "rds-postgresql":
            from src.connectors.rds_conn import RDSPostgreSQLConnector
            return RDSPostgreSQLConnector()
        case "rds-mysql":
            from src.connectors.rds_conn import RDSMySQLConnector
            return RDSMySQLConnector()
        case _:
            raise ValueError(f"Unsupported database engine: {engine}")
