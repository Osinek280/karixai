"""Connections to PostgreSQL and the migrations.

Connection details come from the standard PG* environment variables.
"""

from contextlib import contextmanager
from pathlib import Path

import psycopg
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

MIGRATIONS = Path(__file__).parent / "migrations"
# Keys of the advisory locks, any numbers unique within the database.
MIGRATION_LOCK, WORKER_LOCK, OUTREACH_LOCK = 710_001, 710_002, 710_003

_pool: ConnectionPool | None = None


def pool():
    global _pool
    if _pool is None:
        _pool = ConnectionPool(
            "",
            min_size=1,
            max_size=12,
            open=True,
            # A restart of the database must not break the next request.
            check=ConnectionPool.check_connection,
            kwargs={"row_factory": dict_row},
        )
    return _pool


def close_pool():
    global _pool
    if _pool is not None:
        _pool.close()
        _pool = None


@contextmanager
def transaction():
    """A connection whose work is saved as a whole, or not at all."""
    with pool().connection() as conn:
        yield conn


def migrate():
    """Apply the migrations that this database does not have yet, each exactly once."""
    with psycopg.connect("", autocommit=True) as conn:
        conn.execute("SELECT pg_advisory_lock(%s)", (MIGRATION_LOCK,))
        conn.execute(
            """CREATE TABLE IF NOT EXISTS migrations(
                name text PRIMARY KEY, applied timestamptz NOT NULL DEFAULT now())"""
        )
        done = {name for (name,) in conn.execute("SELECT name FROM migrations")}
        for path in sorted(MIGRATIONS.glob("*.sql")):
            if path.name in done:
                continue
            with conn.transaction():
                conn.execute(path.read_text(encoding="utf-8"))
                conn.execute("INSERT INTO migrations(name) VALUES (%s)", (path.name,))
