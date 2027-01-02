"""What the user decides about the answers of creators, and trying it all out in a test."""

from datetime import UTC, datetime
from email.message import EmailMessage
from email.utils import make_msgid
from typing import Literal

from fastapi import APIRouter
from pydantic import Field

from karix import conversations, drafts, followups, replies
from karix.db import transaction
from karix.errors import NotFound, UserError
from karix.forms import Model
from karix.mail.parse import parse

router = APIRouter(prefix="/api")


class Text(Model):
    body: str = Field(min_length=1, max_length=20_000)


def _open(conn, conversation_id):
    conversations.lock(conn)
    row = conversations.load(conn, conversation_id)
    if row["state"] == "closed":
        raise UserError("Ta rozmowa jest zakończona.", 409)
    return row


def _read_all(conn, conversation_id):
    """The user has dealt with every answer so far, so none waits for the AI."""
    conn.execute(
        """UPDATE messages SET intent = coalesce(intent, 'unclear'), doubt = NULL
        WHERE conversation_id = %s AND kind = 'reply' AND (intent IS NULL OR doubt IS NOT NULL)""",
        (conversation_id,),
    )


@router.post("/conversations/{conversation_id}/drafts/{message_id}/approve")
def approve(conversation_id: int, message_id: int, body: Text):
    with transaction() as conn:
        _open(conn, conversation_id)
        if not conn.execute(
            "SELECT 1 FROM messages WHERE id = %s AND conversation_id = %s AND state = 'draft'",
            (message_id, conversation_id),
        ).fetchone():
            raise UserError("Ten szkic jest już nieaktualny. Odśwież stronę.", 409)
        _read_all(conn, conversation_id)
        conversations.approve(conn, message_id, body.body)
    return {"ok": True}


@router.post("/conversations/{conversation_id}/answer")
def answer(conversation_id: int, body: Text):
    """An answer written by the user from scratch. It replaces a waiting draft."""
    with transaction() as conn:
        _open(conn, conversation_id)
        last = conn.execute(
            """SELECT max(id) AS id FROM messages WHERE conversation_id = %s AND kind = 'reply'""",
            (conversation_id,),
        ).fetchone()["id"]
        if not last:
            raise UserError("Twórca jeszcze nie odpisał, więc nie ma na co odpowiadać.", 409)
        step = f"answer:{last}"
        if conn.execute(
            """SELECT 1 FROM messages WHERE conversation_id = %s AND step = %s
            AND state NOT IN ('draft', 'queued', 'cancelled', 'failed')""",
            (conversation_id, step),
        ).fetchone():
            raise UserError("Ta odpowiedź twórcy ma już Twoją odpowiedź.", 409)
        conversations.cancel(conn, conversation_id)
        _read_all(conn, conversation_id)
        conversations.queue(conn, conversation_id, kind="answer", step=step, body=body.body)
        conversations.activate(conn, conversation_id)
    return {"ok": True}


@router.post("/conversations/{conversation_id}/offer")
def offer(conversation_id: int):
    """Prepare a draft with the next offer, when the user wants it in spite of a doubt."""
    with transaction() as conn:
        row = _open(conn, conversation_id)
        if not drafts.next_offer(conn, row):
            raise UserError("Nie ma już kolejnej oferty w tym produkcie.", 409)
        conversations.cancel(conn, conversation_id)
        _read_all(conn, conversation_id)
        conversations.need(conn, conversation_id, "Powstaje szkic z kolejną ofertą.")
        drafts.order(conn, conversation_id, "offer")
    return {"ok": True}


class Outcome(Model):
    outcome: Literal["accepted", "taken_over", "opted_out"]


@router.post("/conversations/{conversation_id}/outcome")
def outcome(conversation_id: int, body: Outcome):
    """The user read an unclear answer and knows what it means."""
    with transaction() as conn:
        row = _open(conn, conversation_id)
        _read_all(conn, conversation_id)
        conversations.close(conn, conversation_id, body.outcome)
        if body.outcome == "opted_out":
            conversations.block(conn, row["email"], "opt_out", mode=row["mode"])
    return {"ok": True}


def _doubtful(conn, message_id):
    conversations.lock(conn)
    row = conn.execute(
        "SELECT * FROM messages WHERE id = %s AND doubt IS NOT NULL", (message_id,)
    ).fetchone()
    if not row:
        raise NotFound("Ta wiadomość nie czeka już na decyzję. Odśwież stronę.")
    return row


@router.post("/messages/{message_id}/confirm")
def confirm(message_id: int):
    """This mail is an answer in this conversation."""
    with transaction() as conn:
        message = _doubtful(conn, message_id)
        conn.execute("UPDATE messages SET doubt = NULL WHERE id = %s", (message_id,))
        replies.answered(conn, message)
    return {"ok": True}


