"""Strands agent tools for the self-correcting Text-to-SQL pipeline.

Exports:
    cache_lookup   — Check semantic cache for a previous answer.
    cache_write    — Store a question→SQL→result triple in the cache.
    generate_sql   — Generate SQL from a natural-language question.
    execute_sql    — Execute SQL against the configured database.
    correct_sql    — Classify a SQL error and suggest corrections.
"""

from src.tools.cache_lookup import cache_lookup, cache_write
from src.tools.generate_sql import generate_sql
from src.tools.execute_sql import execute_sql
from src.tools.correct_sql import correct_sql

__all__ = [
    "cache_lookup",
    "cache_write",
    "generate_sql",
    "execute_sql",
    "correct_sql",
]
