"""Reading a real IMAP server (GreenMail), and a whole conversation between two mailboxes."""

import email
import imaplib
import smtplib
import ssl
import time
from datetime import UTC, datetime
from email import policy

import pytest
from fakes import KEY, FakeSMTP
from mails import FOOTER, bounce, mail
from test_replies import CREATOR, OWN, Brain, add_product, days_pass, get, messages, start

from karix import notify, queue, secrets
from karix.db import transaction
from karix.mail import inbox, send


class Mailbox:
    """One of the two mailboxes, seen by its owner."""

    def __init__(self, server, user):
        self.server, self.user = server, user
        self.tls = ssl.create_default_context(cafile=server.ca)

    def imap(self):
        client = imaplib.IMAP4_SSL("localhost", self.server.imaps, ssl_context=self.tls)
        client.login(f"{self.user}@example.com", "secret")
        return client

    def clean(self):
        with self.imap() as client:
            for folder in ("INBOX", "Sent", "Spam"):
                if client.select(folder)[0] == "OK":
                    client.store("1:*", "+FLAGS", "\\Deleted")
                    client.expunge()

    def put(self, raw, folder="INBOX"):
        with self.imap() as client:
            if folder != "INBOX":
                client.create(folder)
            assert client.append(folder, None, datetime.now(UTC), raw)[0] == "OK"

    def read(self, folder="INBOX"):
        with self.imap() as client:
            client.select(folder, readonly=True)
            found = client.search(None, "ALL")[1][0].split()
            return [
                email.message_from_bytes(
                    client.fetch(n, "(BODY.PEEK[])")[1][0][1], policy=policy.default
                )
                for n in found
            ]

    def unseen(self):
        with self.imap() as client:
            client.select("INBOX", readonly=True)
            return len(client.search(None, "UNSEEN")[1][0].split())

    def send(self, raw, to):
        with smtplib.SMTP_SSL("localhost", self.server.smtps, context=self.tls) as client:
            client.login(f"{self.user}@example.com", "secret")
            client.sendmail(f"{self.user}@example.com", [to], raw)


@pytest.fixture
def app(mailserver, api):
    box = Mailbox(mailserver, "app")
    box.clean()
    assert api.put("/api/settings/mail", json=mailserver.account()).is_success
    return box


@pytest.fixture
def creator(mailserver):
    box = Mailbox(mailserver, "creator")
    box.clean()
    return box


@pytest.fixture
def brain(openai, conn):
    with transaction() as tx:
        secrets.save(tx, "openai", KEY)
    return Brain(openai)


def state(conn):
    return conn.execute("SELECT * FROM mailbox").fetchone()


def test_only_answers_are_taken_and_nothing_is_changed(conn, app, monkeypatch):
    chat = start(conn)
    downloaded = []
    original = inbox.parse
    monkeypatch.setattr(inbox, "parse", lambda raw: downloaded.append(raw) or original(raw))
    app.put(
        mail(
            "Obiad o 14",
            sender="mama@example.net",
            Subject="Obiad",
            In_Reply_To=None,
            References=None,
            Message_ID="<m@x.example>",
        )
    )
    app.put(mail("Chętnie, zażółć gęślą jaźń"))
    inbox.read()
    assert [m["body"] for m in messages(conn, chat, kind="reply")] == ["Chętnie, zażółć gęślą jaźń"]
    assert len(downloaded) == 1
    assert app.unseen() == 2
    with transaction() as tx:
        assert inbox.fresh(tx)
    inbox.read()
    app.put(mail("Jeszcze jedno", Message_ID="<r2@example.net>"))
    inbox.read()
    assert len(messages(conn, chat, kind="reply")) == 2
    assert len(downloaded) == 2


def test_nothing_is_read_before_the_first_real_mail(conn, app):
    start(conn, mode="test")
    inbox.read()
    assert state(conn) is None


def test_spam_and_sent_folders(conn, app):
    first = start(conn)
    second = start(conn, email="other@example.com", message_id="<o2@example.com>")
    app.put(mail("Zgoda"), "Spam")
    app.put(
        mail(
            "Zadzwonię",
            sender=OWN,
            to="other@example.com",
            Message_ID="<own@example.com>",
            In_Reply_To=None,
            References=None,
        ),
        "Sent",
    )
    inbox.read()
    assert messages(conn, first, kind="reply")
    assert get(conn, second)["outcome"] == "taken_over"
    assert set(state(conn)["folders"]) == {"sent", "inbox", "junk"}


