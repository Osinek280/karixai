import os
import signal
import subprocess
import sys
import time
from datetime import UTC, datetime, timedelta

import pytest

from karix import queue, worker
from karix.db import migrate, transaction

calls = []


@pytest.fixture(autouse=True)
def reset():
    calls.clear()


@queue.task("test.note")
def note(text="x"):
    calls.append(text)


@queue.task("test.fail")
def fail():
    calls.append("try")
    raise ValueError("zepsute")


@queue.task("test.wait")
def wait():
    calls.append("wait")
    raise queue.Later(datetime.now(UTC) + timedelta(hours=1), "limit")


def add(kind, payload=None, **options):
    with transaction() as conn:
        queue.enqueue(conn, kind, payload, **options)


def test_runs_once(conn):
    add("test.note", {"text": "a"})
    queue.run_all()
    queue.run_all()
    assert calls == ["a"]
    assert conn.execute("SELECT state FROM tasks").fetchone()["state"] == "done"


def test_same_key_waits_once_and_moves_forward(conn):
    later = datetime.now(UTC) + timedelta(days=1)
    add("test.note", key="k", run_at=later)
    add("test.note", key="k")
    queue.run_all()
    assert calls == ["x"]
    add("test.note", key="k")  # A finished task does not block a new one.
    queue.run_all()
    assert calls == ["x", "x"]


def test_failure_is_retried_then_reported(conn):
    add("test.fail")
    for _ in range(queue.ATTEMPTS + 2):
        queue.run_all()
        conn.execute("UPDATE tasks SET run_at = now() WHERE state = 'queued'")
    row = conn.execute("SELECT state, error FROM tasks").fetchone()
    assert len(calls) == queue.ATTEMPTS
    assert row == {"state": "failed", "error": "ValueError: zepsute"}


def test_waiting_is_not_a_failure(conn):
    add("test.wait")
    queue.run_all()
    row = conn.execute("SELECT state, attempts, run_at > now() AS later FROM tasks").fetchone()
    assert row == {"state": "queued", "attempts": 0, "later": True}


def test_rolled_back_work_leaves_no_task(conn):
    with pytest.raises(RuntimeError), transaction() as inner:
        queue.enqueue(inner, "test.note")
        raise RuntimeError
    assert conn.execute("SELECT count(*) AS n FROM tasks").fetchone()["n"] == 0


def test_interrupted_task_with_a_waiting_twin_is_not_doubled(conn):
    add("test.note", key="k")
    conn.execute("UPDATE tasks SET state = 'running'")
    add("test.note", key="k")
    queue.recover()
    queue.run_all()
    assert calls == ["x"]


def test_periodic_tasks_keep_their_distance(conn):
    last = {}
    worker.schedule(last, 1000)
    worker.schedule(last, 1005)
    assert conn.execute("SELECT count(*) AS n FROM tasks").fetchone()["n"] == len(worker.PERIODIC)


def test_migrations_can_run_again():
    migrate()


WORKER = """
import time
from karix import queue, worker
from karix.db import transaction

@queue.task("test.slow")
def slow():
    with transaction() as conn:
        conn.execute("INSERT INTO steps VALUES ('start')")
    with transaction() as conn:
        first = conn.execute("SELECT count(*) AS n FROM steps").fetchone()["n"] == 1
    if first:
        time.sleep(60)
    with transaction() as conn:
        conn.execute("INSERT INTO steps VALUES ('end')")

worker.main()
"""


def test_killed_worker_finishes_the_task_after_a_restart(conn):
    queue.task("test.slow")(lambda: None)
    conn.execute("CREATE TABLE steps(name text)")

    def count(name):
        return conn.execute("SELECT count(*) AS n FROM steps WHERE name = %s", (name,)).fetchone()[
            "n"
        ]

    def wait_for(condition):
        deadline = time.monotonic() + 20
        while not condition():
            assert time.monotonic() < deadline
            time.sleep(0.1)

    try:
        add("test.slow")
        start = [sys.executable, "-c", WORKER]
        first = subprocess.Popen(start, env=os.environ)
        wait_for(lambda: count("start") == 1)
        first.kill()
        first.wait()
        second = subprocess.Popen(start, env=os.environ)
        wait_for(
            lambda: (
                conn.execute("SELECT state FROM tasks WHERE kind = 'test.slow'").fetchone()["state"]
                == "done"
            )
        )
        second.send_signal(signal.SIGTERM)
        assert second.wait(timeout=35) == 0
        assert (count("start"), count("end")) == (2, 1)
    finally:
        conn.execute("DROP TABLE steps")


@pytest.mark.parametrize("text", ["a\x00b", "a\ud800b"])
def test_unreadable_error_does_not_stop_the_lane(conn, monkeypatch, text):
    done = []

    def fail():
        raise ValueError(text)

    monkeypatch.setitem(queue.KINDS, "test.fail", queue.Kind(fail, "misc"))
    monkeypatch.setitem(queue.KINDS, "test.next", queue.Kind(lambda: done.append(1), "misc"))
    with transaction() as own:
        queue.enqueue(own, "test.fail", priority=5)
        queue.enqueue(own, "test.next")
    queue.run_all()
    row = conn.execute("SELECT * FROM tasks WHERE kind = 'test.fail'").fetchone()
    assert row["state"] == "queued" and "ValueError" in row["error"]
    assert done == [1]


def test_problem_with_the_queue_does_not_end_the_thread(monkeypatch):
    calls = []

    def run_next(lane):
        calls.append(lane)
        if len(calls) == 1:
            raise RuntimeError("unexpected")
        worker.stop.set()

    monkeypatch.setattr(queue, "run_next", run_next)
    monkeypatch.setattr(worker.stop, "wait", lambda _: None)
    worker.lane_loop("misc")
    worker.stop.clear()
    assert len(calls) == 2


def test_waiting_task_takes_the_newest_payload(monkeypatch):
    seen = []
    monkeypatch.setitem(queue.KINDS, "test.n", queue.Kind(lambda n: seen.append(n), "misc"))
    with transaction() as own:
        queue.enqueue(own, "test.n", {"n": 1}, key="k")
        queue.enqueue(own, "test.n", {"n": 2}, key="k")
    queue.run_all()
    assert seen == [2]
