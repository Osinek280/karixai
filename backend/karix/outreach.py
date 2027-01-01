"""The link between an evaluation and a conversation.

Called inside of the transaction that changed something. Each function decides on
its own whether there is anything to do and can be called any number of times.
"""

from karix import conversations, creators
from karix.db import transaction
from karix.errors import UserError
from karix.mail import compose
from karix.queue import task

# After an agreement the user talks with the creator in person. Mail about another
# product in the middle of that would be embarrassing.
QUIET = "30 days"
# Nothing of the conversation has reached the mail server.
UNSENT = """NOT EXISTS (SELECT 1 FROM messages m WHERE m.conversation_id = c.id
    AND m.state IN ('sending', 'sent', 'uncertain', 'received'))"""


def first_mail(conn, product_id: int, channel: str) -> tuple[int, dict] | None:
    """The first offer and its mail, from the current texts. None without an offer."""
    offer = conn.execute(
        "SELECT * FROM offers WHERE product_id = %s ORDER BY position LIMIT 1", (product_id,)
    ).fetchone()
    if not offer:
        return None
    product = conn.execute("SELECT * FROM products WHERE id = %s", (product_id,)).fetchone()
    footer = conn.execute("SELECT footer FROM settings").fetchone()["footer"]
    return offer["id"], compose.offer_mail(product, offer["body"], channel, footer)


def target(conn, product_id: int, creator_id: int) -> tuple[str, str | None]:
    """What the evaluation says now, and the address to write to if the creator fits."""
    row = conn.execute(
        """SELECT coalesce(e.decision, e.verdict) AS verdict, p.removed, c.gone, c.platform
        FROM creators c JOIN products p ON p.id = %s
        LEFT JOIN evaluations e ON e.creator_id = c.id AND e.product_id = p.id
        WHERE c.id = %s""",
        (product_id, creator_id),
    ).fetchone()
    if row["removed"]:
        return "no_match", None
    if row["platform"] != "trial" and (row["verdict"] != "match" or row["gone"]):
        return ("waiting" if row["verdict"] == "waiting" else "no_match"), None
    for contact in creators.contacts(conn, creator_id):
        email = contact["email"].lower()
        if contact["usable"] and not blocked(conn, email):
            return "match", email
    return "match", None


def blocked(conn, email: str) -> bool:
    return bool(conn.execute("SELECT 1 FROM blocked WHERE email = %s", (email,)).fetchone())


def consider(conn, evaluation_id: int):
    """Start a conversation with a creator that fits, or withdraw one not sent yet."""
    conversations.lock(conn)
    row = conn.execute(
        """SELECT e.product_id, e.creator_id, c.name FROM evaluations e
        JOIN creators c ON c.id = e.creator_id WHERE e.id = %s""",
        (evaluation_id,),
    ).fetchone()
    if not row:
        return
    verdict, email = target(conn, row["product_id"], row["creator_id"])
    if verdict == "waiting":
        return  # Nothing is sent before the answer, see karix.mail.send.
    for old in conn.execute(
        f"""SELECT id, email FROM conversations c WHERE creator_id = %s AND product_id = %s
        AND state <> 'closed' AND {UNSENT}""",
        (row["creator_id"], row["product_id"]),
    ).fetchall():
        if old["email"] != email:
            conversations.close(conn, old["id"], "withdrawn")
    settings = conn.execute("SELECT mode, trial_emails FROM settings").fetchone()
    mode = settings["mode"]
    if not email or (mode == "trial" and email not in settings["trial_emails"]):
        return
    if conn.execute(
        f"""SELECT 1 FROM conversations WHERE mode = %(mode)s
        AND ((product_id = %(product)s AND (creator_id = %(creator)s OR email = %(email)s)
                AND outcome IS DISTINCT FROM 'withdrawn')
            OR (email = %(email)s AND outcome IN ('accepted', 'taken_over')
                AND closed > now() - interval '{QUIET}')) LIMIT 1""",
        {
            "mode": mode,
            "product": row["product_id"],
            "creator": row["creator_id"],
            "email": email,
        },
    ).fetchone():
        return
    if first := first_mail(conn, row["product_id"], row["name"]):
        conversations.start(
            conn,
            product_id=row["product_id"],
            creator_id=row["creator_id"],
            email=email,
            mode=mode,
            offer_id=first[0],
            mail=first[1],
        )


