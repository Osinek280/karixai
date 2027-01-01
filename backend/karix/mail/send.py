"""The only way out for mail.

A message is saved as 'sending', with its Message-ID, before the server hears about
it. Whatever breaks later, it is never sent again without the user: after a cut off
attempt it becomes 'uncertain'.
"""

import logging
import os
import random
import re
import smtplib
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from email.headerregistry import Address
from email.message import EmailMessage
from email.policy import SMTP
from email.utils import format_datetime, make_msgid

from karix import conversations, outreach
from karix.db import transaction
from karix.mail import account as mailbox
from karix.mail.account import MailError
from karix.queue import task

log = logging.getLogger(__name__)

BATCH = 20  # Messages of one run, so that reading the inbox gets its turn.
FAILURES = 5  # Refusals in a row that pause the sending.
TRIES = 5
ONLY_ASCII = SMTP.clone(cte_type="7bit")  # Not every server takes other characters.
UNCERTAIN = (
    "Połączenie zerwało się w trakcie wysyłania i nie wiadomo, czy mail wyszedł. "
    "Sprawdź folder Wysłane w swojej poczcie."
)

# Called right before a message of this kind is sent: check(conn, conversation, message).
# Returns None when it may go, or the reason to hold it, and then asks again later.
CHECKS: dict[str, Callable] = {}


def check(kind: str):
    def register(function):
        CHECKS[kind] = function
        return function

    return register


class Refused(Exception):
    """The server did not take the message, so it certainly was not sent.

    kind: later (try again), bounced (there is no such address), refused (this message),
    sender (our mailbox may not send).
    """

    def __init__(self, kind: str, text: str):
        super().__init__(text)
        self.kind = kind


class Unknown(Exception):
    """The connection broke after the message was handed over."""


class Withheld(Exception):
    """The user stopped the sending or changed its mode at the last moment."""


# --- The mail server ---


def connect(mode: str, account) -> smtplib.SMTP:
    """In the test mode it is always the local mailbox, whatever the settings say."""
    if mode != "test":
        if account is None:
            raise MailError("Podłącz skrzynkę w Ustawieniach.")
        return mailbox.open_smtp(account)
    host, port = os.environ.get("TEST_SMTP", "mailpit:1025").rsplit(":", 1)
    try:
        return smtplib.SMTP(host, int(port), timeout=mailbox.TIMEOUT)
    except (OSError, smtplib.SMTPException) as exc:
        raise MailError("Lokalna skrzynka testowa nie odpowiada.") from exc


def _reason(code: int, raw: bytes) -> str:
    # Without control characters, because the database refuses a NUL.
    text = re.sub(r"[\x00-\x1f\x7f]+", " ", raw.decode("utf-8", "replace"))
    return f"{code} {' '.join(text.split())}"[:500]


def _refused(code: int, raw: bytes, about_recipient: bool) -> Refused:
    text = _reason(code, raw)
    detail = re.search(r"\b[45]\.(\d{1,3})\.(\d{1,3})\b", text)
    if 400 <= code < 500:
        return Refused("later", text)
    if detail and detail.groups() == ("4", "5"):  # Gmail: the daily limit of the account.
        return Refused("sender", text)
    if detail:
        gone = detail.group(1) == "1" and detail.group(2) not in ("7", "8")
        return Refused("bounced" if gone or detail.groups() == ("2", "1") else "refused", text)
    if about_recipient and code in (550, 551, 553):
        return Refused("bounced", text)
    return Refused("refused", text)


def hand_over(client: smtplib.SMTP, sender: str, recipient: str, mail: EmailMessage):
    """Returns only when the server took the message. Raises Refused or Unknown."""
    try:
        client.ehlo_or_helo_if_needed()
        code, raw = client.mail(sender)
        if code != 250:
            raise Refused("later" if code < 500 else "sender", _reason(code, raw))
        code, raw = client.rcpt(recipient)
        if code not in (250, 251):
            raise _refused(code, raw, True)
    except (OSError, smtplib.SMTPException) as exc:
        raise Refused("later", "Połączenie z serwerem zostało zerwane") from exc
    except ValueError as exc:
        raise Refused("refused", "Adres zawiera niedozwolone znaki") from exc
    try:
        code, raw = client.data(mail.as_bytes(policy=ONLY_ASCII))
    except smtplib.SMTPDataError as exc:  # Refused before the text was sent.
        raise _refused(exc.smtp_code, exc.smtp_error, False) from exc
    except (OSError, smtplib.SMTPException) as exc:
        raise Unknown from exc
    if code != 250:
        raise _refused(code, raw, False)


