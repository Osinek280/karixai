"""What happens when a creator stays silent: one reminder for an offer, then the end."""

from datetime import UTC, datetime, timedelta

from karix import ai, conversations, drafts
from karix.db import transaction
from karix.mail import inbox
from karix.mail.send import check
from karix.queue import Later, enqueue, task

SILENCE = timedelta(days=7)
# Open conversations with nothing on the way, nothing to read and a week of silence.
DUE = """SELECT c.*, last.from_email AS sent_from FROM conversations c
    CROSS JOIN LATERAL (SELECT at, from_email FROM messages WHERE conversation_id = c.id
        AND direction = 'out' AND state = 'sent' ORDER BY at DESC, id DESC LIMIT 1) last
    WHERE c.state = 'active' AND last.at <= now() - %s
    AND NOT EXISTS (SELECT 1 FROM messages m WHERE m.conversation_id = c.id
        AND (m.state IN ('draft', 'queued', 'sending', 'uncertain')
            OR (m.kind = 'reply' AND (m.intent IS NULL OR m.doubt IS NOT NULL))))"""


def _due(conn, conversation_id=None):
    return conn.execute(
        f"{DUE} AND (%s::bigint IS NULL OR c.id = %s) ORDER BY last.at",
        (SILENCE, conversation_id, conversation_id),
    ).fetchall()


def _last_offer(conn, conversation_id):
    """The offer that was sent last, and the step that its reminder has."""
    offer = conn.execute(
        """SELECT * FROM messages WHERE conversation_id = %s AND kind = 'offer' AND state = 'sent'
        ORDER BY at DESC, id DESC LIMIT 1""",
        (conversation_id,),
    ).fetchone()
    # The step keeps the number of the offer also after the offer was removed.
    return offer, f"reminder:{offer['step'].split(':')[1]}" if offer else None


def _reminded(conn, conversation_id, step):
    return conn.execute(
        """SELECT 1 FROM messages WHERE conversation_id = %s AND step = %s
        AND state NOT IN ('cancelled', 'failed')""",
        (conversation_id, step),
    ).fetchone()


def soon(conn):
    enqueue(conn, "followups.scan", key="periodic:followups.scan")


@task("followups.scan")
def scan():
    with transaction() as conn:
        rows = _due(conn)
    for row in rows:
        with transaction() as conn:
            _follow_up(conn, row["id"])


def _follow_up(conn, conversation_id):
    conversations.lock(conn)
    if not (rows := _due(conn, conversation_id)):
        return
    row = rows[0]
    if row["mode"] != "test":
        account = conn.execute("SELECT email FROM mail_account").fetchone()
        if account and row["sent_from"] and account["email"] != row["sent_from"]:
            conversations.need(
                conn,
                conversation_id,
                f"Ta rozmowa zaczęła się ze skrzynki {row['sent_from']}, której aplikacja już nie "
                "czyta. Sprawdź, czy twórca tam nie odpisał.",
            )
            return
        if not inbox.fresh(conn):
            return  # The answer may be there, unread. The next scan asks again.
    offer, step = _last_offer(conn, conversation_id)
    if offer is None or _reminded(conn, conversation_id, step):
        conversations.close(conn, conversation_id, "no_reply")
    else:
        enqueue(
            conn,
            "followups.remind",
            {"conversation_id": conversation_id},
            key=f"remind:{conversation_id}",
        )


@task("followups.remind", lane="ai")
def remind(conversation_id: int):
    with transaction() as conn:
        if not _due(conn, conversation_id):
            return
        offer, step = _last_offer(conn, conversation_id)
        channel = conn.execute(
            """SELECT r.name FROM creators r JOIN conversations c ON c.creator_id = r.id
            WHERE c.id = %s""",
            (conversation_id,),
        ).fetchone()["name"]
    try:
        text = drafts.reminder(drafts.unsigned(offer), channel)
    except ai.AIError as exc:
        pause = timedelta(minutes=30 if exc.setup else 5)
        raise Later(datetime.now(UTC) + pause, str(exc)) from exc
    with transaction() as conn:
        conversations.lock(conn)
        # The creator may have answered while the AI was writing.
        if _due(conn, conversation_id) and not _reminded(conn, conversation_id, step):
            conversations.queue(
                conn,
                conversation_id,
                kind="reminder",
                step=step,
                body=text,
                offer_id=offer["offer_id"],
            )


@check("reminder")
def allowed(conn, conversation, message):
    """Asked right before sending: a creator who has answered never gets a reminder."""
    if conversation["mode"] != "test" and not inbox.fresh(conn):
        return "Czeka na odczyt skrzynki, bo twórca mógł już odpisać."
    return None
