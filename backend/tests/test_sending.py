import email
import imaplib
import os
import signal
import ssl
import subprocess
import sys
import threading
import time
from email import policy
from pathlib import Path

import psycopg
import pytest
from fakes import FakeSMTP
from test_products import product

from karix import conversations, outreach, queue
from karix.db import transaction
from karix.mail import send
from karix.mail.account import GMAIL, Account, MailError


@pytest.fixture
def smtp(monkeypatch):
    """The server of the user's mailbox."""
    fake = FakeSMTP()
    account = Account("gmail", "Ada", "ada@example.com", "ada", "x", **GMAIL)
    monkeypatch.setattr(send.mailbox, "saved", lambda conn: account)
    monkeypatch.setattr(send.mailbox, "open_smtp", lambda account: fake.connect())
    yield fake
    fake.close()


@pytest.fixture
def mailpit(monkeypatch):
    """The local mailbox of the test mode."""
    fake = FakeSMTP()
    monkeypatch.setenv("TEST_SMTP", fake.address)
    yield fake
    fake.close()


@pytest.fixture
def item(api):
    api.put("/api/settings/footer", json={"footer": "Ada\nexample.com"})
    return api.post("/api/products", json=product()).json()


def creator(conn, item, name="Ogrodnik", email=None, verdict="match", score=0):
    """An evaluated creator with a certain address. Returns the ID of the evaluation."""
    row = conn.execute(
        """INSERT INTO creators(platform, external_id, name) VALUES ('youtube', %s, %s)
        ON CONFLICT(platform, external_id) DO UPDATE SET name = excluded.name RETURNING id""",
        (name, name),
    ).fetchone()
    conn.execute(
        """INSERT INTO contacts(creator_id, email, business, certain, source)
        VALUES (%s, %s, true, true, 'opis kanału') ON CONFLICT DO NOTHING""",
        (row["id"], email or f"{name.lower()}@example.com"),
    )
    return conn.execute(
        """INSERT INTO evaluations(product_id, creator_id, verdict, score)
        VALUES (%s, %s, %s, %s) RETURNING id""",
        (item["id"], row["id"], verdict, score),
    ).fetchone()["id"]


def consider(*ids):
    with transaction() as conn:
        for evaluation_id in ids:
            outreach.consider(conn, evaluation_id)


def mode(conn, name, trial=()):
    conn.execute("UPDATE settings SET mode = %s, trial_emails = %s", (name, list(trial)))


def go():
    """What the worker does when nothing disturbs it."""
    with transaction() as conn:
        conversations.wake(conn)
    queue.run_all()


def states(conn, table="messages"):
    return [r["state"] for r in conn.execute(f"SELECT state FROM {table} ORDER BY id")]


def recipients(server):
    return [recipient for recipient, _ in server.received]


def content(mail):
    return mail.get_content().replace("\r\n", "\n").strip()


def later(conn, interval):
    conn.execute(
        "UPDATE messages SET at = at - %s::interval, due = due - %s::interval", [interval] * 2
    )
    conn.execute("UPDATE settings SET hold_until = NULL")


# --- Nobody gets mail by mistake ---


def test_found_creators_get_nothing_until_the_user_turns_sending_on(conn, item, smtp, mailpit):
    consider(creator(conn, item))
    go()
    assert smtp.received == []
    assert recipients(mailpit) == ["ogrodnik@example.com"]  # Only the local mailbox.


def test_trial_mail_goes_only_to_the_listed_addresses(conn, api, item, smtp, mailpit):
    mode(conn, "trial", ["ja@example.com"])
    consider(creator(conn, item), creator(conn, item, "Ja"))
    # Even a message that somehow got to the queue.
    conn.execute(
        """INSERT INTO conversations(product_id, creator_id, email, mode, subject)
        SELECT product_id, creator_id, 'ogrodnik@example.com', 'trial', 'x' FROM conversations"""
    )
    conn.execute(
        """INSERT INTO messages(conversation_id, direction, kind, state, step, body, due)
        VALUES (2, 'out', 'answer', 'queued', 'a', 'x', now())"""
    )
    go()
    assert recipients(smtp) == ["ja@example.com"] and mailpit.received == []


