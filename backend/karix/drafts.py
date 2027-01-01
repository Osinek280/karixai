"""Texts written with the help of the AI, and the checks that keep the offer unchanged."""

import re

from psycopg import errors

from karix import ai, conversations
from karix.db import transaction
from karix.mail import compose
from karix.queue import enqueue, task

LINK = re.compile(r"(?:https?://|www\.)[^\s<>()\"']+", re.IGNORECASE)
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
# A number with the unit that stands right next to it: "500 zł", "$500", "20%".
MONEY = r"zł|zl|pln|eur|euro|usd|gbp|czk|dolar\w*|funt\w*|%|proc\w*|percent|€|\$|£"
NUMBER = re.compile(
    rf"(?:(?P<before>{MONEY})\s*)?(?P<number>\d+(?:[ \u00a0\u202f.,]\d{{3}})*(?:[.,]\d{{1,2}})?)(?!\d)"
    rf"\s*(?P<thousands>tys\w*\.?|k\b)?\s*(?P<after>(?:{MONEY})(?!\w))?",
    re.IGNORECASE,
)
# Digits that belong to a word: "PS5", "x3".
WORD = re.compile(rf"(?!(?:{MONEY})\s*\d)\b[^\W\d_]+\d+\w*", re.IGNORECASE)
SAME_UNIT = {
    "zł": "pln",
    "zl": "pln",
    "€": "eur",
    "euro": "eur",
    "$": "usd",
    "£": "gbp",
    "percent": "%",
}


def facts(text: str, channel: str = "") -> set[tuple]:
    """Links, addresses and numbers with their units, in a form that can be compared.

    The name of the channel may have digits too, and they are not a part of any offer.
    """
    if channel:
        text = re.sub(re.escape(channel), " ", text, flags=re.IGNORECASE)
    found = set()
    for pattern, kind in ((LINK, "link"), (EMAIL, "email")):
        for item in pattern.findall(text):
            found.add((kind, item.rstrip(".,;:!?").rstrip("/").casefold()))
        text = pattern.sub(" ", text)
    for item in WORD.findall(text):
        found.add(("word", item.casefold()))
    text = WORD.sub(" ", text)
    for item in NUMBER.finditer(text):
        digits = re.sub(r"[ \u00a0\u202f]", "", item["number"])
        digits = re.sub(r"[.,](?=\d{3}(?:\D|$))", "", digits).replace(",", ".")
        value = float(digits) * (1000 if item["thousands"] else 1)
        unit = (item["before"] or item["after"] or "").casefold()
        unit = "usd" if unit.startswith("dolar") else "gbp" if unit.startswith("funt") else unit
        unit = "%" if unit.startswith("proc") else unit
        found.add(("number", value, SAME_UNIT.get(unit, unit)))
    return found


def shown(fact) -> str:
    return fact[1] if fact[0] != "number" else f"{fact[1]:g} {fact[2]}".strip()


def unsigned(message) -> str:
    """The text of a sent message without the footer."""
    return message["body"].strip().removesuffix(message["footer"]).strip()


def history(messages) -> list[dict]:
    """The conversation for the AI, without what never left and without machines."""
    return [
        {"kto": "firma" if m["direction"] == "out" else "twórca", "treść": m["body"][:4000]}
        for m in messages
        if m["kind"] not in ("auto", "bounce")
        and m["state"] not in ("draft", "queued", "cancelled", "failed")
        and not m["doubt"]
    ][-12:]


def next_offer(conn, conversation):
    """The first offer, in the current order, that the creator has not got yet."""
    return conn.execute(
        """SELECT o.* FROM offers o WHERE o.product_id = %s AND NOT EXISTS (
            SELECT 1 FROM messages m WHERE m.conversation_id = %s AND m.offer_id = o.id
            AND m.direction = 'out' AND m.state NOT IN ('draft', 'cancelled', 'failed'))
        ORDER BY o.position, o.id LIMIT 1""",
        (conversation["product_id"], conversation["id"]),
    ).fetchone()


def order(conn, conversation_id, what):
    enqueue(
        conn,
        "drafts.write",
        {"conversation_id": conversation_id, "what": what},
        key=f"draft:{conversation_id}",
        priority=5,
    )


