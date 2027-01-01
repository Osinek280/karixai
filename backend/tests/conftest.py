import os
import uuid

import psycopg
import pytest

os.environ.setdefault("PGHOST", "localhost")
os.environ.setdefault("PGUSER", "karix")
os.environ.setdefault("PGPASSWORD", "karix-test")
ADMIN = os.environ.get("PGDATABASE", "karix")


@pytest.fixture(scope="session", autouse=True)
def database():
    """A separate database, so the tests never touch collected data."""
    name = f"test_{uuid.uuid4().hex[:12]}"
    with psycopg.connect(f"dbname={ADMIN}", autocommit=True) as admin:
        admin.execute(f"CREATE DATABASE {name}")
    os.environ["PGDATABASE"] = name
    from karix import db

    db.migrate()
    yield
    db.close_pool()
    with psycopg.connect(f"dbname={ADMIN}", autocommit=True) as admin:
        admin.execute(f"DROP DATABASE {name} WITH (FORCE)")


@pytest.fixture(autouse=True)
def clean(database):
    from karix import db

    with db.transaction() as conn:
        tables = conn.execute(
            "SELECT tablename FROM pg_tables WHERE schemaname = 'public' AND tablename <> 'migrations'"
        ).fetchall()
        conn.execute(
            "TRUNCATE " + ", ".join(t["tablename"] for t in tables) + " RESTART IDENTITY CASCADE"
        )


@pytest.fixture
def conn():
    """Reads and writes outside of the tested code, each saved at once."""
    with psycopg.connect(autocommit=True, row_factory=psycopg.rows.dict_row) as connection:
        yield connection


@pytest.fixture
def api():
    from fastapi.testclient import TestClient

    from karix.api import app

    return TestClient(app)