def test_the_last_look_before_the_server_stops_a_message(conn, item, smtp, monkeypatch):
    """The settings change after the message was chosen, right before it is sent."""
    changes = [
        "UPDATE settings SET trial_emails = '{}'",
        "UPDATE settings SET paused = true",
        "UPDATE settings SET mode = 'test'",
        "INSERT INTO blocked(email, reason) VALUES ('ja@example.com', 'manual')",
        "UPDATE evaluations SET decision = 'no_match'",
        "UPDATE evaluations SET verdict = 'waiting'",
    ]
    mode(conn, "trial", ["ja@example.com"])
    consider(creator(conn, item, "Ja"))
    real = send.claim
    for change in changes:

        def claim(inner, sender, change=change):
            row = real(inner, sender)
            conn.execute(change)
            return row

        monkeypatch.setattr(send, "claim", claim)
        assert send.one()
        assert smtp.received == [] and states(conn) == ["queued"], change
        conn.execute("DELETE FROM blocked")
        conn.execute("UPDATE evaluations SET verdict = 'match', decision = NULL")
        conn.execute("UPDATE settings SET paused = false")
        mode(conn, "trial", ["ja@example.com"])
    monkeypatch.setattr(send, "claim", real)
    go()
    assert recipients(smtp) == ["ja@example.com"]


def test_the_test_mode_never_uses_the_real_mailbox(monkeypatch, mailpit):
    monkeypatch.setattr(send.mailbox, "open_smtp", lambda account: pytest.fail("real mailbox"))
    send.connect("test", object()).quit()


def test_mail_leaves_the_program_in_one_place():
    for path in Path(send.__file__).parents[1].rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        if path.name != "send.py":
            assert not any(w in text for w in (".sendmail(", ".send_message(", ".rcpt(")), path


def test_turning_real_sending_on_needs_the_right_number(conn, api, item, smtp):
    for name in ("A", "B"):
        consider(creator(conn, item, name))
    creator(conn, item, "C", "a@example.com")  # Shares an address, so it is the same person.
    path = "/api/sending/mode"
    assert api.get("/api/sending/recipients").json() == {"recipients": 2}
    assert conn.execute("SELECT mode FROM settings").fetchone()["mode"] == "test"
    assert api.put(path, json={"mode": "live"}).status_code == 409
    assert api.put(path, json={"mode": "live", "recipients": 1}).status_code == 409
    assert api.get("/api/sending").json()["mode"] == "test"
    go()
    assert smtp.received == []
    assert api.put(path, json={"mode": "live", "recipients": 2}).status_code == 200
    api.put("/api/settings/footer", json={"footer": " "})
    assert "stopk" in api.put(path, json={"mode": "live", "recipients": 2}).json()["detail"]
    go()
    assert smtp.received == []  # Without the footer everything waits.
    assert "stopk" in api.get("/api/sending").json()["problem"]


def test_trial_mode_needs_addresses(api, item, smtp):
    assert api.put("/api/sending/mode", json={"mode": "trial"}).status_code == 422
    api.put("/api/sending/trial-emails", json={"emails": ["Ja@Example.com"]})
    assert api.put("/api/sending/mode", json={"mode": "trial"}).status_code == 200
    assert api.get("/api/sending").json()["trial_emails"] == ["ja@example.com"]


# --- The first mail ---


