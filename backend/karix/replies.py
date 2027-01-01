"""Answers of creators: which conversation they belong to, what they mean and what follows.

`receive` stores a mail, `recognize` asks the AI about it, `apply` does what the plan says
for that kind of answer. Nothing here sends mail: texts wait as drafts for the user.
"""

import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from psycopg import errors

from karix import ai, conversations, drafts, notify
from karix.db import transaction
from karix.mail.parse import Mail, topic
from karix.queue import Later, enqueue, task

# The user leads these conversations, so an answer is stored but starts nothing.
LED_BY_USER = ("accepted", "taken_over")
# The clock of the mail server can differ from ours, and it only counts whole seconds.
CLOCKS = timedelta(minutes=10)


@dataclass(frozen=True)
class Match:
    conversation_id: int
    # Why it is not certain. The user decides then.
    doubt: str | None = None


def _modes(test):
    return ["test"] if test else ["trial", "live"]


def _by_id(conn, mail: Mail, test=False) -> int | None:
    rows = conn.execute(
        """SELECT m.message_id, m.conversation_id FROM messages m
        JOIN conversations c ON c.id = m.conversation_id
        WHERE m.message_id = ANY(%s) AND c.mode = ANY(%s)""",
        (mail.answers, _modes(test)),
    ).fetchall()
    known = {r["message_id"]: r["conversation_id"] for r in rows}
    return next((known[i] for i in mail.answers if i in known), None)


def _by_address(conn, email, test=False, only_open=False) -> list[dict]:
    """Conversations in which something was really sent to this address. Open ones go first."""
    return conn.execute(
        """SELECT c.* FROM conversations c WHERE c.email = %s AND c.mode = ANY(%s)
        AND (c.state <> 'closed' OR NOT %s)
        AND EXISTS (SELECT 1 FROM messages m WHERE m.conversation_id = c.id
            AND m.direction = 'out' AND m.state IN ('sending', 'sent', 'uncertain'))
        ORDER BY c.state = 'closed', c.id DESC""",
        (email, _modes(test), only_open),
    ).fetchall()


def match(conn, mail: Mail, test=False) -> Match | None:
    """The conversation that a received mail belongs to."""
    if found := _by_id(conn, mail, test):
        return Match(found)
    if mail.kind in ("bounce", "delay"):
        rows = _by_address(conn, mail.failed, test) if mail.failed else []
        return Match(rows[0]["id"]) if rows else None
    rows = _by_address(conn, mail.from_email, test)
    same = [row for row in rows if topic(row["subject"]) == topic(mail.subject)]
    if len(same) > 1 and mail.kind != "auto":
        return Match(same[0]["id"], "Ten twórca ma kilka rozmów z takim samym tematem maila.")
    if same:
        return Match(same[0]["id"])
    if mail.kind == "auto":
        return Match(rows[0]["id"]) if rows else None
    if mail.kind == "bulk":
        return None
    if rows:
        return Match(
            rows[0]["id"],
            "Mail przyszedł z adresu twórcy, ale ma inny temat i nie jest odpowiedzią.",
        )
    same = _by_topic(conn, mail, test)
    if len(same) == 1:
        return Match(same[0], f"Temat się zgadza, ale mail przyszedł z adresu {mail.from_email}.")
    return None


def _by_topic(conn, mail, test=False) -> list[int]:
    return [c["id"] for c in candidates(conn, mail.subject, test)]


def candidates(conn, subject, test=False) -> list[dict]:
    """Conversations with this subject, for an answer that came from an unknown address."""
    wanted = topic(subject)
    if not wanted:
        return []
    rows = conn.execute(
        """SELECT c.id, c.subject, c.email, cr.name AS creator, p.name AS product
        FROM conversations c JOIN creators cr ON cr.id = c.creator_id
        JOIN products p ON p.id = c.product_id WHERE c.mode = ANY(%s)
        AND EXISTS (SELECT 1 FROM messages m WHERE m.conversation_id = c.id
            AND m.direction = 'out' AND m.state IN ('sent', 'uncertain')) ORDER BY cr.name, c.id""",
        (_modes(test),),
    ).fetchall()
    return [r for r in rows if topic(r["subject"]) == wanted]


