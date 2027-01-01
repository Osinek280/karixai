import os
import tempfile
import uuid

import psycopg
import pytest
from fakes import FakeHTTP, MailServer, ai_answer

os.environ.setdefault("PGHOST", "localhost")
os.environ.setdefault("PGUSER", "karix")
os.environ.setdefault("PGPASSWORD", "karix-test")
os.environ["SECRET_KEY_FILE"] = tempfile.mkdtemp() + "/key"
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
        conn.execute("INSERT INTO settings DEFAULT VALUES")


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


@pytest.fixture
def openai(monkeypatch):
    from karix import ai

    fake = FakeHTTP()
    fake.answer = lambda path, data, headers: (200, ai_answer("OK"))
    monkeypatch.setattr(ai, "URL", fake.url)
    yield fake
    fake.close()


@pytest.fixture
def youtube(monkeypatch):
    from karix.platforms import youtube

    fake = FakeHTTP()
    fake.answer = lambda path, data, headers: (200, {"items": []})
    monkeypatch.setattr(youtube, "URL", fake.url)
    yield fake
    fake.close()


@pytest.fixture(scope="session")
def mailserver():
    server = MailServer()
    os.environ["MAIL_CA_FILE"] = server.ca
    yield server
    del os.environ["MAIL_CA_FILE"]
    server.close()