def test_first_mail_is_the_preview(conn, api, item, mailpit):
    consider(creator(conn, item, "Zażółć", "z@example.com"))
    draft = {k: item[k] for k in ("name", "platform", "description", "url", "trailer", "subject")}
    preview = api.post(
        "/api/products/preview",
        json=draft | {"body": item["offers"][0]["body"], "channel": "Zażółć"},
    ).json()
    shown = api.get("/api/conversations/1").json()["messages"][0]
    go()
    mail = mailpit.received[0][1]
    assert mail["Subject"] == preview["subject"] == shown["subject"]
    assert content(mail) == preview["text"] == shown["body"]
    assert preview["text"].endswith("Ada\nexample.com")
    row = conn.execute("SELECT * FROM messages").fetchone()
    assert (row["state"], row["step"], row["body"]) == (
        "sent",
        f"offer:{item['offers'][0]['id']}",
        preview["text"],
    )
    assert mail["Message-ID"] == row["message_id"] and row["footer"] == "Ada\nexample.com"
    queue.run_all()
    consider(1)
    go()
    assert len(mailpit.received) == 1


def test_waiting_mail_uses_the_current_offer(conn, api, item, mailpit):
    consider(creator(conn, item))
    offers = [{"name": "Nowa", "body": "Nowa treść"}]
    api.put(f"/api/products/{item['id']}", json=product(offers=offers, subject="Nowy temat"))
    go()
    mail = mailpit.received[0][1]
    assert mail["Subject"] == "Nowy temat" and mail.get_content().startswith("Nowa treść")
    assert conn.execute("SELECT subject FROM conversations").fetchone()["subject"] == "Nowy temat"


def test_missing_data_waits_for_the_user_and_then_leaves(conn, api, item, mailpit):
    consider(creator(conn, item))
    path = f"/api/products/{item['id']}"
    api.put(path, json=product(offers=[{"name": "A", "body": "{zwiastun}"}]))
    go()
    row = api.get("/api/conversations").json()["rows"][0]
    assert mailpit.received == [] and row["status"] == "decision" and "zwiastun" in row["need"]
    api.put(path, json=product(offers=[{"name": "A", "body": "Film"}]))
    go()
    assert len(mailpit.received) == 1 and states(conn, "conversations") == ["active"]


def test_only_a_current_match_gets_mail(conn, item, mailpit):
    first, second = creator(conn, item, "A"), creator(conn, item, "B")
    consider(first, second, creator(conn, item, "C", verdict="review"))
    conn.execute("UPDATE evaluations SET verdict = 'waiting' WHERE id = %s", (first,))
    conn.execute("UPDATE evaluations SET verdict = 'no_match' WHERE id = %s", (second,))
    consider(first)
    go()  # B is withdrawn by the sending itself, A waits for its evaluation.
    assert mailpit.received == []
    assert states(conn, "conversations") == ["active", "closed"]
    conn.execute("UPDATE evaluations SET verdict = 'match'")
    consider(first, second)
    go()
    assert sorted(recipients(mailpit)) == ["a@example.com", "b@example.com"]


def test_rejected_address_withdraws_and_the_next_one_is_used(conn, api, item, mailpit):
    evaluation = creator(conn, item)
    consider(evaluation)
    api.put("/api/contacts/1", json={"accepted": False})
    assert states(conn, "conversations") == ["closed"]
    assert api.get("/api/conversations").json()["rows"] == []  # It never happened.
    api.post("/api/creators/1/contacts", json={"email": "nowy@example.com"})
    go()
    assert recipients(mailpit) == ["nowy@example.com"]


def test_removed_product_cancels_its_mail(conn, api, item, mailpit):
    consider(creator(conn, item))
    api.delete(f"/api/products/{item['id']}")
    go()
    assert mailpit.received == [] and states(conn) == ["cancelled"]


# --- One address, one conversation ---


def test_one_mail_for_channels_with_the_same_address(conn, item, mailpit):
    consider(*(creator(conn, item, n, "razem@example.com") for n in ("A", "B")))
    go()
    with transaction() as inner:
        conversations.close(inner, 1, "no_reply")
    queue.KINDS["outreach.sweep"].handler()
    go()
    assert recipients(mailpit) == ["razem@example.com"]


