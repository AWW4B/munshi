"""Database access (product plan M1.1): one interface, two engines.

  MUNSHI_DB_ENGINE=oracle                Oracle Autonomous Database over a wallet (production). Two separate databases:
                                         target="core" (accounts, licences, devices, audit) and target="logs" (AI usage,
                                         observability, query_log). See oracle.py for the settings each one reads.
  MUNSHI_DATABASE_URL=postgresql://...   PostgreSQL (staging). The file path passed by the caller is ignored.
  otherwise                              SQLite file at the given path (development, tests, the single-process pilot)
  MUNSHI_DATABASE_SCHEMA                 optional PostgreSQL schema to use (the test-suite gives each test its own)

The application writes one SQL dialect; see translate.py for the rules.
"""

from __future__ import annotations

import os
import sqlite3

try:                                    # psycopg is only needed where PostgreSQL is used
    import psycopg
except ImportError:  # pragma: no cover - depends on the deployment image
    psycopg = None

# Catch these instead of sqlite3.* so code behaves the same on both engines.
DatabaseError = (sqlite3.DatabaseError,) + ((psycopg.DatabaseError,) if psycopg else ())
IntegrityError = (sqlite3.IntegrityError,) + ((psycopg.IntegrityError,) if psycopg else ())


def database_url(path: str = "", env=None) -> str:
    env = os.environ if env is None else env
    url = env.get("MUNSHI_DATABASE_URL", "").strip()
    if url:
        return url
    return str(path) if str(path).startswith(("postgresql://", "postgres://")) else ""


def oracle_configured(env=None) -> bool:
    env = os.environ if env is None else env
    return (env.get("MUNSHI_DB_ENGINE", "").strip().lower() == "oracle")


def open_database(path: str, env=None, engine: str | None = None, target: str = "core"):
    """engine="sqlite" forces a local SQLite file whatever the environment says: scratch databases (the evaluation harness) must never
    be created inside the production database. target picks which Oracle database to open and is ignored by the other engines."""
    env = os.environ if env is None else env
    if engine != "sqlite" and oracle_configured(env):
        from .oracle import OracleDatabase

        return OracleDatabase(target, env)
    url = "" if engine == "sqlite" else database_url(path, env)
    if not url:
        from .sqlite import SqliteDatabase

        return SqliteDatabase(str(path))
    if psycopg is None:  # pragma: no cover
        raise RuntimeError("A PostgreSQL URL is configured but the psycopg package is not installed.")
    from .postgres import PostgresDatabase

    schema = env.get("MUNSHI_DATABASE_SCHEMA", "").strip() or None
    prefix = env.get("MUNSHI_DATABASE_SCHEMA_PREFIX", "").strip()
    if prefix:      # test isolation: one schema per database *path*, like one SQLite file per path (reopening a path reopens its data)
        import hashlib

        schema = f"{prefix}_{hashlib.sha1(str(path).encode()).hexdigest()[:10]}"
    return PostgresDatabase(url, schema=schema)


def open_logs_database(env=None):
    """The second Oracle database, for AI usage and observability. None when no separate logs database is configured,
    in which case those rows stay in the main database exactly as they do in development."""
    env = os.environ if env is None else env
    if not oracle_configured(env):
        return None
    from .oracle import OracleDatabase

    return OracleDatabase("logs", env)