def consider_creator(conn, creator_id: int):
    """The same for all products, after an address was added, accepted or rejected."""
    for row in conn.execute(
        "SELECT id FROM evaluations WHERE creator_id = %s ORDER BY id", (creator_id,)
    ).fetchall():
        consider(conn, row["id"])


def product_removed(conn, product_id: int):
    """Close the conversations of a removed product and cancel what was not sent."""
    conversations.lock(conn)
    for row in conn.execute(
        f"""SELECT id, {UNSENT} AS unsent FROM conversations c
        WHERE product_id = %s AND state <> 'closed'""",
        (product_id,),
    ).fetchall():
        conversations.close(conn, row["id"], "withdrawn" if row["unsent"] else "ended")


def without_conversation(conn) -> list[int]:
    """Evaluations that fit and have no conversation in the current mode, best first."""
    rows = conn.execute(
        """SELECT e.id FROM evaluations e JOIN products p ON p.id = e.product_id
        WHERE coalesce(e.decision, e.verdict) = 'match' AND p.removed IS NULL AND NOT EXISTS
            (SELECT 1 FROM conversations c WHERE c.creator_id = e.creator_id
            AND c.product_id = e.product_id AND c.mode = (SELECT mode FROM settings)
            AND c.outcome IS DISTINCT FROM 'withdrawn')
        ORDER BY e.score DESC, e.id"""
    ).fetchall()
    return [row["id"] for row in rows]


@task("outreach.sweep")
def sweep():
    """An address gets free when another conversation ends, without any other signal."""
    with transaction() as conn:
        ids = without_conversation(conn)
    for evaluation_id in ids:
        with transaction() as conn:
            consider(conn, evaluation_id)


def start_trial(conn, product_id: int, email: str, channel: str) -> int:
    """A conversation with the user's own address, as if it belonged to a creator."""
    conversations.lock(conn)
    settings = conn.execute("SELECT mode, trial_emails FROM settings").fetchone()
    if settings["mode"] == "live":
        raise UserError("Próbną rozmowę można zacząć tylko w trybie testowym lub próbnym.", 409)
    if settings["mode"] == "trial" and email not in settings["trial_emails"]:
        raise UserError("W trybie próbnym najpierw dodaj ten adres do dozwolonych.")
    account = conn.execute("SELECT email FROM mail_account").fetchone()
    if settings["mode"] == "trial" and account and account["email"].lower() == email:
        raise UserError(
            "Z tego adresu aplikacja wysyła maile, więc odpowiedzi z niego uzna za Twoje. "
            "Podaj drugą skrzynkę."
        )
    if blocked(conn, email):
        raise UserError("Ten adres jest zablokowany. Usuń go z zablokowanych.", 409)
    # Marked as gone, so searches and evaluations never see it.
    creator = conn.execute(
        """INSERT INTO creators(platform, external_id, name, gone) VALUES ('trial', %s, %s, true)
        ON CONFLICT(platform, external_id) DO UPDATE SET name = excluded.name RETURNING id""",
        (email, channel),
    ).fetchone()["id"]
    conn.execute(
        """INSERT INTO contacts(creator_id, email, business, certain, source, accepted)
        VALUES (%s, %s, true, true, 'rozmowa próbna', true) ON CONFLICT DO NOTHING""",
        (creator, email),
    )
    first = first_mail(conn, product_id, channel)
    if not first:
        raise UserError("Ten produkt nie ma jeszcze oferty.")
    if first[1]["missing"]:
        raise UserError(f"Uzupełnij w produkcie: {', '.join(first[1]['missing'])}.")
    started = conversations.start(
        conn,
        product_id=product_id,
        creator_id=creator,
        email=email,
        mode=settings["mode"],
        offer_id=first[0],
        mail=first[1],
    )
    if not started:
        raise UserError("Rozmowa z tym adresem już trwa. Najpierw ją zakończ.", 409)
    return started