def _leave(client):
    try:
        client.quit()
    except (OSError, smtplib.SMTPException):
        client.close()


def _write(name: str, sender: str, recipient: str, subject: str, text: str) -> EmailMessage:
    mail = EmailMessage(policy=ONLY_ASCII)
    mail["From"] = Address(name, addr_spec=sender)
    mail["To"] = Address(addr_spec=recipient)
    mail["Subject"] = subject
    mail["Date"] = format_datetime(datetime.now(UTC))
    mail.set_content(text)
    return mail


def _from(mode, account) -> tuple[str, str]:
    if account:
        return account.sender, account.email
    return "KarixAI", "test@example.com"  # Only the local mailbox ever sees it.


def to_user(subject: str, text: str):
    """A notification, only to the user's own address. Raises MailError if it was not sent."""
    with transaction() as conn:
        settings = conn.execute("SELECT mode, notify_email FROM settings").fetchone()
        account = mailbox.saved(conn)
    if not settings["notify_email"]:
        raise MailError("Podaj adres powiadomień w Ustawieniach.")
    name, sender = _from(settings["mode"], account)
    client = connect(settings["mode"], account)
    try:
        mail = _write(name, sender, settings["notify_email"], " ".join(subject.split()), text)
        mail["Message-ID"] = make_msgid(domain=sender.split("@")[1])
        # Automatic answers to it would only confuse the reading of the inbox.
        mail["Auto-Submitted"] = "auto-generated"
        hand_over(client, sender, settings["notify_email"], mail)
    except Refused as exc:
        raise MailError(f"Serwer nie przyjął powiadomienia: {exc}") from exc
    except Unknown:
        log.warning("It is not known if a notification was sent")
    finally:
        _leave(client)


# --- What may be sent now ---


def next_automatic(conn, settings) -> datetime | None:
    """When the next first mail or follow-up may leave. None means now."""
    mode, limit = settings["mode"], settings["daily_limit"]
    if mode == "test":
        return None
    rows = conn.execute(
        """SELECT m.id, m.at FROM messages m JOIN conversations c ON c.id = m.conversation_id
        WHERE c.mode = %s AND m.direction = 'out' AND m.kind <> 'manual'
        AND m.state IN ('sending', 'sent', 'uncertain') AND m.at > now() - interval '1 day'
        ORDER BY m.at DESC, m.id DESC LIMIT %s""",
        (mode, limit),
    ).fetchall()
    times = []
    if len(rows) >= limit:
        times.append(rows[-1]["at"] + timedelta(days=1))
    if rows and mode == "live":
        # Spread over the whole day, a little unevenly.
        pause = timedelta(days=1) / limit * random.Random(rows[0]["id"]).uniform(0.8, 1.2)
        times.append(rows[0]["at"] + pause)
    later = max(times, default=None)
    return later if later and later > datetime.now(UTC) else None


def obstacle(settings, account) -> str | None:
    """Why nothing can be sent in this mode until the user does something."""
    if settings["mode"] == "test":
        return None
    if account is None:
        return "Podłącz skrzynkę w Ustawieniach."
    if not settings["footer"].strip():
        return "Uzupełnij stopkę w Ustawieniach. Każda wiadomość musi ją zawierać."
    return None


QUEUE = f"""SELECT * FROM (SELECT m.*, c.email, c.mode, c.product_id, c.creator_id,
        c.state AS conversation_state, p.name AS channel, coalesce(e.score, 0) AS score,
        {outreach.UNSENT} AS first
    FROM messages m JOIN conversations c ON c.id = m.conversation_id
    JOIN creators p ON p.id = c.creator_id
    LEFT JOIN evaluations e ON e.creator_id = c.creator_id AND e.product_id = c.product_id
    WHERE m.state = 'queued' AND c.state <> 'closed' AND c.mode = %s) q
    ORDER BY CASE WHEN first THEN 2 WHEN kind = 'reminder' THEN 1 ELSE 0 END, score DESC, id"""