def test_another_product_waits_for_the_end_of_the_conversation(conn, api, item, mailpit):
    other = api.post("/api/products", json=product(name="Inny")).json()
    consider(creator(conn, item), creator(conn, other))
    go()
    assert len(mailpit.received) == 1
    with transaction() as inner:
        conversations.close(inner, 1, "accepted")
    queue.KINDS["outreach.sweep"].handler()
    go()
    assert len(mailpit.received) == 1  # The user is talking with the creator now.
    conn.execute("UPDATE conversations SET closed = now() - interval '31 days'")
    queue.KINDS["outreach.sweep"].handler()
    go()
    assert [m["Subject"].split(" i ")[0] for _, m in mailpit.received] == ["Ogródek 3000", "Inny"]


def test_parallel_evaluations_start_one_conversation(conn, item):
    ids = [creator(conn, item, f"K{n}", "razem@example.com") for n in range(6)]
    threads = [threading.Thread(target=consider, args=(i,)) for i in ids]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(states(conn, "conversations")) == 1


def test_a_test_does_not_count_as_a_contact(conn, api, item, smtp, mailpit):
    consider(creator(conn, item))
    go()
    with transaction() as inner:
        conversations.block(inner, "ogrodnik@example.com", "opt_out", mode="test")
    assert api.get("/api/blocked").json() == []
    assert api.get("/api/sending/recipients").json() == {"recipients": 1}


def test_blocked_address(conn, api, item, mailpit):
    consider(creator(conn, item))
    api.post("/api/blocked", json={"email": "Ogrodnik@example.com"})
    consider(1)
    go()
    assert mailpit.received == [] and states(conn, "conversations") == ["closed"]
    assert api.delete("/api/blocked/ogrodnik@example.com").status_code == 200
    assert api.get("/api/blocked").json() == []


# --- Interrupted and failed attempts ---


class Crash(BaseException):
    pass


@pytest.mark.parametrize("moment", ["before", "during", "after"])
def test_interruption_never_gives_two_mails(conn, api, item, mailpit, monkeypatch, moment):
    consider(creator(conn, item))
    name = "settle" if moment == "after" else "hand_over"
    real = getattr(send, name)

    def crash(*args):
        if moment == "during":
            real(*args)
        raise Crash

    monkeypatch.setattr(send, name, crash)
    with pytest.raises(Crash):
        send.run()
    monkeypatch.setattr(send, name, real)
    queue.recover()
    go()
    go()
    assert len(mailpit.received) == (0 if moment == "before" else 1)
    assert states(conn) == ["uncertain"] and states(conn, "conversations") == ["decision"]
    path = "/api/conversations/1/messages/1/resolve"
    if moment == "before":
        assert api.post(path, json={"sent": False}).status_code == 200
        go()
    else:
        assert api.post(path, json={"sent": True}).status_code == 200
    go()
    assert len(mailpit.received) == 1 and states(conn) == ["sent"]
    assert states(conn, "conversations") == ["active"]
    assert api.post(path, json={"sent": False}).status_code == 409


WORKER = "from karix import worker; worker.main()"


def test_killed_worker_does_not_repeat_the_mail(conn, item, mailpit):
    release = threading.Event()
    mailpit.script = lambda stage, recipient: (
        release.wait(20) and None if stage == "accept" else None
    )
    consider(creator(conn, item))

    def wait_for(condition):
        deadline = time.monotonic() + 20
        while not condition():
            assert time.monotonic() < deadline
            time.sleep(0.05)

    start = [sys.executable, "-c", WORKER]
    first = subprocess.Popen(start, env=os.environ)
    wait_for(lambda: len(mailpit.received) == 1)  # The server has it, the worker does not know.
    first.kill()
    first.wait()
    release.set()
    second = subprocess.Popen(start, env=os.environ)
    wait_for(lambda: states(conn) == ["uncertain"])
    second.send_signal(signal.SIGTERM)
    assert second.wait(timeout=35) == 0
    assert len(mailpit.received) == 1


