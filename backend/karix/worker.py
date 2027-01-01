"""The process that does the background work. Exactly one may run at a time."""

import logging
import signal
import threading
import time

import psycopg

from karix import (  # noqa: F401 (their tasks)
    creators,
    drafts,
    evaluate,
    followups,
    notify,
    queue,
    replies,
    searches,
)
from karix.db import WORKER_LOCK, migrate, transaction
from karix.mail import inbox, send  # noqa: F401

log = logging.getLogger(__name__)
stop = threading.Event()

# Kind of a task and the number of seconds between its runs.
PERIODIC: dict[str, int] = {
    "queue.clean": 3600,
    "creators.refresh": 6 * 3600,
    "inbox.read": inbox.EVERY,
    "followups.scan": 300,
    "mail.send": 10,
    "outreach.sweep": 300,
}


def lane_loop(lane):
    while not stop.is_set():
        try:
            busy = queue.run_next(lane)
        except Exception:  # Nothing may end the thread, or its lane would silently stop.
            log.exception("Problem in lane %s", lane)
            stop.wait(5)
            continue
        if not busy:
            stop.wait(1)


def schedule(last: dict[str, float], now: float):
    """Add the periodic tasks that are due."""
    for kind, every in PERIODIC.items():
        if now - last.get(kind, -every) >= every:
            last[kind] = now
            with transaction() as conn:
                queue.enqueue(conn, kind, key=f"periodic:{kind}")


def beat():
    with transaction() as conn:
        conn.execute(
            """INSERT INTO worker(seen) VALUES (now())
            ON CONFLICT(id) DO UPDATE SET seen = excluded.seen"""
        )


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    for name in (signal.SIGTERM, signal.SIGINT):
        signal.signal(name, lambda *_: stop.set())
    migrate()
    with psycopg.connect("", autocommit=True) as guard:
        while not stop.is_set():
            if guard.execute("SELECT pg_try_advisory_lock(%s)", (WORKER_LOCK,)).fetchone()[0]:
                break
            log.warning("Another worker is running, waiting")
            stop.wait(3)
        else:
            return
        queue.recover()
        threads = [
            threading.Thread(target=lane_loop, args=(n,), daemon=True)
            for n in queue.LANES
            for _ in range(queue.THREADS.get(n, 1))
        ]
        for thread in threads:
            thread.start()
        last: dict[str, float] = {}
        while not stop.is_set():
            # Losing this connection means losing the lock, so the process must end.
            guard.execute("SELECT 1")
            beat()
            schedule(last, time.monotonic())
            stop.wait(5)
        for thread in threads:
            thread.join(timeout=25)


if __name__ == "__main__":
    main()
