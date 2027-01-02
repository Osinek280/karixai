"""Telling the user about something important, in the panel and by mail.

Such a mail goes only to the address from the settings, never to a creator.
"""

from fastapi import APIRouter

from karix.db import transaction
from karix.mail import send
from karix.mail.account import MailError
from karix.queue import enqueue, task

router = APIRouter(prefix="/api/notices")


def accepted(conn, conversation, message_id):
    """A creator agreed to an offer."""
    about = conn.execute(
        """SELECT cr.name AS channel, p.name AS product, m.body, m.from_email FROM creators cr,
        products p, messages m WHERE cr.id = %s AND p.id = %s AND m.id = %s""",
        (conversation["creator_id"], conversation["product_id"], message_id),
    ).fetchone()
    test = "[Test] " if conversation["mode"] == "test" else ""
    title = f"{test}{about['channel']} zgadza się na ofertę: {about['product']}"
    body = (
        f"Automat zakończył tę rozmowę. Teraz odpisz twórcy ze swojej poczty: {about['from_email']}."
        f"\n\nOdpowiedź twórcy:\n\n{about['body'][:3000]}"
    )
    row = conn.execute(
        "INSERT INTO notices(conversation_id, title, body) VALUES (%s, %s, %s) RETURNING id",
        (conversation["id"], title, body),
    ).fetchone()
    enqueue(conn, "notify.mail", {"notice_id": row["id"]}, key=f"notice:{row['id']}", priority=10)


@task("notify.mail", lane="mail")
def deliver(notice_id: int):
    with transaction() as conn:
        notice = conn.execute(
            "SELECT * FROM notices WHERE id = %s AND mail IN ('waiting', 'sending') FOR UPDATE",
            (notice_id,),
        ).fetchone()
        if not notice:
            return
        if notice["mail"] == "sending":
            # Interrupted by a restart. It is in the panel anyway, so better once than twice.
            _mark(conn, notice_id, "failed", "Wysyłanie zostało przerwane.")
            return
        if not conn.execute("SELECT notify_email FROM settings").fetchone()["notify_email"]:
            _mark(conn, notice_id, "none")
            return
        _mark(conn, notice_id, "sending")
    try:
        send.to_user(notice["title"], notice["body"])
    except MailError as exc:  # Certainly not sent, so the queue tries again.
        with transaction() as conn:
            _mark(conn, notice_id, "waiting", str(exc))
        raise
    with transaction() as conn:
        _mark(conn, notice_id, "sent")


def _mark(conn, notice_id, state, error=None):
    conn.execute(
        "UPDATE notices SET mail = %s, error = %s WHERE id = %s", (state, error, notice_id)
    )


@router.get("")
def index():
    """The newest first. The ones not seen yet are always there."""
    with transaction() as conn:
        return conn.execute(
            """SELECT id, conversation_id, title, body, created, seen, mail, error FROM notices
            WHERE seen IS NULL OR created > now() - interval '30 days'
            ORDER BY seen IS NOT NULL, id DESC LIMIT 100"""
        ).fetchall()


@router.post("/{notice_id}/seen")
def seen(notice_id: int):
    with transaction() as conn:
        conn.execute("UPDATE notices SET seen = coalesce(seen, now()) WHERE id = %s", (notice_id,))
    return {"ok": True}