def test_the_database_refuses_the_same_message_twice(conn, item):
    consider(creator(conn, item))
    with pytest.raises(psycopg.errors.UniqueViolation), transaction() as inner:
        conversations.queue(
            inner, 1, kind="offer", step=f"offer:{item['offers'][0]['id']}", body="x"
        )


@pytest.mark.parametrize(
    ("stage", "answer", "state", "paused"),
    [
        ("rcpt", "550 5.1.1 no such user", "failed", False),
        ("rcpt", "550 no such user", "failed", False),
        ("rcpt", "450 4.2.1 later", "queued", False),
        ("rcpt", "drop", "queued", False),
        ("mail", "drop", "queued", False),
        ("mail", "553 not your address", "queued", True),
        ("data", "554 5.7.1 spam", "failed", False),
        ("accept", "550 5.4.5 daily limit", "queued", True),
        ("accept", "550 5.7.1 spam", "failed", False),
        ("accept", "550 5.7.1 sp\0am", "failed", False),
        ("accept", "451 later", "queued", False),
        ("accept", "drop", "uncertain", False),
    ],
)
def test_answers_of_the_server(conn, api, item, smtp, stage, answer, state, paused):
    mode(conn, "live")
    consider(creator(conn, item))
    smtp.script = lambda s, recipient: answer if s == stage else None
    go()
    assert states(conn) == [state]
    assert api.get("/api/sending").json()["paused"] is paused
    bounced = answer.endswith("no such user")
    assert [b["reason"] for b in api.get("/api/blocked").json()] == ["bounced"] * bounced
    status = conn.execute("SELECT state, outcome FROM conversations").fetchone()
    if bounced:
        assert status == {"state": "closed", "outcome": "bounced"}
    elif state == "queued":
        assert status["state"] == "active"
        smtp.script = lambda *_: None
        api.post("/api/sending/resume")
        later(conn, "1 hour")
        before = len(smtp.received)
        go()
        assert len(smtp.received) == before + 1 and states(conn) == ["sent"]
    else:
        assert status["state"] == "decision"


def test_refused_message_can_be_repeated_by_the_user(conn, api, item, mailpit):
    consider(creator(conn, item))
    mailpit.script = lambda stage, _: "554 5.7.1 no" if stage == "data" else None
    go()
    mailpit.script = lambda *_: None
    go()
    assert mailpit.received == []
    assert api.post("/api/conversations/1/messages/1/retry").status_code == 200
    go()
    assert len(mailpit.received) == 1


def test_impossible_address_is_certainly_not_sent(conn, item, mailpit):
    consider(creator(conn, item, email="zażółć@example.com"))
    go()
    assert states(conn) == ["failed"] and mailpit.received == []


def test_endless_later_gives_up(conn, item, mailpit):
    consider(creator(conn, item))
    mailpit.script = lambda stage, _: "450 later" if stage == "rcpt" else None
    for _ in range(send.TRIES):
        go()
        later(conn, "1 day")
    assert states(conn) == ["failed"] and states(conn, "conversations") == ["decision"]


def test_a_series_of_refusals_pauses_the_sending(conn, api, item, mailpit):
    consider(*(creator(conn, item, f"K{n}") for n in range(8)))
    mailpit.script = lambda stage, _: "554 5.7.1 spam" if stage == "data" else None
    go()
    assert states(conn).count("failed") == send.FAILURES
    status = api.get("/api/sending").json()
    assert status["paused"] and "spam" in status["pause_reason"] and status["queued"] == 3
    mailpit.script = lambda *_: None
    api.post("/api/sending/resume")
    go()
    assert len(mailpit.received) == 3