def pick(conn) -> dict | None:
    """The message to send now, after all the rules were checked. Locks the sending."""
    conversations.lock(conn)
    settings = conn.execute("SELECT * FROM settings").fetchone()
    now = datetime.now(UTC)
    if (
        settings["paused"]
        or (settings["hold_until"] and settings["hold_until"] > now)
        or obstacle(settings, mailbox.saved(conn))
    ):
        return None
    wait = next_automatic(conn, settings)
    for row in conn.execute(QUEUE, (settings["mode"],)).fetchall():
        if row["due"] > now or (wait and (row["first"] or row["kind"] == "reminder")):
            continue
        if settings["mode"] == "trial" and row["email"] not in settings["trial_emails"]:
            continue
        if outreach.blocked(conn, row["email"]) and row["mode"] != "test":
            conversations.close(conn, row["conversation_id"], "ended")
            continue
        if row["first"]:
            if not _renew(conn, row):
                continue
        elif row["conversation_state"] != "active":
            continue
        elif row["kind"] in CHECKS or row["kind"] == "reminder":
            # Without the check nobody knows if the creator has answered.
            ask = CHECKS.get(row["kind"], lambda *_: "Nie sprawdzono skrzynki")
            conversation = conversations.load(conn, row["conversation_id"])
            if reason := ask(conn, conversation, row):
                conn.execute(
                    """UPDATE messages SET due = now() + interval '2 minutes', error = %s
                    WHERE id = %s AND state = 'queued'""",
                    (reason, row["id"]),
                )
                continue
        return row
    return None


def _renew(conn, row) -> bool:
    """Make the first mail from the current data. False when it cannot be sent now."""
    verdict, email = outreach.target(conn, row["product_id"], row["creator_id"])
    if verdict == "waiting":
        return False
    if email != row["email"]:
        conversations.close(conn, row["conversation_id"], "withdrawn")
        return False
    first = outreach.first_mail(conn, row["product_id"], row["channel"])
    missing = first[1]["missing"] if first else ["oferta"]
    if first and not first[1]["subject"]:
        missing = ["temat maila"]
    if missing:
        text = f"Uzupełnij w produkcie: {', '.join(missing)}. Wiadomość wyjdzie sama."
        if row["conversation_state"] != "decision":
            conversations.need(conn, row["conversation_id"], text)
        return False
    offer_id, mail = first
    footer = conn.execute("SELECT footer FROM settings").fetchone()["footer"].strip()
    row |= {
        "offer_id": offer_id,
        "step": f"offer:{offer_id}",
        "subject": mail["subject"],
        "body": mail["text"],
        "footer": footer,
    }
    conversations.activate(conn, row["conversation_id"])
    conn.execute(
        "UPDATE conversations SET subject = %s WHERE id = %s",
        (mail["subject"], row["conversation_id"]),
    )
    return True


def claim(conn, sender: str) -> dict | None:
    """Mark the next message as being sent. The caller commits before sending it."""
    row = pick(conn)
    if not row:
        return None
    thread = [
        r["message_id"]
        for r in conn.execute(
            """SELECT message_id FROM messages WHERE conversation_id = %s AND id <> %s
            AND message_id IS NOT NULL AND kind NOT IN ('auto', 'bounce')
            AND state IN ('sent', 'received', 'uncertain') ORDER BY at, id""",
            (row["conversation_id"], row["id"]),
        )
    ]
    changed = conn.execute(
        """UPDATE messages SET state = 'sending', at = now(), error = NULL, message_id = %s,
            in_reply_to = %s, from_email = %s, offer_id = %s, step = %s, subject = %s, body = %s,
            footer = %s WHERE id = %s AND state = 'queued' RETURNING *""",
        (
            # Repeated by the user: the same ID lets the recipient's server drop a copy.
            row["message_id"] or make_msgid(domain=sender.split("@")[1]),
            thread[-1] if thread else "",
            sender,
            *(row[k] for k in ("offer_id", "step", "subject", "body", "footer", "id")),
        ),
    ).fetchone()
    return changed and row | changed | {"thread": thread}


def permit(conn, message):
    """The last look at the settings, right before the mail server. Raises Withheld."""
    settings = conn.execute("SELECT mode, paused, trial_emails FROM settings").fetchone()
    state = conversations.load(conn, message["conversation_id"])["state"]
    if settings["paused"] or settings["mode"] != message["mode"] or state == "closed":
        raise Withheld
    if message["mode"] == "trial" and message["email"] not in settings["trial_emails"]:
        raise Withheld
    if message["mode"] != "test" and outreach.blocked(conn, message["email"]):
        raise Withheld
    # The user may have rejected the creator a moment ago.
    if message["first"]:
        _, email = outreach.target(conn, message["product_id"], message["creator_id"])
        if email != message["email"]:
            raise Withheld


# --- Sending ---


def deliver(client, account, message):
    name, sender = _from(message["mode"], account)
    try:
        mail = _write(name, sender, message["email"], message["subject"], message["body"])
    except ValueError as exc:
        raise Refused("refused", f"Nie da się utworzyć wiadomości: {exc}") from exc
    mail["Message-ID"] = message["message_id"]
    if message["thread"]:
        mail["In-Reply-To"] = message["thread"][-1]
        mail["References"] = " ".join(message["thread"])
    with transaction() as conn:
        permit(conn, message)
    hand_over(client, sender, message["email"], mail)