INTRO = {
    "type": "object",
    "additionalProperties": False,
    "required": ["text"],
    "properties": {"text": {"type": "string"}},
}
WRITE_INTRO = """Twórca internetowy odmówił przyjęcia oferty promocji produktu. Napisz od jednego do
trzech zdań, które podziękują za odpowiedź, odniosą się do jego słów i naturalnie zapowiedzą inną
propozycję. Propozycja zostanie dołączona pod Twoim tekstem, więc jej nie opisuj. Pisz w języku
odpowiedzi twórcy, uprzejmie i zwyczajnie, bez nacisku. Unikaj form zależnych od płci. Nie podawaj kwot, liczb ani linków,
niczego nie obiecuj i nie dodawaj podpisu. W polu text zwróć sam tekst."""

ANSWER = {
    "type": "object",
    "additionalProperties": False,
    "required": ["text", "missing"],
    "properties": {
        "text": {"type": "string"},
        "missing": {"type": "array", "items": {"type": "string"}},
    },
}
WRITE_ANSWER = """Twórca internetowy zadał pytanie o propozycję promocji produktu. Napisz odpowiedź
w imieniu firmy. Opieraj się wyłącznie na danych produktu, ofercie i wcześniejszej rozmowie.
Nie podawaj żadnych kwot, terminów, linków ani warunków, których tam nie ma. Jeśli na pytanie nie
da się z nich odpowiedzieć, napisz w treści, że firma to potwierdzi, a w polu missing wymień po
polsku, czego brakuje. Gdy oferta odpowiada na pytanie, np. podaje kwotę, trzymaj się jej:
sprostuj inną kwotę podaną przez twórcę i nie sugeruj, że warunki mogą się zmienić. Gdy niczego nie brakuje, missing jest puste. Pisz w języku pytania,
uprzejmie, konkretnie i krótko. Unikaj form zależnych od płci twórcy. Nie dodawaj podpisu ani tematu."""


def _context(conn, conversation_id):
    conversation = conversations.load(conn, conversation_id)
    product = conn.execute(
        "SELECT * FROM products WHERE id = %s", (conversation["product_id"],)
    ).fetchone()
    channel = conn.execute(
        "SELECT name FROM creators WHERE id = %s", (conversation["creator_id"],)
    ).fetchone()["name"]
    messages = conn.execute(
        "SELECT * FROM messages WHERE conversation_id = %s ORDER BY id", (conversation_id,)
    ).fetchall()
    return conversation, product, channel, messages


def _last_reply(messages):
    return max((m["id"] for m in messages if m["kind"] == "reply" and not m["doubt"]), default=0)


@task("drafts.write", lane="ai")
def write(conversation_id: int, what: str):
    """Prepare a draft. It is never sent before the user approves it."""
    with transaction() as conn:
        conversation, product, channel, messages = _context(conn, conversation_id)
        offer = next_offer(conn, conversation) if what == "offer" else None
    last = _last_reply(messages)
    if conversation["state"] != "decision" or any(m["state"] == "draft" for m in messages):
        return
    if what == "offer":
        if offer is None:
            _needs(conversation_id, last, "Nie ma już kolejnej oferty. Zdecyduj, co odpisać.")
            return
        mail = compose.offer_mail(product, offer["body"], channel, "")
        if mail["missing"]:
            _needs(
                conversation_id,
                last,
                f"Nie da się przygotować kolejnej oferty. Brakuje: {', '.join(mail['missing'])}.",
            )
            return
        # The program adds the offer itself, so the AI cannot change it.
        intro = _intro(product, channel, messages)
        body = f"{intro}\n\n{mail['text']}" if intro else mail["text"]
        step, kind, warning = f"offer:{offer['id']}", "offer", ""
        need = "Twórca odmówił. Sprawdź i zatwierdź kolejną ofertę."
    else:
        try:
            body, warning = _answer(product, channel, messages)
        except ai.AIError as exc:
            _needs(
                conversation_id,
                last,
                f"Twórca o coś pyta, a szkic nie powstał. {exc} Odpisz samodzielnie.",
            )
            return
        step, kind = f"answer:{last}", "answer"
        need = "Twórca o coś pyta. Sprawdź i zatwierdź odpowiedź."
    with transaction() as conn:
        conversations.lock(conn)
        now, _, _, current = _context(conn, conversation_id)
        if (
            now["state"] != "decision"
            or _last_reply(current) != last
            or any(m["state"] == "draft" for m in current)
        ):
            return  # The creator wrote again, or the user acted first.
        try:
            with conn.transaction():
                message_id = conversations.queue(
                    conn,
                    conversation_id,
                    kind=kind,
                    step=step,
                    body=body,
                    offer_id=offer["id"] if offer else None,
                    state="draft",
                )
        except errors.UniqueViolation:
            conversations.need(
                conn, conversation_id, "Ta oferta była już wysłana. Zdecyduj, co odpisać."
            )
            return
        conn.execute("UPDATE messages SET warning = %s WHERE id = %s", (warning, message_id))
        conversations.need(conn, conversation_id, need)