def test_mailbox_problem_leaves_messages_untouched(conn, api, item, smtp, monkeypatch):
    mode(conn, "live")
    consider(creator(conn, item))

    def broken(auth):
        def open_smtp(account):
            raise MailError("Nie działa", auth=auth)

        return open_smtp

    monkeypatch.setattr(send.mailbox, "open_smtp", broken(False))
    go()
    status = api.get("/api/sending").json()
    assert states(conn) == ["queued"] and not status["paused"]
    conn.execute("UPDATE settings SET hold_until = NULL")
    monkeypatch.setattr(send.mailbox, "open_smtp", broken(True))
    go()
    assert states(conn) == ["queued"] and api.get("/api/sending").json()["paused"]


# --- The pace ---


def test_daily_limit_and_breaks(conn, api, item, smtp):
    mode(conn, "live")
    api.put("/api/sending/limit", json={"daily_limit": 2})
    consider(*(creator(conn, item, f"K{n}", score=n) for n in range(4)))
    go()
    assert recipients(smtp) == ["k3@example.com"]  # The best one first.
    assert api.get("/api/sending").json()["next"]
    later(conn, "9 hours")
    go()
    assert len(smtp.received) == 1  # Two a day means about 12 hours between them.
    later(conn, "6 hours")
    go()
    assert recipients(smtp) == ["k3@example.com", "k2@example.com"]
    later(conn, "8 hours")
    go()
    assert len(smtp.received) == 2
    later(conn, "7 hours")
    go()
    assert len(smtp.received) == 3


def test_approved_answer_does_not_wait_for_the_limit(conn, api, item, smtp):
    mode(conn, "live")
    api.put("/api/sending/limit", json={"daily_limit": 1})
    consider(creator(conn, item), creator(conn, item, "Inny"))
    go()
    first = conn.execute("SELECT message_id FROM messages WHERE id = 1").fetchone()["message_id"]
    conn.execute(
        """INSERT INTO messages(conversation_id, direction, kind, state, body, message_id, at)
        VALUES (1, 'in', 'reply', 'received', 'Ile?', '<r@example.com>', now())"""
    )
    with transaction() as inner:
        conversations.need(inner, 1, "Pytanie")
        draft = conversations.queue(
            inner, 1, kind="answer", step="answer:3", body="Szkic", state="draft"
        )
    go()
    assert len(smtp.received) == 1  # A draft never leaves by itself.
    with transaction() as inner:
        conversations.approve(inner, draft, "Poprawione")
    go()
    mail = smtp.received[1][1]
    assert content(mail) == "Poprawione\n\nAda\nexample.com"
    assert mail["Subject"] == "Re: Ogródek 3000 i Ogrodnik"
    assert mail["In-Reply-To"] == "<r@example.com>"
    assert mail["References"].split() == [first, "<r@example.com>"]
    assert len(smtp.received) == 2
    with pytest.raises(Exception, match="nieaktualny"), transaction() as inner:
        conversations.approve(inner, draft, "Jeszcze raz")


def test_reminder_needs_its_check(conn, item, mailpit, monkeypatch):
    consider(creator(conn, item))
    go()
    with transaction() as inner:
        conversations.queue(inner, 1, kind="reminder", step="reminder:1", body="Przypominam")
    monkeypatch.setattr(send, "CHECKS", {})
    go()
    assert len(mailpit.received) == 1
    monkeypatch.setitem(send.CHECKS, "reminder", lambda *_: "stara skrzynka")
    later(conn, "5 minutes")
    go()
    assert len(mailpit.received) == 1
    monkeypatch.setitem(send.CHECKS, "reminder", lambda *_: None)
    later(conn, "5 minutes")
    go()
    assert len(mailpit.received) == 2


def test_stop_works_at_once(conn, api, item, mailpit):
    consider(creator(conn, item))
    api.post("/api/sending/pause")
    go()
    assert mailpit.received == [] and api.get("/api/sending").json()["queued"] == 1
    api.post("/api/sending/resume")
    queue.run_all()
    assert len(mailpit.received) == 1