def _written_by_user(conn, mail: Mail) -> int | None:
    """The conversation in which the user wrote to the creator from their own mail program."""
    found = _by_id(conn, mail)
    if found:
        # Forwarding an answer to someone else is not writing to the creator.
        people = conn.execute(
            """SELECT email FROM conversations WHERE id = %s UNION
            SELECT from_email FROM messages WHERE conversation_id = %s AND direction = 'in'""",
            (found, found),
        ).fetchall()
        return found if {p["email"] for p in people} & set(mail.to) else None
    for address in mail.to:
        if rows := _by_address(conn, address, only_open=True):
            return rows[0]["id"]
    return None


def concerns(conn, mail: Mail, own: str, sent: bool) -> bool:
    """Whether a mail is worth downloading, judged by its headers."""
    known = conn.execute(
        """SELECT state FROM messages WHERE message_id = %(id)s
        UNION ALL SELECT 'stray' FROM strays WHERE message_id = %(id)s""",
        {"id": mail.message_id},
    ).fetchone()
    if known:
        return known["state"] in ("sending", "uncertain")
    if sent or mail.from_email == own:
        return _written_by_user(conn, mail) is not None
    if mail.kind == "bounce":  # Which mail came back is written only inside.
        return True
    return match(conn, mail) is not None or (mail.kind == "reply" and bool(_by_topic(conn, mail)))


def receive(conn, mail: Mail, at: datetime, own: str = "", sent=False, test=False):
    """Store a mail and change its conversation. Safe to repeat for the same mail."""
    conversations.lock(conn)
    _confirm_sent(conn, [mail.message_id])
    if conn.execute(
        """SELECT 1 FROM messages WHERE message_id = %(id)s
        UNION ALL SELECT 1 FROM strays WHERE message_id = %(id)s""",
        {"id": mail.message_id},
    ).fetchone():
        return
    if not test and (sent or mail.from_email == own):
        _take_over(conn, mail, at)
        return
    found = match(conn, mail, test)
    if not found:
        # The same subject was sent to many creators, so the user says whose answer it is.
        if mail.kind == "reply" and _by_topic(conn, mail, test):
            conn.execute(
                """INSERT INTO strays(message_id, from_email, from_name, subject, body, at)
                VALUES (%s, %s, %s, %s, %s, %s)""",
                (
                    mail.message_id,
                    mail.from_email,
                    mail.from_name,
                    mail.subject,
                    mail.text or mail.full,
                    at,
                ),
            )
        return
    row = conversations.load(conn, found.conversation_id)
    if found.doubt and _older(conn, row["id"], at):
        return  # An old mail that only now was seen for the first time.
    if mail.kind in ("bounce", "delay"):
        _returned(conn, row, mail, at)
        return
    if mail.kind == "auto":
        _store(conn, row["id"], mail, at, "auto")
        return
    # An answer proves that the mail it answers has arrived.
    _confirm_sent(conn, mail.answers)
    body = mail.text or mail.full or _nothing(mail)
    stored = _store(conn, row["id"], mail, at, "reply", body=body, doubt=found.doubt)
    if found.doubt:
        _ask_if_it_belongs(conn, row, found.doubt)
    else:
        answered(conn, stored)


def unreadable(conn, mail: Mail):
    """An answer came, but it cannot be read. The user has to look into the mailbox."""
    conversations.lock(conn)
    if found := match(conn, mail):
        conversations.need(
            conn,
            found.conversation_id,
            "Przyszedł mail od twórcy, którego aplikacja nie umie odczytać. Otwórz go w swojej poczcie.",
        )