def _needs(conversation_id, last, text):
    with transaction() as conn:
        conversations.lock(conn)
        conversation, _, _, messages = _context(conn, conversation_id)
        if conversation["state"] == "decision" and _last_reply(messages) == last:
            conversations.need(conn, conversation_id, text)


def _intro(product, channel, messages) -> str:
    try:
        text = ai.ask(
            "wstep", WRITE_INTRO, {"produkt": product["name"], "rozmowa": history(messages)}, INTRO
        )["text"].strip()
    except ai.AIError:
        return ""  # The offer alone is still a good draft.
    return text if len(text) <= 800 and not facts(text, channel) else ""


def _answer(product, channel, messages) -> tuple[str, str]:
    known = {k: product[k] for k in ("name", "platform", "description", "url", "trailer")}
    answer = ai.ask(
        "odpowiedz_na_pytanie",
        WRITE_ANSWER,
        {"produkt": known, "rozmowa": history(messages)},
        ANSWER,
    )
    text = answer["text"].strip()
    if not text:
        raise ai.AIError("AI zwróciło pusty tekst.")
    warnings = []
    if answer["missing"]:
        warnings.append(f"W danych produktu brakuje: {', '.join(answer['missing'])[:500]}.")
    # Only the words of the company count. The creator could have written any amount.
    source = " ".join([*known.values(), *(m["body"] for m in messages if m["direction"] == "out")])
    invented = facts(text, channel) - facts(source, channel)
    # A name such as "PS5" can come from the question and promises nothing.
    if invented := {f for f in invented if f[0] != "word"}:
        warnings.append(
            "Tego nie ma w ofercie ani w danych produktu: "
            + ", ".join(sorted(shown(f) for f in invented))
            + "."
        )
    return text, " ".join(warnings)


REWRITE = """Twórca internetowy od tygodnia nie odpowiada na ofertę. Napisz ją ponownie jako krótkie
przypomnienie: trochę innym tonem i innymi słowami, w tym samym języku. Wszystkie warunki, kwoty,
liczby, nazwy i linki muszą zostać dokładnie takie same, niczego nie dodawaj i nie pomijaj.
Nie wywieraj nacisku i nie dodawaj podpisu. Unikaj form zależnych od płci twórcy, np. zamiast
„czy jesteś zainteresowana” napisz „czy to dla Ciebie ciekawe”, chyba że oferta już ich używa. W polu text zwróć samą treść."""


def reminder(original: str, channel: str) -> str:
    """The same offer in other words. When the AI changed any fact, the original text.

    Raises AIError when it is worth waiting for the AI.
    """
    try:
        text = ai.ask("ponowienie", REWRITE, {"oferta": original}, INTRO)["text"].strip()
    except ai.AIError as exc:
        if exc.setup or exc.wait:
            raise
        text = ""
    same = (
        facts(text, channel) == facts(original, channel)
        and 0.4 <= len(text) / max(len(original), 1) <= 2
    )
    if same and not re.search(r"\[[^\]]+\]|\{[^}]+\}", text):
        return text
    # Only Polish texts get an introduction: the offer may be written in any language.
    polish = re.search(r"[ąćęłńśźż]", original, re.IGNORECASE)
    opening = (
        "Dzień dobry, wracam do wiadomości sprzed tygodnia. Propozycja jest nadal aktualna.\n\n"
    )
    return (opening if polish else "") + original
