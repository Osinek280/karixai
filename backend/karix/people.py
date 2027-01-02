"""What the panel shows about creators, and the decisions of the user about them."""

from typing import Annotated, Literal

from fastapi import APIRouter, Query

from karix import creators, evaluate, outreach, platforms
from karix.db import transaction
from karix.errors import NotFound
from karix.forms import Model
from karix.settings import Email

router = APIRouter(prefix="/api")

PAGE = 50
Id = Annotated[int | None, Query(ge=1, lt=2**63)]

# A creator that fits can still wait for the user: when the only address is doubtful.
ROWS = f"""SELECT e.id, e.product_id, e.search_id, p.name AS product, e.verdict, e.decision, e.results,
        e.summary, e.score, e.updated, c.id AS creator_id, c.platform, c.external_id, c.name,
        c.handle, c.avatar, c.subscribers, c.latest, c.gone OR c.expired AS gone, a.contact,
        CASE WHEN e.verdict = 'waiting' AND e.decision IS NULL THEN 'waiting'
            WHEN coalesce(e.decision, e.verdict) = 'match' AND a.contact = 'doubtful' THEN 'review'
            ELSE coalesce(e.decision, e.verdict) END AS status
    FROM evaluations e JOIN creators c ON c.id = e.creator_id
    JOIN products p ON p.id = e.product_id AND p.removed IS NULL
    CROSS JOIN LATERAL (SELECT CASE
        WHEN bool_or({creators.USABLE}) THEN 'certain'
        WHEN bool_or(accepted IS NULL) THEN 'doubtful'
        ELSE 'none' END AS contact FROM contacts WHERE creator_id = c.id) a"""


def details(conn, row):
    row["url"] = platforms.PLATFORMS[row["platform"]].link(row["external_id"])
    row["contacts"] = [
        {k: c[k] for k in ("id", "email", "business", "certain", "reason", "source", "accepted")}
        | {"usable": c["usable"]}
        for c in creators.contacts(conn, row["creator_id"])
    ]
    return row


@router.get("/evaluations")
def index(
    product: Id = None,
    search: Id = None,
    status: Literal["match", "review", "no_match", "waiting"] | None = None,
    q: str = "",
    page: Annotated[int, Query(ge=1, le=100_000)] = 1,
):
    q = q.replace("\x00", "")
    where, values = ["true"], []
    for column, value in (("e.product_id", product), ("e.search_id", search)):
        if value is not None:
            where.append(f"{column} = %s")
            values.append(value)
    if q.strip():
        where.append("(c.name ILIKE %s OR c.handle ILIKE %s)")
        pattern = (
            "%" + q.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        )
        values += [pattern, pattern]
    source = f"({ROWS} WHERE {' AND '.join(where)}) x"
    with transaction() as conn:
        counts = {
            r["status"]: r["n"]
            for r in conn.execute(
                f"SELECT status, count(*) AS n FROM {source} GROUP BY status", values
            )
        }
        rows = conn.execute(
            f"""SELECT * FROM {source} WHERE %s::text IS NULL OR status = %s
            ORDER BY array_position(ARRAY['match', 'review', 'waiting', 'no_match'], status),
                contact = 'none', score DESC, updated DESC, id DESC LIMIT %s OFFSET %s""",
            [*values, status, status, PAGE, (page - 1) * PAGE],
        ).fetchall()
        rows = [details(conn, row) for row in rows]
    return {"counts": counts, "rows": rows, "page_size": PAGE}


def one(conn, evaluation_id):
    row = conn.execute(f"{ROWS} WHERE e.id = %s", (evaluation_id,)).fetchone()
    if not row:
        raise NotFound("Nie ma takiego twórcy.")
    return details(conn, row)


@router.get("/evaluations/{evaluation_id}")
def read(evaluation_id: int):
    with transaction() as conn:
        return one(conn, evaluation_id)


class Decision(Model):
    decision: Literal["match", "no_match"] | None


@router.put("/evaluations/{evaluation_id}/decision")
def decide(evaluation_id: int, body: Decision):
    with transaction() as conn:
        conn.execute(
            "UPDATE evaluations SET decision = %s, updated = now() WHERE id = %s",
            (body.decision, evaluation_id),
        )
        outreach.consider(conn, evaluation_id)
        return one(conn, evaluation_id)


@router.post("/evaluations/{evaluation_id}/again")
def again(evaluation_id: int):
    with transaction() as conn:
        one(conn, evaluation_id)
        conn.execute(
            "UPDATE evaluations SET verdict = 'waiting', asked = NULL, answer = NULL WHERE id = %s",
            (evaluation_id,),
        )
        evaluate.request(conn, evaluation_id, priority=5)
        return one(conn, evaluation_id)


class NewContact(Model):
    email: Email


@router.post("/creators/{creator_id}/contacts")
def add_contact(creator_id: int, body: NewContact):
    with transaction() as conn:
        if not conn.execute("SELECT 1 FROM creators WHERE id = %s", (creator_id,)).fetchone():
            raise NotFound("Nie ma takiego twórcy.")
        conn.execute(
            """INSERT INTO contacts(creator_id, email, business, certain, source, accepted)
            VALUES (%s, %s, true, true, 'wpisany ręcznie', true)
            ON CONFLICT(creator_id, email) DO UPDATE SET accepted = true""",
            (creator_id, body.email),
        )
        outreach.consider_creator(conn, creator_id)
    return {"ok": True}


class Accept(Model):
    accepted: bool


@router.put("/contacts/{contact_id}")
def decide_contact(contact_id: int, body: Accept):
    with transaction() as conn:
        row = conn.execute(
            "UPDATE contacts SET accepted = %s WHERE id = %s RETURNING creator_id",
            (body.accepted, contact_id),
        ).fetchone()
        if not row:
            raise NotFound("Nie ma takiego adresu.")
        outreach.consider_creator(conn, row["creator_id"])
    return {"ok": True}
