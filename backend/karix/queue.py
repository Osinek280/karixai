"""A durable queue in PostgreSQL.

Handlers register with @task. Tasks of one lane run one after another, lanes run
side by side, so a long search never delays the mail.

A task interrupted by a restart is started again, therefore every handler must be
safe to repeat. A handler gets the payload and opens its own transactions.
"""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from psycopg.types.json import Jsonb

from karix.db import transaction

log = logging.getLogger(__name__)

# The threads of a lane. Evaluations are independent, everything else has an order.
THREADS = {"ai": 4}
LANES = ("search", "mail", "ai", "misc")
ATTEMPTS = 6


@dataclass(frozen=True)
class Kind:
    handler: Callable
    lane: str


KINDS: dict[str, Kind] = {}


class Later(Exception):
    """Raised by a handler that has to wait. It is not a failure."""

    def __init__(self, run_at: datetime, reason: str = ""):
        super().__init__(reason)
        self.run_at = run_at


def task(kind: str, lane: str = "misc"):
    assert lane in LANES

    def register(handler):
        KINDS[kind] = Kind(handler, lane)
        return handler

    return register


def enqueue(conn, kind, payload=None, *, key=None, run_at=None, priority=0):
    """Add a task, or move an already waiting one with the same key forward."""
    conn.execute(
        """INSERT INTO tasks(kind, lane, payload, key, run_at, priority)
        VALUES (%s, %s, %s, %s, coalesce(%s, now()), %s)
        ON CONFLICT(key) WHERE state = 'queued' DO UPDATE SET
            payload = excluded.payload,
            run_at = least(tasks.run_at, excluded.run_at),
            priority = greatest(tasks.priority, excluded.priority)""",
        (kind, KINDS[kind].lane, Jsonb(payload or {}), key, run_at, priority),
    )


def recover():
    """Return tasks interrupted by a restart to the queue.

    Call it only while no other worker can be running.
    """
    with transaction() as conn:
        for row in conn.execute("SELECT * FROM tasks WHERE state = 'running' FOR UPDATE"):
            _requeue(conn, row, datetime.now(UTC), "Przerwane ponownym uruchomieniem")


def _readable(text: str) -> str:
    """The database refuses a NUL and broken characters, which damaged mail can contain."""
    return text.encode("utf-8", "replace").decode().replace("\x00", "")[:1000]


def _requeue(conn, row, run_at, error):
    waiting = (
        row["key"]
        and conn.execute(
            "SELECT 1 FROM tasks WHERE key = %s AND state = 'queued'", (row["key"],)
        ).fetchone()
    )
    if waiting:  # The same work is already waiting.
        conn.execute(
            "UPDATE tasks SET state = 'done', finished = now(), error = %s WHERE id = %s",
            (error, row["id"]),
        )
    else:
        conn.execute(
            "UPDATE tasks SET state = 'queued', run_at = %s, error = %s WHERE id = %s",
            (run_at, error, row["id"]),
        )


def run_next(lane: str) -> bool:
    """Run one due task of the lane. Returns whether there was any."""
    with transaction() as conn:
        row = conn.execute(
            """UPDATE tasks SET state = 'running', attempts = attempts + 1
            WHERE id = (SELECT id FROM tasks
                WHERE state = 'queued' AND lane = %s AND run_at <= now()
                ORDER BY priority DESC, run_at, id LIMIT 1 FOR UPDATE SKIP LOCKED)
            RETURNING *""",
            (lane,),
        ).fetchone()
    if not row:
        return False
    try:
        kind = KINDS.get(row["kind"])
        if kind is None:
            raise LookupError(f"Nieznane zadanie {row['kind']}")
        kind.handler(**row["payload"])
    except Later as wait:
        with transaction() as conn:
            conn.execute("UPDATE tasks SET attempts = 0 WHERE id = %s", (row["id"],))
            _requeue(conn, row, wait.run_at, _readable(str(wait)) or None)
    except Exception as exc:
        log.exception("Task %s (%s) failed", row["id"], row["kind"])
        error = _readable(f"{type(exc).__name__}: {exc}")
        with transaction() as conn:
            if row["attempts"] < ATTEMPTS:
                pause = timedelta(seconds=15 * 4 ** (row["attempts"] - 1))
                _requeue(conn, row, datetime.now(UTC) + pause, error)
            else:
                conn.execute(
                    "UPDATE tasks SET state = 'failed', finished = now(), error = %s WHERE id = %s",
                    (error, row["id"]),
                )
    else:
        with transaction() as conn:
            conn.execute(
                "UPDATE tasks SET state = 'done', finished = now(), error = NULL WHERE id = %s",
                (row["id"],),
            )
    return True


def run_all(limit=10_000):
    """Run everything that is due. Used by the tests."""
    for _ in range(limit):
        if not any([run_next(lane) for lane in LANES]):
            return
    raise RuntimeError("Zadania nie mają końca")


@task("queue.clean")
def clean():
    with transaction() as conn:
        conn.execute(
            """DELETE FROM tasks WHERE (state = 'done' AND finished < now() - interval '3 days')
            OR (state = 'failed' AND finished < now() - interval '60 days')"""
        )
