"""Runtime configuration loaded from environment / Secrets Manager."""

from __future__ import annotations

import json
from functools import lru_cache

import boto3
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """Application settings from environment variables."""

    # AWS
    aws_region: str = "us-east-1"

    # Database
    database_engine: str = "snowflake"  # snowflake | redshift | rds-postgresql | rds-mysql
    db_secret_arn: str = ""

    # Direct connection (fallback if no secret ARN)
    db_host: str = ""
    db_port: int = 443
    db_name: str = "analytics_db"
    db_schema: str = "public"
    db_user: str = ""
    db_password: str = ""

    # Snowflake-specific
    snowflake_warehouse: str = "ANALYTICS_WH"
    snowflake_role: str = "ANALYST_READONLY"

    # Bedrock
    bedrock_model_id: str = "anthropic.claude-sonnet-4-20250514-v1:0"
    embedding_model_id: str = "amazon.titan-embed-text-v2:0"
    knowledge_base_id: str = ""

    # Cache
    cache_endpoint: str = ""
    cache_port: int = 6379
    cache_ttl_hours: int = 24

    # --- Two-stage semantic cache -------------------------------------------
    # Stage 1 (recall): embed the question (with light normalization) and
    # retrieve the nearest cached question by cosine similarity. This threshold
    # is deliberately LOOSE so genuine paraphrases are not filtered out before
    # verification. Measured on a labeled paraphrase/distractor eval set, 0.70
    # lets ~77% of real paraphrases reach the verifier.
    cache_retrieve_threshold: float = 0.70
    # Stage 2 (precision): a cheap LLM confirms the retrieved candidate truly
    # asks for the same thing before the cached answer is served. This is the
    # guard raw embedding similarity cannot provide (it cannot separate
    # "active" from "inactive", "top" from "bottom", "next" from "last").
    cache_verification_enabled: bool = True
    cache_verify_model_id: str = "us.anthropic.claude-haiku-4-5-20251001-v1:0"
    # A candidate at or above this similarity is treated as a near-exact repeat
    # and served WITHOUT an LLM verification call (the fast path). Verbatim and
    # near-verbatim repeats are the cache's cheapest, highest-confidence win.
    cache_exact_match_threshold: float = 0.97

    # Backward-compatible alias. Older config/env referred to a single
    # "similarity threshold"; it now maps to the stage-1 retrieve threshold.
    @property
    def cache_similarity_threshold(self) -> float:
        return self.cache_retrieve_threshold

    # Agent behavior
    max_correction_retries: int = 3
    log_level: str = "INFO"
    enable_tracing: bool = True

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"

    @property
    def database_name(self) -> str:
        return self.db_name

    @property
    def database_schema(self) -> str:
        return self.db_schema

    def get_db_credentials(self) -> dict:
        """Load database credentials from Secrets Manager or env vars."""
        if self.db_secret_arn:
            return _get_secret(self.db_secret_arn, self.aws_region)
        return {
            "engine": self.database_engine,
            "host": self.db_host,
            "port": self.db_port,
            "database": self.db_name,
            "schema": self.db_schema,
            "user": self.db_user,
            "password": self.db_password,
            "snowflake_warehouse": self.snowflake_warehouse,
            "snowflake_role": self.snowflake_role,
        }


@lru_cache(maxsize=1)
def _get_secret(secret_arn: str, region: str) -> dict:
    """Retrieve and cache database credentials from Secrets Manager."""
    client = boto3.client("secretsmanager", region_name=region)
    response = client.get_secret_value(SecretId=secret_arn)
    return json.loads(response["SecretString"])
