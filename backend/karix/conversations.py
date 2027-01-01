"""Conversations and the messages that belong to them.

Everything here works inside of the transaction of the caller. Nothing is sent from
here: a queued message is picked up by karix.mail.send.
"""

from karix import queue as tasks
from karix.db import OUTREACH_LOCK
from karix.errors import NotFound, UserError
from karix.mail import compose

OUTCOME_OF_BLOCK = {"opt_out": "opted_out", "bounced": "bounced", "manual": "ended"}


def lock(conn):
    """Starting, withdrawing and sending never overlap. Held until the transaction ends."""
    conn.execute("SELECT pg_advisory_xact_lock(%s)", (OUTREACH_LOCK,))


def load(conn, conversation_id: int) -> dict:
    row = conn.execute("SELECT * FROM conversations WHERE id = %s", (conversation_id,)).fetchone()
    if not row:
        raise NotFound("Nie ma takiej rozmowy.")
    return row


def wake(conn):
    """Look for messages to send now, without waiting for the next regular check."""
    from karix.mail import send  # noqa: F401 (registers the task, and needs this module)

    tasks.enqueue(conn, "mail.send", key="periodic:mail.send")


def start(conn, *, product_id, creator_id, email, mode, offer_id, mail) -> int | None:
    """A new conversation with the first offer queued. None when the address is busy.

    `mail` comes from compose.offer_mail and is made again right before sending.
    """
    row = conn.execute(
        """INSERT INTO conversations(product_id, creator_id, email, mode, subject)
        VALUES (%s, %s, %s, %s, %s)
        ON CONFLICT(email, mode) WHERE state <> 'closed' DO NOTHING RETURNING id""",
        (product_id, creator_id, email, mode, mail["subject"]),
    ).fetchone()
    if not row:
        return None
    conn.execute(
        """INSERT INTO messages(conversation_id, direction, kind, state, step, offer_id, subject,
            body, due) VALUES (%s, 'out', 'offer', 'queued', %s, %s, %s, %s, now())""",
        (row["id"], f"offer:{offer_id}", offer_id, mail["subject"], mail["text"]),
    )
    wake(conn)
    return row["id"]


def queue(conn, conversation_id, *, kind, step, body, offer_id=None, state="queued") -> int:
    """Add an outgoing message: 'queued' leaves by itself, 'draft' waits for `approve`.

    `body` comes without the footer. A draft stays without it, because the user edits
    it. A second live message with the same `step` raises UniqueViolation.
    """
    assert kind in ("offer", "reminder", "answer") and state in ("queued", "draft") and step
    conversation = load(conn, conversation_id)
    if conversation["state"] == "closed":
        raise UserError("Ta rozmowa jest zakończona.", 409)
    body, footer = signed(conn, body) if state == "queued" else (body.strip(), "")
    row = conn.execute(
        """INSERT INTO messages(conversation_id, direction, kind, state, step, offer_id, subject,
            body, footer, due)
        VALUES (%s, 'out', %s, %s, %s, %s, %s, %s, %s, now()) RETURNING id""",
        (
            conversation_id,
            kind,
            state,
            step,
            offer_id,
            reply_subject(conversation["subject"]),
            body,
            footer,
        ),
    ).fetchone()
    if state == "queued":
        activate(conn, conversation_id)
    wake(conn)
    return row["id"]


def approve(conn, message_id: int, body: str):
    """A draft, with the changes of the user, is sent."""
    if not body.strip():
        raise UserError("Wiadomość nie może być pusta.")
    row = conn.execute(
        """UPDATE messages m SET state = 'queued', body = %s, footer = %s, due = now() FROM conversations c
        WHERE m.id = %s AND m.state = 'draft' AND c.id = m.conversation_id AND c.state <> 'closed'
        RETURNING m.conversation_id""",
        (*signed(conn, body), message_id),
    ).fetchone()
    if not row:
        raise UserError("Ten szkic jest już nieaktualny. Odśwież stronę.", 409)
    activate(conn, row["conversation_id"])
    wake(conn)


def need(conn, conversation_id: int, text: str):
    """The user has to act. `text` says why, in Polish."""
    conn.execute(
        """UPDATE conversations SET state = 'decision', need = %s, changed = now()
        WHERE id = %s AND state <> 'closed'""",
        (text, conversation_id),
    )


def activate(conn, conversation_id: int):
    """The program leads again."""
    conn.execute(
        """UPDATE conversations SET state = 'active', need = NULL, changed = now()
        WHERE id = %s AND state = 'decision'""",
        (conversation_id,),
    )


def cancel(conn, conversation_id: int):
    """Take back everything that has not left yet."""
    conn.execute(
        """UPDATE messages SET state = 'cancelled'
        WHERE conversation_id = %s AND state IN ('draft', 'queued')""",
        (conversation_id,),
    )


def close(conn, conversation_id: int, outcome: str):
    """End a conversation. Nothing more is sent in it."""
    cancel(conn, conversation_id)
    conn.execute(
        """UPDATE conversations SET state = 'closed', outcome = %s, need = NULL, closed = now(),
            changed = now() WHERE id = %s AND state <> 'closed'""",
        (outcome, conversation_id),
    )


def block(conn, email: str, reason: str, mode: str | None = None):
    """Never write to this address again.

    Pass the mode of the conversation that is the reason: what happens in a test says
    nothing about the real creator, so it only closes the test conversation.
    """
    email = email.strip().lower()
    if mode != "test":
        conn.execute(
            "INSERT INTO blocked(email, reason) VALUES (%s, %s) ON CONFLICT DO NOTHING",
            (email, reason),
        )
    for row in conn.execute(
        """SELECT id FROM conversations WHERE email = %s AND state <> 'closed'
        AND (%s::text IS DISTINCT FROM 'test' OR mode = 'test')""",
        (email, mode),
    ).fetchall():
        close(conn, row["id"], OUTCOME_OF_BLOCK[reason])


def reply_subject(subject: str) -> str:
    return subject if subject.lower().startswith("re:") else f"Re: {subject}"


def signed(conn, body: str) -> tuple[str, str]:
    """The text with the footer, and the footer."""
    footer = conn.execute("SELECT footer FROM settings").fetchone()["footer"].strip()
    return compose.with_footer(body, footer), footer
