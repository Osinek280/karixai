"""The mode and the pace of sending, and the blocked addresses."""

import os
from typing import Literal

from fastapi import APIRouter
from pydantic import Field

from karix import conversations, outreach
from karix.db import transaction
from karix.errors import NotFound, UserError
from karix.forms import Model
from karix.mail import account, send
from karix.settings import Email

router = APIRouter(prefix="/api")


@router.get("/sending")
def read():
    with transaction() as conn:
        settings = conn.execute("SELECT * FROM settings").fetchone()
        mailbox = account.saved(conn)
        counts = conn.execute(
            """SELECT count(*) FILTER (WHERE m.state = 'queued') AS queued,
                count(*) FILTER (WHERE m.state IN ('sending', 'sent', 'uncertain')
                    AND m.kind <> 'manual' AND m.at > now() - interval '1 day') AS sent,
                count(*) FILTER (WHERE m.state = 'uncertain') AS uncertain
            FROM messages m JOIN conversations c ON c.id = m.conversation_id
            WHERE c.mode = %s AND c.state <> 'closed' OR (c.mode = %s AND m.at IS NOT NULL
                AND m.direction = 'out')""",
            (settings["mode"],) * 2,
        ).fetchone()
        problem = send.obstacle(settings, mailbox)
        if not problem and settings["hold_until"] and settings["mode"] == "test":
            problem = "Lokalna skrzynka testowa nie odpowiada."
        elif not problem and settings["hold_until"]:
            row = conn.execute("SELECT problem FROM mail_account").fetchone()
            problem = row and row["problem"]
        return {
            "mode": settings["mode"],
            "paused": settings["paused"],
            "pause_reason": settings["pause_reason"],
            "daily_limit": settings["daily_limit"],
            "trial_emails": settings["trial_emails"],
            "problem": problem,
            "next": send.next_automatic(conn, settings) if counts["queued"] else None,
            "test_inbox": os.environ.get("TEST_INBOX", "http://localhost:8125"),
        } | counts


class Pace(Model):
    daily_limit: int = Field(ge=1, le=500)


@router.put("/sending/limit")
def save_limit(body: Pace):
    with transaction() as conn:
        conn.execute("UPDATE settings SET daily_limit = %s", (body.daily_limit,))
    return {"ok": True}


class TrialEmails(Model):
    emails: list[Email] = Field(max_length=20)


@router.put("/sending/trial-emails")
def save_trial_emails(body: TrialEmails):
    with transaction() as conn:
        conversations.lock(conn)
        conn.execute("UPDATE settings SET trial_emails = %s", (sorted(set(body.emails)),))
        _consider_all(conn)
    return {"ok": True}


def _consider_all(conn):
    for evaluation_id in outreach.without_conversation(conn):
        outreach.consider(conn, evaluation_id)


def _switch(conn, mode) -> int:
    """Turn a mode on. Returns how many people will get mail without any other step.

    A pause stays until the user ends it: its reason, like a restored copy of the
    database, has nothing to do with the mode.
    """
    conversations.lock(conn)
    conn.execute(
        "UPDATE settings SET mode = %s, hold_until = NULL",
        (mode,),
    )
    settings = conn.execute("SELECT * FROM settings").fetchone()
    if problem := send.obstacle(settings, account.saved(conn)):
        raise UserError(problem)
    if mode == "trial" and not settings["trial_emails"]:
        raise UserError("Najpierw podaj adresy, na które wolno wysyłać w trybie próbnym.")
    _consider_all(conn)
    conversations.wake(conn)
    return conn.execute(
        """SELECT count(DISTINCT c.email) AS n FROM messages m
        JOIN conversations c ON c.id = m.conversation_id
        WHERE m.state = 'queued' AND c.mode = %s AND c.state <> 'closed'""",
        (mode,),
    ).fetchone()["n"]


@router.get("/sending/recipients")
def recipients():
    """How many people would get mail after turning real sending on. Changes nothing."""
    with transaction() as conn, conn.transaction(force_rollback=True):
        return {"recipients": _switch(conn, "live")}


class NewMode(Model):
    mode: Literal["test", "trial", "live"]
    # The number that the user saw and confirmed. Needed only for real sending.
    recipients: int | None = None


@router.put("/sending/mode")
def save_mode(body: NewMode):
    with transaction() as conn:
        count = _switch(conn, body.mode)
        if body.mode == "live" and body.recipients != count:
            raise UserError(f"Liczba odbiorców to teraz {count}. Potwierdź ją ponownie.", 409)
    return {"ok": True}


@router.post("/sending/pause")
def pause():
    with transaction() as conn:
        conn.execute("UPDATE settings SET paused = true, pause_reason = NULL")
    return {"ok": True}


@router.post("/sending/resume")
def resume():
    with transaction() as conn:
        conn.execute(
            """UPDATE settings SET paused = false, pause_reason = NULL, failures = 0,
                hold_until = NULL"""
        )
        conversations.wake(conn)
    return {"ok": True}


class NewBlock(Model):
    email: Email


@router.get("/blocked")
def blocked():
    with transaction() as conn:
        return conn.execute("SELECT * FROM blocked ORDER BY created DESC, email").fetchall()


@router.post("/blocked")
def add_block(body: NewBlock):
    with transaction() as conn:
        conversations.lock(conn)
        conversations.block(conn, body.email, "manual")
    return {"ok": True}


@router.delete("/blocked/{email}")
def remove_block(email: str):
    with transaction() as conn:
        if not conn.execute(
            "DELETE FROM blocked WHERE email = %s RETURNING 1", (email,)
        ).fetchone():
            raise NotFound("Tego adresu nie ma na liście.")
    return {"ok": True}