def _nothing(mail):
    names = ", ".join(mail.attachments)
    return f"(Mail bez tekstu. Załączniki: {names})" if names else "(Mail bez tekstu)"


def _older(conn, conversation_id, at):
    first = conn.execute(
        "SELECT min(at) AS at FROM messages WHERE conversation_id = %s AND direction = 'out'",
        (conversation_id,),
    ).fetchone()["at"]
    return first is not None and at < first - CLOCKS


def _confirm_sent(conn, message_ids):
    """A mail seen in the mailbox, or answered, did leave, also when sending was interrupted."""
    for row in conn.execute(
        """UPDATE messages SET state = 'sent', error = NULL
        WHERE message_id = ANY(%s) AND state = 'uncertain' RETURNING conversation_id""",
        (message_ids,),
    ).fetchall():
        conversations.activate(conn, row["conversation_id"])
        settle(conn, row["conversation_id"])


def _store(conn, conversation_id, mail, at, kind, *, body=None, doubt=None, direction="in"):
    answered_at = conn.execute(
        "SELECT max(at) AS at FROM messages WHERE message_id = ANY(%s) AND conversation_id = %s",
        (mail.answers, conversation_id),
    ).fetchone()["at"]
    if answered_at and answered_at > at:  # An answer is never older than what it answers.
        at = answered_at
    row = conn.execute(
        """INSERT INTO messages(conversation_id, direction, kind, state, subject, body, message_id,
            in_reply_to, from_email, at, doubt)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING *""",
        (
            conversation_id,
            direction,
            kind,
            "sent" if direction == "out" else "received",
            mail.subject,
            body or mail.text or mail.full or _nothing(mail),
            mail.message_id,
            mail.answers[0] if mail.answers else "",
            mail.from_email,
            at,
            doubt,
        ),
    ).fetchone()
    conn.execute("UPDATE conversations SET changed = now() WHERE id = %s", (conversation_id,))
    return row


def _take_over(conn, mail, at):
    found = _written_by_user(conn, mail)
    if not found or _older(conn, found, at):
        return
    words = " ".join((mail.text or mail.full).split())
    for row in conn.execute(
        """SELECT body FROM messages WHERE conversation_id = %s AND direction = 'out'
        AND state IN ('sending', 'sent', 'uncertain')""",
        (found,),
    ):
        # Some servers give a mail a new id, so a copy of our own mail looks like a new one.
        if " ".join(row["body"].split()) in (words, " ".join(mail.full.split())):
            return
    _store(conn, found, mail, at, "manual", direction="out")
    conversations.close(conn, found, "taken_over")


def _returned(conn, row, mail, at):
    """A mail that did not arrive."""
    if mail.failed and mail.failed != row["email"]:
        return  # It went to someone else, e.g. a copy sent by the user.
    _store(
        conn, row["id"], mail, at, "auto" if mail.kind == "delay" else "bounce", body=mail.reason
    )
    if mail.kind == "delay":
        return
    if mail.status.startswith("5.7"):
        # The address exists. The server of the creator does not want mail from this mailbox.
        conversations.need(
            conn,
            row["id"],
            "Serwer twórcy odrzucił mail, np. jako niechciany. Adres może być dobry, więc zdecyduj, co dalej.",
        )
        return
    conversations.close(conn, row["id"], "bounced")
    conversations.block(conn, row["email"], "bounced", mode=row["mode"])


def _product(conn, row):
    return conn.execute("SELECT * FROM products WHERE id = %s", (row["product_id"],)).fetchone()


def _blocked(conn, email):
    found = conn.execute("SELECT reason FROM blocked WHERE email = %s", (email,)).fetchone()
    return found["reason"] if found else None