def test_changing_the_mode_does_not_end_a_pause(conn, api, item, mailpit):
    consider(creator(conn, item))
    with transaction() as inner:
        send.pause(inner, "Przywrócono kopię")
    assert api.put("/api/sending/mode", json={"mode": "test"}).status_code == 200
    go()
    status = api.get("/api/sending").json()
    assert status["paused"] and status["pause_reason"] == "Przywrócono kopię"
    assert mailpit.received == []


# --- The panel ---


def test_trial_conversation(conn, api, item, smtp):
    body = {"product_id": item["id"], "email": "ja@example.com", "channel": "Mój kanał"}
    path = "/api/conversations/trial"
    mode(conn, "trial")
    assert api.post(path, json=body).status_code == 422
    mode(conn, "trial", ["ja@example.com"])
    made = api.post(path, json=body).json()
    assert api.post(path, json=body).status_code == 409
    go()
    assert recipients(smtp) == ["ja@example.com"]
    shown = api.get(f"/api/conversations/{made['id']}").json()
    assert (shown["status"], shown["channel"], shown["url"]) == ("waiting", "Mój kanał", None)
    api.post(f"/api/conversations/{made['id']}/close")
    assert api.post(path, json=body).status_code == 200  # It can be tried many times.
    mode(conn, "live")
    assert api.post(path, json=body).status_code == 409


def test_list_of_conversations(conn, api, item, mailpit):
    consider(creator(conn, item, "A"), creator(conn, item, "B"))
    go()
    consider(creator(conn, item, "C"))
    api.post("/api/conversations/2/block")
    got = api.get("/api/conversations").json()
    assert got["counts"] == {"waiting": 1, "closed": 1, "queued": 1} and len(got["rows"]) == 3
    assert [r["channel"] for r in api.get("/api/conversations?status=queued").json()["rows"]] == [
        "C"
    ]
    assert [r["channel"] for r in api.get("/api/conversations?q=a@ex").json()["rows"]] == ["A"]
    assert api.get("/api/conversations?mode=live").json()["rows"] == []
    assert api.get("/api/conversations/99").status_code == 404
    assert len(api.get("/api/conversations", params={"q": "a@\0ex"}).json()["rows"]) == 1
    assert api.get("/api/conversations", params={"page": 10**30}).status_code == 422


def test_notification_goes_only_to_the_user(conn, api, smtp, mailpit):
    with pytest.raises(MailError):
        send.to_user("A", "B")
    api.put("/api/settings/notify", json={"email": "ja@example.com"})
    send.to_user("Zgoda", "Treść")
    mode(conn, "trial")
    send.to_user("Zgoda", "Treść")
    assert recipients(mailpit) == recipients(smtp) == ["ja@example.com"]


def test_real_mail_server_takes_the_mail(conn, api, item, mailserver):
    """The whole way through TLS, signing in and a real mailbox, in the trial mode."""
    assert api.put("/api/settings/mail", json=mailserver.account()).status_code == 200
    api.put("/api/sending/trial-emails", json={"emails": ["creator@example.com"]})
    assert api.put("/api/sending/mode", json={"mode": "trial"}).status_code == 200
    body = {"product_id": item["id"], "email": "creator@example.com", "channel": "Ąę"}
    assert api.post("/api/conversations/trial", json=body).status_code == 200
    go()
    assert states(conn) == ["sent"], conn.execute("SELECT error FROM messages").fetchall()
    context = ssl.create_default_context(cafile=mailserver.ca)
    with imaplib.IMAP4_SSL("localhost", mailserver.imaps, ssl_context=context) as box:
        box.login("creator@example.com", "secret")
        box.select("INBOX")
        _, found = box.search(None, "ALL")
        _, data = box.fetch(found[0].split()[-1], "(RFC822)")
    mail = email.message_from_bytes(data[0][1], policy=policy.default)
    row = conn.execute("SELECT * FROM messages").fetchone()
    assert mail["Message-ID"] == row["message_id"] and mail["Subject"] == row["subject"]
    assert content(mail) == row["body"]
    assert mail["From"].addresses[0].display_name == "Ada z Przykładu"