def test_bounce_found_in_the_inbox(conn, app):
    chat = start(conn)
    app.put(bounce())
    inbox.read()
    assert get(conn, chat)["outcome"] == "bounced"


def test_renumbered_folder_is_read_again_without_repeating(conn, app):
    chat = start(conn)
    app.put(mail("Zgoda"))
    inbox.read()
    conn.execute("UPDATE mail_folders SET uidvalidity = 1, uid = 999999")
    app.put(mail("Druga", Message_ID="<r2@example.net>"))
    inbox.read()
    assert len(messages(conn, chat, kind="reply")) == 2


def test_interrupted_reading_continues(conn, app, monkeypatch):
    chat = start(conn)
    app.put(mail("Pierwsza"))
    app.put(mail("Druga", Message_ID="<r2@example.net>"))
    original, calls = inbox.replies.receive, []

    def broken(*args):
        calls.append(args)
        if len(calls) == 2:
            raise imaplib.IMAP4.abort("zerwane")
        original(*args)

    monkeypatch.setattr(inbox.replies, "receive", broken)
    inbox.read()
    assert "przerwany" in state(conn)["problem"]
    with transaction() as tx:
        assert not inbox.fresh(tx)
    inbox.read()
    assert [m["body"] for m in messages(conn, chat, kind="reply")] == ["Pierwsza", "Druga"]
    assert state(conn)["problem"] is None


def test_broken_mail_does_not_stop_the_reading(conn, app, monkeypatch):
    chat = start(conn)
    original = inbox.replies.receive

    def picky(tx, received, *args):
        if "zły" in received.text:
            raise ValueError("unexpected")
        original(tx, received, *args)

    monkeypatch.setattr(inbox.replies, "receive", picky)
    app.put(mail("zły", Message_ID="<bad@example.net>"))
    inbox.read()
    assert "nie umie odczytać" in get(conn, chat)["need"]
    app.put(mail("Dobry"))
    inbox.read()
    assert [m["body"] for m in messages(conn, chat, kind="reply")] == ["Dobry"]
    assert state(conn)["problem"] is None


def test_unfinished_draft_of_the_user_is_not_a_sent_mail(conn, app):
    chat = start(conn)
    with app.imap() as client:
        raw = mail("Niedokończ", sender=OWN, to=CREATOR, Message_ID="<draft@example.com>")
        client.append("INBOX", "(\\Draft)", datetime.now(UTC), raw)
    inbox.read()
    assert get(conn, chat)["state"] == "active"


def test_trial_with_the_own_mailbox_is_refused(conn, app, api):
    product = add_product(conn)
    conn.execute("UPDATE settings SET mode = 'trial', trial_emails = %s", ([OWN],))
    body = {"product_id": product, "email": OWN, "channel": "Ja"}
    answer = api.post("/api/conversations/trial", json=body)
    assert answer.status_code == 422 and "drugą skrzynkę" in answer.json()["detail"]


def test_wrong_password_is_shown_and_stops_reminders(conn, app, brain):
    chat = start(conn)
    inbox.read()
    with transaction() as tx:
        secrets.save(tx, "mail", "zle")
    inbox.read()
    assert "odrzucił logowanie" in state(conn)["problem"]
    days_pass(conn, chat, 7)
    assert not messages(conn, chat, kind="reminder")


@pytest.mark.parametrize(
    "rows, expected",
    [
        (
            [
                rb'(\HasNoChildren) "/" "INBOX"',
                rb'(\HasChildren \Noselect) "/" "[Gmail]"',
                rb'(\All \HasNoChildren) "/" "[Gmail]/Wszystkie"',
                rb'(\HasNoChildren \Junk) "/" "[Gmail]/Spam"',
                rb'(\HasNoChildren \Sent) "/" "[Gmail]/Wys&AUI-ane"',
            ],
            [
                ("sent", '"[Gmail]/Wys&AUI-ane"'),
                ("inbox", '"[Gmail]/Wszystkie"'),
                ("junk", '"[Gmail]/Spam"'),
            ],
        ),
        (
            [
                rb'(\HasNoChildren) "." INBOX',
                rb'(\HasNoChildren) "." INBOX.Sent',
                rb'() "." INBOX.Junk',
            ],
            [("sent", "INBOX.Sent"), ("inbox", "INBOX"), ("junk", "INBOX.Junk")],
        ),
        ([rb"() NIL INBOX", rb'() "/" "Presentations"'], [("inbox", "INBOX")]),
    ],
)
def test_finding_folders(rows, expected):
    class Client:
        def list(self):
            return "OK", rows

    assert inbox.folders(Client()) == expected


