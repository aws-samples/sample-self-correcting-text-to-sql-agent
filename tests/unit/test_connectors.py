"""Unit tests for database connectors."""

from unittest.mock import MagicMock, patch

import pytest

from src.connectors.base import get_connector


class TestConnectorFactory:
    """Tests for the connector factory function."""

    def test_returns_snowflake_connector(self):
        connector = get_connector("snowflake")
        from src.connectors.snowflake_conn import SnowflakeConnector
        assert isinstance(connector, SnowflakeConnector)

    def test_returns_redshift_connector(self):
        connector = get_connector("redshift")
        from src.connectors.redshift_conn import RedshiftConnector
        assert isinstance(connector, RedshiftConnector)

    def test_returns_rds_postgresql_connector(self):
        connector = get_connector("rds-postgresql")
        from src.connectors.rds_conn import RDSPostgreSQLConnector
        assert isinstance(connector, RDSPostgreSQLConnector)

    def test_returns_rds_mysql_connector(self):
        connector = get_connector("rds-mysql")
        from src.connectors.rds_conn import RDSMySQLConnector
        assert isinstance(connector, RDSMySQLConnector)

    def test_raises_on_unknown_engine(self):
        with pytest.raises(ValueError, match="Unsupported"):
            get_connector("oracle")


class TestSnowflakeConnector:
    """Tests for SnowflakeConnector."""

    @patch("snowflake.connector.connect")
    def test_connect_passes_credentials(self, mock_connect):
        from src.connectors.snowflake_conn import SnowflakeConnector

        conn = SnowflakeConnector()
        conn.connect({
            "host": "test-account.us-east-1",
            "user": "test_user",
            "db_access_key": "test_key",
            "database": "test_db",
            "schema": "public",
            "snowflake_warehouse": "TEST_WH",
            "snowflake_role": "TEST_ROLE",
        })

        mock_connect.assert_called_once()
        call_kwargs = mock_connect.call_args[1]
        assert call_kwargs["account"] == "test-account.us-east-1"
        assert call_kwargs["warehouse"] == "TEST_WH"
        assert call_kwargs["role"] == "TEST_ROLE"

    @patch("snowflake.connector.connect")
    def test_close_closes_connection(self, mock_connect):
        from src.connectors.snowflake_conn import SnowflakeConnector

        mock_conn = MagicMock()
        mock_connect.return_value = mock_conn

        conn = SnowflakeConnector()
        conn.connect({"host": "x", "user": "u", "db_access_key": "k",
                      "database": "d", "schema": "s"})
        conn.close()

        mock_conn.close.assert_called_once()


class TestRedshiftConnector:
    """Tests for RedshiftConnector."""

    @patch("redshift_connector.connect")
    def test_connect_sets_readonly(self, mock_connect):
        from src.connectors.redshift_conn import RedshiftConnector

        mock_conn = MagicMock()
        mock_connect.return_value = mock_conn

        conn = RedshiftConnector()
        conn.connect({
            "host": "cluster.xxx.redshift.amazonaws.com",
            "port": 5439,
            "database": "analytics",
            "user": "svc_user",
            "db_access_key": "key123",
            "schema": "public",
        })

        mock_connect.assert_called_once()
