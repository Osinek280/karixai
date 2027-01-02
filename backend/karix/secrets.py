"""Passwords and keys, encrypted with a key that is kept outside of the database."""

import os
import tempfile
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

from karix.db import transaction


def _fernet():
    path = Path(os.environ.get("SECRET_KEY_FILE", "/secrets/key"))
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        # Written aside first: another service may start at the same moment and
        # must see either no key or the whole one. Linking never replaces a key.
        handle, name = tempfile.mkstemp(dir=path.parent, prefix=f"{path.name}.")
        draft = Path(name)
        with os.fdopen(handle, "wb") as file:
            file.write(Fernet.generate_key())
        try:
            os.link(draft, path)
        except FileExistsError:
            pass
        finally:
            draft.unlink()
    return Fernet(path.read_bytes().strip())


def save(conn, name, value, hint="", problem=None):
    conn.execute(
        """INSERT INTO secrets(name, value, hint, problem) VALUES (%s, %s, %s, %s)
        ON CONFLICT(name) DO UPDATE SET value = excluded.value, hint = excluded.hint,
            problem = excluded.problem, checked = now()""",
        (name, _fernet().encrypt(value.encode()), hint, problem),
    )


def read(conn, name) -> str | None:
    """The value, or None when there is none or its encryption key was lost."""
    row = conn.execute("SELECT value FROM secrets WHERE name = %s", (name,)).fetchone()
    if not row:
        return None
    try:
        return _fernet().decrypt(row["value"]).decode()
    except InvalidToken:
        return None


def note_problem(name, problem: str | None):
    with transaction() as conn:
        conn.execute(
            "UPDATE secrets SET problem = %s, checked = now() WHERE name = %s", (problem, name)
        )


def clear_problem(name):
    with transaction() as conn:
        conn.execute(
            "UPDATE secrets SET problem = NULL WHERE name = %s AND problem IS NOT NULL", (name,)
        )