def test_whole_conversation_between_two_mailboxes(conn, api, app, creator, brain, monkeypatch):
    """Real SMTP and IMAP, and the sending of stage 5: offer, refusal, next offer, consent."""
    product = add_product(conn)
    api.put("/api/settings/footer", json={"footer": FOOTER})
    api.put("/api/settings/notify", json={"email": OWN})
    conn.execute("UPDATE settings SET mode = 'trial', trial_emails = %s", ([CREATOR],))
    chat = api.post(
        "/api/conversations/trial", json={"product_id": product, "email": CREATOR, "channel": "Ola"}
    ).json()["id"]

    def turn(count):
        inbox.read()
        queue.run_all()
        for _ in range(50):
            if len(creator.read()) >= count:
                break
            time.sleep(0.1)
        received = creator.read()
        assert len(received) == count
        return received[-1]

    def reply(to, text, number):
        raw = mail(
            text,
            sender=CREATOR,
            Subject=f"Re: {to['Subject']}",
            Message_ID=f"<c{number}@example.net>",
            In_Reply_To=to["Message-ID"],
            References=to["Message-ID"],
            Date=None,
        )
        creator.send(raw, OWN)

    offer = turn(1)
    assert offer["Subject"] == "Współpraca: Gra Przykład"
    brain.says("decline")
    reply(offer, "Nie, dziękuję.", 1)
    turn(1)
    (draft,) = messages(conn, chat, state="draft")
    api.post(
        f"/api/conversations/{chat}/drafts/{draft['id']}/approve", json={"body": draft["body"]}
    )
    second = turn(2)
    assert (
        second["In-Reply-To"] == "<c1@example.net>" and offer["Message-ID"] in second["References"]
    )
    assert "800 zł" in second.get_content() and second.get_content().strip().endswith("STOP.")

    days_pass_with_reading(conn, chat)
    queue.run_all()
    reminder = turn(3)
    assert "800 zł" in reminder.get_content()

    brain.says("accept")
    reply(reminder, "Dobra, biorę!", 2)
    turn(3)
    assert get(conn, chat)["outcome"] == "accepted"
    notice = [m for m in app.read() if "zgadza się na ofertę" in m["Subject"]]
    assert len(notice) == 1 and notice[0]["To"] == OWN
    assert conn.execute("SELECT mail FROM notices").fetchone()["mail"] == "sent"
    turn(3)  # Nothing more leaves, and the notice itself is not an answer.
    assert len(messages(conn, chat)) == 5


def days_pass_with_reading(conn, chat):
    conn.execute(
        "UPDATE messages SET at = at - interval '7 days' WHERE conversation_id = %s", (chat,)
    )
    inbox.read()
    with transaction() as tx:
        queue.enqueue(tx, "followups.scan")


# --- Notifications ---


@pytest.fixture
def local(monkeypatch):
    fake = FakeSMTP()
    monkeypatch.setenv("TEST_SMTP", fake.address)
    yield fake
    fake.close()


def add_notice(conn):
    chat = start(conn, mode="test")
    row = get(conn, chat)
    with transaction() as tx:
        notify.accepted(tx, row, messages(conn, chat)[0]["id"])


def test_notification_goes_only_to_the_user_and_once(conn, api, local):
    api.put("/api/settings/notify", json={"email": "ja@example.com"})
    add_notice(conn)
    notify.deliver(1)
    notify.deliver(1)
    assert [r for r, _ in local.received] == ["ja@example.com"]


def test_notification_without_an_address_stays_in_the_panel(conn, api, local):
    add_notice(conn)
    notify.deliver(1)
    assert not local.received
    assert api.get("/api/notices").json()[0]["mail"] == "none"


def test_refused_notification_is_tried_again_and_interrupted_one_is_not(conn, api, local):
    api.put("/api/settings/notify", json={"email": "ja@example.com"})
    add_notice(conn)
    local.script = lambda stage, recipient: "451 later" if stage == "rcpt" else None
    with pytest.raises(send.MailError):
        notify.deliver(1)
    assert conn.execute("SELECT mail FROM notices").fetchone()["mail"] == "waiting"
    conn.execute("UPDATE notices SET mail = 'sending'")
    local.script = lambda stage, recipient: None
    notify.deliver(1)
    assert not local.received
    assert conn.execute("SELECT mail FROM notices").fetchone()["mail"] == "failed"