def answered(conn, message):
    """A certain answer: nothing prepared earlier may leave, and the answer gets recognized."""
    row = conversations.load(conn, message["conversation_id"])
    conversations.cancel(conn, row["id"])
    if row["mode"] != "test" and (reason := _blocked(conn, row["email"])):
        if reason != "bounced" or message["from_email"] != row["email"]:
            return
        # The address answers, so it does work.
        conn.execute("DELETE FROM blocked WHERE email = %s", (row["email"],))
    if row["state"] == "closed" and row["outcome"] not in LED_BY_USER:
        _reopen(conn, row)
    else:
        conversations.activate(conn, row["id"])
    _schedule(conn, row["id"])


def _schedule(conn, conversation_id):
    enqueue(
        conn,
        "replies.recognize",
        {"conversation_id": conversation_id},
        key=f"recognize:{conversation_id}",
        priority=5,
    )


def _reopen(conn, row):
    try:
        with conn.transaction():
            conn.execute(
                """UPDATE conversations SET state = 'active', outcome = NULL, closed = NULL,
                    need = NULL, changed = now() WHERE id = %s AND state = 'closed'""",
                (row["id"],),
            )
    except errors.UniqueViolation:
        # The address is in a conversation about another product by now. That one waits.
        other = conn.execute(
            "SELECT id FROM conversations WHERE email = %s AND mode = %s AND state <> 'closed'",
            (row["email"], row["mode"]),
        ).fetchone()
        conversations.need(
            conn,
            other["id"],
            f"Twórca odpisał w zakończonej rozmowie o produkcie {_product(conn, row)['name']}. "
            "Przeczytaj tamtą odpowiedź i zdecyduj, co dalej.",
        )


def _ask_if_it_belongs(conn, row, doubt):
    if row["state"] == "closed" and row["outcome"] not in LED_BY_USER:
        if row["mode"] != "test" and _blocked(conn, row["email"]):
            return
        _reopen(conn, row)
    conversations.need(conn, row["id"], f"{doubt} Zdecyduj, czy należy do tej rozmowy.")


def settle(conn, conversation_id):
    """Say again what an open conversation waits for, judging by its messages."""
    row = conn.execute(
        "SELECT state FROM conversations WHERE id = %s", (conversation_id,)
    ).fetchone()
    if row["state"] == "closed":
        return
    messages = conn.execute(
        "SELECT * FROM messages WHERE conversation_id = %s ORDER BY id", (conversation_id,)
    ).fetchall()
    if doubtful := [m for m in messages if m["doubt"]]:
        text = f"{doubtful[-1]['doubt']} Zdecyduj, czy należy do tej rozmowy."
    elif any(m["state"] == "draft" for m in messages):
        text = "Szkic odpowiedzi czeka na zatwierdzenie."
    elif lost := [m for m in messages if m["state"] == "uncertain"]:
        text = lost[-1]["error"] or "Nie wiadomo, czy ostatni mail wyszedł."
    else:
        last = next((m for m in reversed(messages) if _counts(m)), None)
        text = NEEDS.get(last["intent"]) if last and last["kind"] == "reply" else None
    if text:
        conversations.need(conn, conversation_id, text)
    else:
        conversations.activate(conn, conversation_id)


def _counts(message):
    return message["kind"] == "reply" or (
        message["direction"] == "out" and message["state"] not in ("cancelled", "failed", "draft")
    )


NEEDS = {
    "question": "Twórca o coś pyta. Szkic odpowiedzi powstaje.",
    "own_price": "Twórca proponuje własne warunki. Zdecyduj, co odpisać.",
    "unclear": "Nie wiadomo, co twórca miał na myśli. Przeczytaj odpowiedź i zdecyduj.",
}