@router.post("/messages/{message_id}/reject")
def reject(message_id: int):
    """This mail is about something else. The conversation goes on as if it never came."""
    with transaction() as conn:
        message = _doubtful(conn, message_id)
        conn.execute("DELETE FROM messages WHERE id = %s", (message_id,))
        # It can still be an answer in another conversation with the same subject.
        others = {c["id"] for c in replies.candidates(conn, message["subject"])}
        other = bool(others - {message["conversation_id"]})
        conn.execute(
            """INSERT INTO strays(message_id, from_email, subject, body, at, state)
            VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING""",
            (
                message["message_id"],
                message["from_email"],
                message["subject"],
                message["body"] if other else "",
                message["at"],
                "open" if other else "ignored",
            ),
        )
        replies.settle(conn, message["conversation_id"])
    return {"ok": True}


@router.get("/inbox")
def inbox():
    with transaction() as conn:
        mailbox = conn.execute("SELECT email, checked, problem, folders FROM mailbox").fetchone()
        rows = conn.execute("SELECT * FROM strays WHERE state = 'open' ORDER BY at DESC").fetchall()
        for row in rows:
            row["candidates"] = replies.candidates(conn, row["subject"])
    return {"mailbox": mailbox, "strays": rows}


class Assign(Model):
    conversation_id: int


def _stray(conn, stray_id, state):
    conversations.lock(conn)
    row = conn.execute(
        "UPDATE strays SET state = %s WHERE id = %s AND state = 'open' RETURNING *",
        (state, stray_id),
    ).fetchone()
    if not row:
        raise NotFound("Ta wiadomość nie czeka już na decyzję. Odśwież stronę.")
    return row


@router.post("/inbox/{stray_id}/assign")
def assign(stray_id: int, body: Assign):
    with transaction() as conn:
        row = _stray(conn, stray_id, "assigned")
        if body.conversation_id not in {c["id"] for c in replies.candidates(conn, row["subject"])}:
            raise UserError("Ta wiadomość nie pasuje do wybranej rozmowy.")
        message = conn.execute(
            """INSERT INTO messages(conversation_id, direction, kind, state, subject, body,
                message_id, from_email, at)
            VALUES (%s, 'in', 'reply', 'received', %s, %s, %s, %s, %s) RETURNING *""",
            (
                body.conversation_id,
                row["subject"],
                row["body"],
                row["message_id"],
                row["from_email"],
                row["at"],
            ),
        ).fetchone()
        replies.answered(conn, message)
    return {"ok": True}


@router.post("/inbox/{stray_id}/ignore")
def ignore(stray_id: int):
    with transaction() as conn:
        _stray(conn, stray_id, "ignored")
    return {"ok": True}


def _test(conn, conversation_id):
    conversations.lock(conn)
    row = conversations.load(conn, conversation_id)
    if row["mode"] != "test":
        raise UserError("To działa tylko w rozmowach testowych.", 409)
    return row


class Simulated(Model):
    kind: Literal["reply", "auto", "bounce"] = "reply"
    body: str = Field("", max_length=20_000)


@router.post("/conversations/{conversation_id}/simulate")
def simulate(conversation_id: int, body: Simulated):
    """Act as the creator. The mail goes the same way as a real one."""
    with transaction() as conn:
        row = _test(conn, conversation_id)
        sent = conn.execute(
            """SELECT message_id, subject FROM messages WHERE conversation_id = %s
            AND direction = 'out' AND state = 'sent' AND message_id IS NOT NULL
            ORDER BY at DESC, id DESC LIMIT 1""",
            (conversation_id,),
        ).fetchone()
        if not sent:
            raise UserError("Najpierw musi wyjść mail testowy, na który można odpowiedzieć.", 409)
        if body.kind == "reply" and not body.body:
            raise UserError("Wpisz odpowiedź twórcy.")
        mail = EmailMessage()
        mail["Message-ID"] = make_msgid(domain="example.com")
        mail["In-Reply-To"] = mail["References"] = sent["message_id"]
        mail["Subject"] = conversations.reply_subject(row["subject"])
        mail["From"] = row["email"]
        if body.kind == "auto":
            mail["Auto-Submitted"] = "auto-replied"
        if body.kind == "bounce":
            mail.replace_header("From", "mailer-daemon@example.com")
            mail["X-Failed-Recipients"] = row["email"]
        mail.set_content(
            body.body
            or {"auto": "Jestem na urlopie.", "bounce": "550 5.1.1 User unknown"}[body.kind]
        )
        replies.receive(conn, parse(mail.as_bytes()), datetime.now(UTC), test=True)
    return {"ok": True}


@router.post("/conversations/{conversation_id}/skip-week")
def skip_week(conversation_id: int):
    """Act as if 7 days have passed in this test conversation."""
    with transaction() as conn:
        _test(conn, conversation_id)
        conn.execute(
            "UPDATE messages SET at = at - interval '7 days' WHERE conversation_id = %s",
            (conversation_id,),
        )
        followups.soon(conn)
    return {"ok": True}
