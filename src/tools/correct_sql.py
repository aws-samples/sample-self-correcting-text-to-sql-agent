"""SQL correction tool — classifies execution errors and provides
structured correction hints so the agent can retry intelligently.

Error classification categories:
    syntax    — SQL grammar / parse errors
    schema    — unknown table or column references
    filter    — invalid values in WHERE / HAVING / JOIN predicates
    timeout   — query execution exceeded the allowed time
    permission — insufficient privileges for the operation
    unknown   — anything that doesn't match the above patterns
"""

from __future__ import annotations

import re
from typing import Any

import structlog
from strands import tool

from src.config import Settings

logger = structlog.get_logger()


def _get_settings() -> Settings:
    return Settings()


# ---------------------------------------------------------------------------
# Error classification
# ---------------------------------------------------------------------------

_ERROR_PATTERNS: list[tuple[str, list[str]]] = [
    (
        "syntax",
        [
            r"(?i)syntax error",
            r"(?i)unexpected token",
            r"(?i)parse error",
            r"(?i)mismatched input",
            r"(?i)invalid expression",
            r"(?i)expected .* but found",
        ],
    ),
    (
        "schema",
        [
            r"(?i)object .* does not exist",
            r"(?i)table .* not found",
            r"(?i)column .* not found",
            r"(?i)column .* does not exist",
            r"(?i)function .* does not exist",
            r"(?i)schema .* does not exist",
            r"(?i)unknown column",
            r"(?i)relation .* does not exist",
            r"(?i)invalid identifier",
            r"(?i)no such table",
            r"(?i)unknown table",
            r"(?i)ambiguous column",
        ],
    ),
    (
        "filter",
        [
            r"(?i)invalid value",
            r"(?i)cannot cast",
            r"(?i)type mismatch",
            r"(?i)data type .* cannot be",
            r"(?i)conversion failed",
            r"(?i)invalid input syntax for type",
            r"(?i)incompatible types",
        ],
    ),
    (
        "timeout",
        [
            r"(?i)timeout",
            r"(?i)timed out",
            r"(?i)exceeded .* time",
            r"(?i)statement cancelled",
            r"(?i)query cancelled",
        ],
    ),
    (
        "permission",
        [
            r"(?i)permission denied",
            r"(?i)access denied",
            r"(?i)insufficient privilege",
            r"(?i)not authorized",
        ],
    ),
]


def _classify_error(error_message: str) -> str:
    """Classify a SQL error message into a known category."""
    for category, patterns in _ERROR_PATTERNS:
        for pattern in patterns:
            if re.search(pattern, error_message):
                return category
    return "unknown"


_CORRECTION_HINTS: dict[str, str] = {
    "syntax": (
        "The SQL has a syntax error.  Double-check keyword spelling, "
        "parentheses balance, comma placement, and quoting of identifiers.  "
        "Re-examine the original question and regenerate the query."
    ),
    "schema": (
        "The query references a table or column that does not exist.  "
        "Review the schema context carefully — verify table and column "
        "names including case sensitivity and schema/database prefixes.  "
        "Regenerate the SQL using only confirmed schema objects."
    ),
    "filter": (
        "A value or type used in a filter/predicate is invalid.  Check "
        "data types in WHERE, HAVING, and JOIN clauses — ensure dates are "
        "properly formatted, strings are quoted, and numeric comparisons "
        "use the correct types.  Regenerate the SQL with corrected casts."
    ),
    "timeout": (
        "The query timed out.  Simplify the SQL — add stricter filters, "
        "reduce joins, remove unnecessary subqueries, or add a LIMIT.  "
        "Consider whether the question can be answered with a smaller "
        "intermediate result set."
    ),
    "permission": (
        "The query failed due to insufficient permissions.  Avoid DDL/DML "
        "statements and ensure the query targets only tables the read-only "
        "role can access.  Regenerate as a pure SELECT statement."
    ),
    "unknown": (
        "The query failed with an unrecognised error.  Inspect the error "
        "message for clues, simplify the SQL, and try again.  If the "
        "error persists, inform the user."
    ),
}


# ---------------------------------------------------------------------------
# Strands Tool
# ---------------------------------------------------------------------------


@tool
def correct_sql(
    error_message: str,
    failed_sql: str,
    attempt: int,
) -> dict[str, Any]:
    """Analyse a SQL execution error and return a correction strategy.

    Classifies the error into a known category (syntax, schema, filter,
    timeout, permission, or unknown) and provides a targeted correction
    hint that the agent can use when regenerating the SQL.

    If the current attempt exceeds the configured maximum retries, the
    tool returns a ``max_retries`` status so the agent can stop the
    correction loop and report the failure to the user.

    Args:
        error_message: The error string returned by the database.
        failed_sql:    The SQL query that caused the error.
        attempt:       The current retry attempt number (1-based).

    Returns:
        If retries remain:
            {
                "status": "retry",
                "error_type": "schema",
                "correction_hint": "…",
                "failed_sql": "…",
                "attempt": 2,
                "max_retries": 3,
            }
        If max retries exceeded:
            {
                "status": "max_retries",
                "error_type": "…",
                "error_message": "…",
                "attempts_made": 4,
                "max_retries": 3,
            }
    """
    settings = _get_settings()
    max_retries = settings.max_correction_retries

    error_type = _classify_error(error_message)

    logger.info(
        "correct_sql_called",
        error_type=error_type,
        attempt=attempt,
        max_retries=max_retries,
        error_preview=error_message[:200],
    )

    # Check whether we've exhausted retries
    if attempt > max_retries:
        logger.warning(
            "correct_sql_max_retries",
            attempts_made=attempt,
            max_retries=max_retries,
        )
        return {
            "status": "max_retries",
            "error_type": error_type,
            "error_message": error_message,
            "attempts_made": attempt,
            "max_retries": max_retries,
        }

    correction_hint = _CORRECTION_HINTS.get(error_type, _CORRECTION_HINTS["unknown"])

    logger.info(
        "correct_sql_retry",
        error_type=error_type,
        attempt=attempt,
    )
    return {
        "status": "retry",
        "error_type": error_type,
        "correction_hint": correction_hint,
        "failed_sql": failed_sql,
        "error_message": error_message,
        "attempt": attempt,
        "max_retries": max_retries,
    }