def _return(conn, message, error=None, pause=timedelta(0)):
    """Certainly not sent, so it may wait for another try."""
    conn.execute(
        """UPDATE messages m SET due = now() + %s, at = NULL, error = %s,
            state = CASE WHEN c.state = 'closed' THEN 'cancelled' ELSE 'queued' END
        FROM conversations c WHERE c.id = m.conversation_id AND m.id = %s""",
        (pause, error, message["id"]),
    )


def _fail(conn, message, error):
    conn.execute(
        "UPDATE messages SET state = 'failed', at = NULL, error = %s WHERE id = %s",
        (error, message["id"]),
    )


def pause(conn, reason: str):
    conn.execute("UPDATE settings SET paused = true, pause_reason = %s", (reason,))


def settle(conn, message, problem: Exception | None):
    """Save how the attempt ended."""
    if problem is None:
        conn.execute(
            "UPDATE messages SET state = 'sent', at = now(), error = NULL WHERE id = %s",
            (message["id"],),
        )
        conn.execute(
            "UPDATE conversations SET changed = now() WHERE id = %s", (message["conversation_id"],)
        )
        conn.execute("UPDATE settings SET failures = 0, hold_until = NULL")
        if message["mode"] != "test":
            conn.execute("UPDATE mail_account SET problem = NULL WHERE problem IS NOT NULL")
        return
    if isinstance(problem, Withheld):
        _return(conn, message)
        return
    text = str(problem)
    if isinstance(problem, Unknown):
        mark_uncertain(conn, message)
    elif problem.kind == "sender":
        _return(conn, message, text)
        pause(conn, f"Serwer poczty nie pozwala teraz wysyłać z Twojej skrzynki: {text}")
        return
    elif problem.kind == "bounced":
        _fail(conn, message, text)
        conversations.block(conn, message["email"], "bounced", mode=message["mode"])
    elif problem.kind == "later" and message["tries"] + 1 < TRIES:
        _return(conn, message, text, timedelta(minutes=15) * 2 ** message["tries"])
        conn.execute("UPDATE messages SET tries = tries + 1 WHERE id = %s", (message["id"],))
    else:
        _fail(conn, message, text)
        conversations.need(
            conn, message["conversation_id"], f"Serwer poczty nie przyjął wiadomości: {text}"
        )
    failures = conn.execute(
        "UPDATE settings SET failures = failures + 1 RETURNING failures"
    ).fetchone()["failures"]
    if failures >= FAILURES:
        pause(conn, f"{failures} wiadomości z rzędu nie udało się wysłać. Ostatni powód: {text}")


def mark_uncertain(conn, message):
    conn.execute(
        "UPDATE messages SET state = 'uncertain', error = %s WHERE id = %s",
        (UNCERTAIN, message["id"]),
    )
    conversations.need(conn, message["conversation_id"], UNCERTAIN)


def one() -> bool:
    """Send one message. Returns whether to look for another."""
    with transaction() as conn:
        found = pick(conn)
        account = mailbox.saved(conn)
    if not found:
        return False
    # Signing in first: a problem with it never leaves a message half sent.
    try:
        client = connect(found["mode"], account)
    except MailError as exc:
        with transaction() as conn:
            conn.execute("UPDATE settings SET hold_until = now() + interval '5 minutes'")
            if found["mode"] != "test":
                conn.execute("UPDATE mail_account SET problem = %s", (str(exc),))
            if exc.auth:  # Repeated wrong passwords could lock the account.
                pause(conn, str(exc))
        return False
    try:
        with transaction() as conn:
            message = claim(conn, _from(found["mode"], account)[1])
        if not message:
            return False
        problem = None
        if message["mode"] != found["mode"]:  # The connection leads somewhere else.
            problem = Withheld()
        else:
            try:
                deliver(client, account, message)
            except (Refused, Unknown, Withheld) as exc:
                problem = exc
        with transaction() as conn:
            settle(conn, message, problem)
    finally:
        _leave(client)
    return True


@task("mail.send", lane="mail")
def run():
    """Send everything that is due."""
    with transaction() as conn:
        # This lane sends one message at a time, so these were interrupted.
        for row in conn.execute("SELECT * FROM messages WHERE state = 'sending'").fetchall():
            mark_uncertain(conn, row)
    for _ in range(BATCH):
        if not one():
            return
    with transaction() as conn:
        conversations.wake(conn)