INTENTS = ("accept", "decline", "question", "own_price", "opt_out", "unclear")
SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["intent", "certain", "quote", "summary"],
    "properties": {
        "intent": {"type": "string", "enum": [*INTENTS, "automatic"]},
        "certain": {"type": "boolean"},
        "quote": {"type": "string"},
        "summary": {"type": "string"},
    },
}
INSTRUCTIONS = """Firma zaproponowała twórcy internetowemu promocję produktu. Rozpoznaj, co twórca
odpowiedział. Pole „rozmowa” to wcześniejsze wiadomości od najstarszej, a „odpowiedź” to nowe
słowa twórcy, które oceniasz. Gdy składa się z kilku wiadomości, liczy się ostateczne stanowisko.
Odpowiedź może być w dowolnym języku. Rodzaje (intent):
- accept: zgadza się na ostatnio przedstawioną ofertę bez zmiany jej warunków. Zgoda połączona
  z pytaniem o szczegóły organizacyjne to nadal accept.
- decline: odrzuca ofertę i nie podaje własnych warunków.
- question: pyta o coś i jeszcze się nie zgodził ani nie odmówił. Także pytanie, czy jakiś warunek
  może być inny, np. „czy film może być krótszy?”, dopóki nie uzależnia od tego zgody.
- own_price: podaje własną stawkę lub warunki albo zgadza się pod warunkiem ich zmiany, także gdy
  pisze, że oferta jest za niska, i mówi, ile chce.
- opt_out: prosi, żeby więcej do niego nie pisać, usunąć jego adres lub dane. Ma pierwszeństwo.
- automatic: to automatyczna odpowiedź, np. o urlopie albo o przyjęciu zgłoszenia.
- unclear: wszystko inne, także sama uprzejmość, zainteresowanie bez zgody („brzmi ciekawie”),
  odesłanie do kogoś innego, ironia lub sprzeczne stanowiska.
certain: false, gdy rozsądna osoba mogłaby zrozumieć odpowiedź inaczej.
quote: dosłowny fragment odpowiedzi, na którym opierasz ocenę, bez żadnych zmian.
summary: jedno krótkie zdanie po polsku o tym, co napisał twórca."""

# A short message that says only this. It must work also without the AI.
STOP = re.compile(
    r"\W*(?:(?:proszę|prosze|please)\W+)?(?:stop|unsubscribe(?: me)?|wypisz(?: mnie)?|wypisuję się"
    r"|nie pisz(?:cie)?(?: do mnie)?(?: więcej)?|usuń(?:cie)? (?:mnie|mój adres)(?: z listy| z bazy)?"
    r"|remove me(?: from (?:your|the) list)?|(?:do not|don't|stop) (?:contact(?:ing)?|email(?:ing)?)"
    r" me(?: again)?)(?:\W+(?:proszę|dziękuję|dzięki|please|thanks|thank you))?\W*",
    re.IGNORECASE,
)


def _plain(text):
    return " ".join(re.sub(r"[^\w\s]", " ", text.casefold()).split())


def _unread(conn, conversation_id):
    return conn.execute(
        """SELECT * FROM messages WHERE conversation_id = %s AND direction = 'in'
        AND kind = 'reply' AND intent IS NULL AND doubt IS NULL ORDER BY id""",
        (conversation_id,),
    ).fetchall()


def _understand(conn_messages, unread) -> dict:
    text = "\n\n".join(m["body"] for m in unread)
    if STOP.fullmatch(text):
        return {"intent": "opt_out", "quote": text.strip()[:500], "summary": "Prosi, by nie pisać."}
    if not _plain(text) and not re.search(r"[^\s\x00-\x7f]", text):
        return {"intent": "unclear", "quote": "", "summary": "Odpowiedź nie ma treści."}
    try:
        answer = ai.ask(
            "odpowiedz",
            INSTRUCTIONS,
            {"rozmowa": drafts.history(conn_messages), "odpowiedź": text[:8000]},
            SCHEMA,
        )
    except ai.AIError as exc:
        if exc.setup or exc.wait:
            raise
        return {
            "intent": "unclear",
            "quote": "",
            "summary": "AI nie rozpoznało tej odpowiedzi.",
        }
    intent = answer["intent"]
    # The quote has to be there. Otherwise the AI relies on something the creator did not write.
    quoted = _plain(answer["quote"])
    if not answer["certain"] or (
        _plain(text) and (not quoted or f" {quoted} " not in f" {_plain(text)} ")
    ):
        # Losing an offer is cheaper than writing to someone who does not want it.
        intent = "unclear"
    return {"intent": intent, "quote": answer["quote"][:500], "summary": answer["summary"][:500]}


