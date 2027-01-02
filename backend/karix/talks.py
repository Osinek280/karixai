"""Conversations in the panel: the list, one conversation and what the user decides."""

from typing import Annotated, Literal

from fastapi import APIRouter, Query
from pydantic import AfterValidator, Field

from karix import conversations, outreach, platforms
from karix.db import transaction
from karix.errors import NotFound, UserError
from karix.forms import Model
from karix.products import line
from karix.settings import Email

router = APIRouter(prefix="/api/conversations")

PAGE = 50
Mode = Literal["test", "trial", "live"]
Status = Literal["decision", "queued", "waiting", "closed"]

# A conversation taken back before its first mail is no conversation for the user.
ROWS = f"""SELECT c.*, p.name AS product, r.name AS channel, r.platform, r.external_id, r.avatar,
        CASE WHEN c.state = 'active' THEN
            CASE WHEN {outreach.UNSENT} THEN 'queued' ELSE 'waiting' END
            ELSE c.state END AS status,
        l.direction AS last_direction, l.kind AS last_kind, l.at AS last_at
    FROM conversations c JOIN products p ON p.id = c.product_id
    JOIN creators r ON r.id = c.creator_id
    LEFT JOIN LATERAL (SELECT direction, kind, at FROM messages WHERE conversation_id = c.id
        AND state IN ('sent', 'received', 'uncertain') ORDER BY at DESC, id DESC LIMIT 1) l ON true
    WHERE c.outcome IS DISTINCT FROM 'withdrawn'"""


def describe(row):
    platform = platforms.PLATFORMS.get(row["platform"])  # None for a trial one.
    row["url"] = platform.link(row.pop("external_id")) if platform else None
    return row


@router.get("")
def index(
    mode: Mode | None = None,
    status: Status | None = None,
    product: int | None = None,
    q: str = "",
    page: Annotated[int, Query(ge=1, le=100_000)] = 1,
):
    """Without `mode`, the conversations of the mode that is on now."""
    q = q.replace("\x00", "")  # The database refuses it.
    with transaction() as conn:
        mode = mode or conn.execute("SELECT mode FROM settings").fetchone()["mode"]
        where, values = ["mode = %s"], [mode]
        if product is not None:
            where.append("product_id = %s")
            values.append(product)
        if q.strip():
            where.append("(strpos(lower(channel), %s) > 0 OR strpos(email, %s) > 0)")
            values += [q.strip().lower()] * 2
        source = f"({ROWS}) x WHERE {' AND '.join(where)}"
        counts = {
            r["status"]: r["n"]
            for r in conn.execute(
                f"SELECT status, count(*) AS n FROM {source} GROUP BY status", values
            )
        }
        rows = conn.execute(
            f"""SELECT * FROM {source} AND (%s::text IS NULL OR status = %s)
            ORDER BY status = 'decision' DESC, changed DESC, id DESC LIMIT %s OFFSET %s""",
            [*values, status, status, PAGE, (page - 1) * PAGE],
        ).fetchall()
    return {
        "mode": mode,
        "counts": counts,
        "rows": [describe(row) for row in rows],
        "page_size": PAGE,
    }


@router.get("/{conversation_id}")
def read(conversation_id: int):
    with transaction() as conn:
        row = conn.execute(f"{ROWS} AND c.id = %s", (conversation_id,)).fetchone()
        if not row:
            raise NotFound("Nie ma takiej rozmowy.")
        messages = conn.execute(
            """SELECT m.id, m.direction, m.kind, m.state, m.step, m.offer_id, o.name AS offer,
                m.subject, m.body, m.footer, m.from_email, m.due, m.at, m.error, m.intent,
                m.created, m.doubt, m.quote, m.summary, m.warning
            FROM messages m LEFT JOIN offers o ON o.id = m.offer_id
            WHERE m.conversation_id = %s AND m.state <> 'cancelled'
            ORDER BY coalesce(m.at, 'infinity'), m.id""",
            (conversation_id,),
        ).fetchall()
        if row["state"] != "closed" and not row["last_at"] and messages:
            # It is made again at the moment of sending, so show what would be sent now.
            first = outreach.first_mail(conn, row["product_id"], row["channel"])
            if first and messages[0]["state"] == "queued":
                messages[0] |= {"subject": first[1]["subject"], "body": first[1]["text"]}
    return describe(row) | {"messages": messages}


class Trial(Model):
    product_id: int
    email: Email
    channel: Annotated[str, AfterValidator(line)] = Field(min_length=1, max_length=200)


@router.post("/trial")
def trial(body: Trial):
    with transaction() as conn:
        if not conn.execute(
            "SELECT 1 FROM products WHERE id = %s AND removed IS NULL", (body.product_id,)
        ).fetchone():
            raise NotFound("Nie ma takiego produktu.")
        return {"id": outreach.start_trial(conn, body.product_id, body.email, body.channel)}


@router.post("/{conversation_id}/close")
def close(conversation_id: int):
    with transaction() as conn:
        conversations.load(conn, conversation_id)
        conversations.close(conn, conversation_id, "ended")
    return {"ok": True}


@router.post("/{conversation_id}/block")
def block(conversation_id: int):
    """End the conversation and never write to this address again."""
    with transaction() as conn:
        row = conversations.load(conn, conversation_id)
        conversations.block(conn, row["email"], "manual", mode=row["mode"])
    return {"ok": True}


def _message(conn, conversation_id, message_id, state):
    row = conn.execute(
        """SELECT * FROM messages WHERE id = %s AND conversation_id = %s AND state = %s
        FOR UPDATE""",
        (message_id, conversation_id, state),
    ).fetchone()
    if not row:
        raise UserError("Ta wiadomość ma już inny stan. Odśwież stronę.", 409)
    return row


def _again(conn, row):
    if conversations.load(conn, row["conversation_id"])["state"] == "closed":
        raise UserError("Ta rozmowa jest zakończona.", 409)
    if (
        row["step"]
        and conn.execute(
            """SELECT 1 FROM messages WHERE conversation_id = %s AND step = %s AND id <> %s
        AND state NOT IN ('cancelled', 'failed')""",
            (row["conversation_id"], row["step"], row["id"]),
        ).fetchone()
    ):
        raise UserError("Taka sama wiadomość jest już w tej rozmowie.", 409)
    conn.execute(
        """UPDATE messages SET state = 'queued', at = NULL, error = NULL, tries = 0, due = now()
        WHERE id = %s""",
        (row["id"],),
    )
    conversations.activate(conn, row["conversation_id"])
    conversations.wake(conn)


class Resolve(Model):
    sent: bool


@router.post("/{conversation_id}/messages/{message_id}/resolve")
def resolve(conversation_id: int, message_id: int, body: Resolve):
    """The user checked whether a message that was cut off has left."""
    with transaction() as conn:
        row = _message(conn, conversation_id, message_id, "uncertain")
        if body.sent:
            conn.execute(
                "UPDATE messages SET state = 'sent', error = NULL WHERE id = %s", (row["id"],)
            )
            conversations.activate(conn, conversation_id)
        else:
            _again(conn, row)
    return {"ok": True}


@router.post("/{conversation_id}/messages/{message_id}/retry")
def retry(conversation_id: int, message_id: int):
    """Send a message that the server had refused once more."""
    with transaction() as conn:
        _again(conn, _message(conn, conversation_id, message_id, "failed"))
    return {"ok": True}