@task("replies.recognize", lane="ai")
def recognize(conversation_id: int):
    with transaction() as conn:
        messages = conn.execute(
            "SELECT * FROM messages WHERE conversation_id = %s ORDER BY id", (conversation_id,)
        ).fetchall()
        unread = _unread(conn, conversation_id)
    if not unread:
        return
    new = {m["id"] for m in unread}
    try:
        result = _understand([m for m in messages if m["id"] not in new], unread)
    except ai.AIError as exc:
        _wait_for_ai(conversation_id, unread, exc)
        raise Later(
            datetime.now(UTC) + timedelta(minutes=30 if exc.setup else 2), str(exc)
        ) from exc
    with transaction() as conn:
        conversations.lock(conn)
        if {m["id"] for m in _unread(conn, conversation_id)} != new:
            # Another answer came in the meantime. They are judged together.
            _schedule(conn, conversation_id)
            return
        apply(conn, conversation_id, [m["id"] for m in unread], result)


def _wait_for_ai(conversation_id, unread, problem):
    """After a while, or when only the user can help, the answer is not kept secret."""
    waited = datetime.now(UTC) - unread[0]["created"]
    if not problem.setup and waited < timedelta(minutes=30):
        return
    with transaction() as conn:
        conversations.lock(conn)
        if _unread(conn, conversation_id):
            conversations.need(
                conn, conversation_id, f"Twórca odpisał, ale AI nie może tego ocenić. {problem}"
            )


def apply(conn, conversation_id, message_ids, result):
    """One row of the table in the plan."""
    intent = result["intent"]
    row = conversations.load(conn, conversation_id)
    product = _product(conn, row)
    if intent == "automatic":
        conn.execute(
            """UPDATE messages SET kind = 'auto', quote = %s, summary = %s WHERE id = ANY(%s)""",
            (result["quote"], result["summary"], message_ids),
        )
        settle(conn, conversation_id)
        return
    conn.execute(
        "UPDATE messages SET intent = %s, quote = %s, summary = %s WHERE id = ANY(%s)",
        (intent, result["quote"], result["summary"], message_ids),
    )
    if intent == "opt_out":
        senders = conn.execute(
            "SELECT DISTINCT from_email FROM messages WHERE id = ANY(%s)", (message_ids,)
        ).fetchall()
        conversations.close(conn, conversation_id, "opted_out")
        for email in {row["email"], *(s["from_email"] for s in senders)}:
            conversations.block(conn, email, "opt_out", mode=row["mode"])
        return
    if row["state"] == "closed":
        return
    if intent == "accept":
        conversations.close(conn, conversation_id, "accepted")
        notify.accepted(conn, row, message_ids[-1])
    elif product["removed"]:
        conversations.need(
            conn, conversation_id, "Twórca odpisał, ale produkt jest usunięty. Zdecyduj, co dalej."
        )
    elif intent == "decline":
        offer = drafts.next_offer(conn, row)
        if offer is None:
            conversations.close(conn, conversation_id, "offers_exhausted")
            return
        conversations.need(
            conn, conversation_id, "Twórca odmówił. Powstaje szkic z kolejną ofertą."
        )
        drafts.order(conn, conversation_id, "offer")
    else:
        conversations.need(conn, conversation_id, NEEDS[intent])
        if intent == "question":
            drafts.order(conn, conversation_id, "answer")


def resume(conn):
    """Judge the waiting answers now, e.g. after the key has been added."""
    for row in conn.execute(
        """SELECT DISTINCT conversation_id FROM messages WHERE direction = 'in' AND kind = 'reply'
        AND intent IS NULL AND doubt IS NULL"""
    ).fetchall():
        _schedule(conn, row["conversation_id"])
