from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter
from pydantic import AfterValidator, Field, model_validator

from karix import ai, creators, evaluate, platforms, products
from karix.db import transaction
from karix.errors import NotFound, UserError
from karix.forms import Model
from karix.people import ROWS
from karix.queue import enqueue, task

router = APIRouter(prefix="/api/searches")

BATCH = 50
MAX_PAGES = 10


def phrases(values: list[str]) -> list[str]:
    """Without repetitions and empty lines."""
    unique = {" ".join(v.split()).casefold(): " ".join(v.split()) for v in reversed(values)}
    return [v for k, v in reversed(unique.items()) if k]


class Search(Model):
    product_id: int
    name: str = Field("", max_length=200)
    phrases: Annotated[
        list[Annotated[str, Field(max_length=200)]], AfterValidator(phrases), Field(max_length=30)
    ]
    wanted: int = Field(100, ge=1, le=5000)
    videos: bool = True
    channels: bool = True

    @model_validator(mode="after")
    def complete(self):
        if not self.phrases:
            raise ValueError("Wpisz co najmniej jedną frazę.")
        if not self.videos and not self.channels:
            raise ValueError("Zaznacz filmy, kanały albo jedno i drugie.")
        return self


LIST = f"""SELECT s.id, s.product_id, s.name, s.wanted, s.by_videos, s.by_channels, s.state, s.created,
    s.finished, p.name AS product,
    coalesce(s.note, (SELECT 'Błąd: ' || error FROM tasks t WHERE t.key = 'search:' || s.id
        AND t.state = 'failed' AND s.state = 'running' LIMIT 1)) AS note,
    (SELECT count(*) FROM candidates c WHERE c.search_id = s.id) AS found,
    (SELECT count(*) FROM candidates c WHERE c.search_id = s.id AND state = 'checked') AS checked,
    (SELECT count(*) FROM candidates c WHERE c.search_id = s.id AND state = 'known') AS known,
    (SELECT count(*) FROM evaluations e WHERE e.search_id = s.id AND verdict = 'waiting') AS waiting,
    (SELECT count(*) FROM ({ROWS}) r WHERE r.search_id = s.id AND r.status = 'match') AS matched
    FROM searches s JOIN products p ON p.id = s.product_id"""


@router.get("")
def index():
    with transaction() as conn:
        return conn.execute(f"{LIST} ORDER BY s.id DESC LIMIT 200").fetchall()


@router.get("/{search_id}")
def read(search_id: int):
    with transaction() as conn:
        row = conn.execute(f"{LIST} WHERE s.id = %s", (search_id,)).fetchone()
        if not row:
            raise NotFound("Nie ma takiego wyszukiwania.")
        row["queries"] = conn.execute(
            """SELECT phrase, source, pages, found FROM search_queries WHERE search_id = %s
            ORDER BY id""",
            (search_id,),
        ).fetchall()
    return row


@router.post("")
def create(body: Search):
    with transaction() as conn:
        product = products.load(conn, body.product_id)
        if product["missing"]:
            raise UserError(
                "Najpierw uzupełnij produkt. Brakuje: " + ", ".join(product["missing"]) + "."
            )
        platforms.key(conn, "youtube")
        row = conn.execute(
            """INSERT INTO searches(product_id, name, wanted, by_videos, by_channels)
            VALUES (%s, %s, %s, %s, %s) RETURNING id""",
            (
                body.product_id,
                body.name or body.phrases[0],
                body.wanted,
                body.videos,
                body.channels,
            ),
        ).fetchone()
        # The phrases take turns, so every one of them is used before the daily limit ends.
        for source, wanted in (("video", body.videos), ("channel", body.channels)):
            for phrase in body.phrases if wanted else ():
                conn.execute(
                    "INSERT INTO search_queries(search_id, phrase, source) VALUES (%s, %s, %s)",
                    (row["id"], phrase, source),
                )
        go_on(conn, row["id"])
    return row


@router.post("/{search_id}/{action}")
def act(search_id: int, action: Literal["pause", "resume", "stop"]):
    change = {
        "pause": "UPDATE searches SET state = 'paused' WHERE id = %s AND state = 'running'",
        "resume": """UPDATE searches SET state = 'running', note = NULL
            WHERE id = %s AND state IN ('running', 'paused')""",
        "stop": """UPDATE searches SET state = 'stopped', note = NULL, finished = now()
            WHERE id = %s AND state IN ('running', 'paused')""",
    }[action]
    with transaction() as conn:
        if not conn.execute(change, (search_id,)).rowcount:
            raise UserError("To wyszukiwanie jest już zakończone.", 409)
        if action == "resume":
            go_on(conn, search_id)
    return {"ok": True}


def go_on(conn, search_id):
    conn.execute("DELETE FROM tasks WHERE key = %s AND state = 'failed'", (f"search:{search_id}",))
    enqueue(conn, "search", {"search_id": search_id}, key=f"search:{search_id}")


@task("search", lane="search")
def step(search_id: int):
    """One small step: a page of results, or a batch of channels. Then the next one."""
    with transaction() as conn:
        search = conn.execute(
            "SELECT * FROM searches WHERE id = %s AND state = 'running'", (search_id,)
        ).fetchone()
        if not search:
            return
        product = products.load(conn, search["product_id"])
    try:
        more = _query(search, product) or _check(search) or _query(search, product, deeper=True)
    except platforms.PlatformError as exc:
        with transaction() as conn:
            conn.execute("UPDATE searches SET note = %s WHERE id = %s", (str(exc), search_id))
        raise platforms.later(exc) from exc
    with transaction() as conn:
        conn.execute("UPDATE searches SET note = NULL WHERE id = %s", (search_id,))
        if more:
            go_on(conn, search_id)
            return
        conn.execute(
            """UPDATE searches SET state = 'done', finished = now()
            WHERE id = %s AND state = 'running'""",
            (search_id,),
        )
        evaluate.evaluate_known(conn, search["product_id"])


def _left(conn, search) -> int:
    checked = conn.execute(
        "SELECT count(*) AS n FROM candidates WHERE search_id = %s AND state = 'checked'",
        (search["id"],),
    ).fetchone()["n"]
    return search["wanted"] - checked


def _query(search, product, deeper=False) -> bool:
    """Ask for one page: first of every phrase, later, if needed, for further ones."""
    with transaction() as conn:
        if _left(conn, search) <= 0:
            return False
        row = conn.execute(
            """SELECT * FROM search_queries WHERE search_id = %s
            AND (pages = 0 OR (%s AND next_page <> '' AND pages < %s))
            ORDER BY pages, id LIMIT 1""",
            (search["id"], deeper, MAX_PAGES),
        ).fetchone()
        if not row:
            return False
        key = platforms.key(conn, search["platform"])
    required = {c["kind"]: c for c in product["criteria"] if c["required"]}
    spoken = required.get("language", {}).get("languages", [])
    days = required.get("activity", {}).get("days")
    ids, next_page = platforms.PLATFORMS[search["platform"]].search(
        key,
        row["phrase"],
        row["source"],
        page=row["next_page"],
        language=spoken[0] if len(spoken) == 1 else None,
        # Older videos lead to channels that would be rejected anyway.
        since=datetime.now(UTC) - timedelta(days=days) if days else None,
    )
    with transaction() as conn:
        for position, external_id in enumerate(ids, row["found"]):
            conn.execute(
                """INSERT INTO candidates(search_id, external_id, position) VALUES (%s, %s, %s)
                ON CONFLICT(search_id, external_id) DO UPDATE SET hits = candidates.hits + 1,
                    position = least(candidates.position, excluded.position)""",
                (search["id"], external_id, position),
            )
        conn.execute(
            """UPDATE search_queries SET pages = pages + 1, next_page = %s, found = found + %s
            WHERE id = %s""",
            (next_page, len(ids), row["id"]),
        )
    return True


def _check(search) -> bool:
    """Fetch the next channels: found more than once, then the best results of every phrase."""
    with transaction() as conn:
        conn.execute(
            """UPDATE candidates c SET state = 'known' FROM creators r, evaluations e
            WHERE c.search_id = %s AND c.state = 'new' AND r.platform = %s
            AND r.external_id = c.external_id AND e.creator_id = r.id AND e.product_id = %s""",
            (search["id"], search["platform"], search["product_id"]),
        )
        rows = conn.execute(
            """SELECT external_id FROM candidates WHERE search_id = %s AND state = 'new'
            ORDER BY hits DESC, position, id LIMIT %s""",
            (search["id"], max(0, min(BATCH, _left(conn, search)))),
        ).fetchall()
        if not rows:
            return False
        key = platforms.key(conn, search["platform"])
    ids = [r["external_id"] for r in rows]
    profiles = platforms.PLATFORMS[search["platform"]].profiles(key, ids)
    with transaction() as conn:
        for profile in profiles:
            creator_id = creators.save(conn, search["platform"], profile)
            evaluate.start(conn, search["product_id"], creator_id, search["id"])
        found = [p["external_id"] for p in profiles]
        conn.execute(
            """UPDATE candidates SET state = CASE WHEN external_id = ANY(%s) THEN 'checked'
            ELSE 'gone' END WHERE search_id = %s AND external_id = ANY(%s)""",
            (found, search["id"], ids),
        )
    return True


SUGGESTION = {
    "type": "object",
    "additionalProperties": False,
    "required": ["phrases"],
    "properties": {"phrases": {"type": "array", "items": {"type": "string"}}},
}
SUGGEST = """Proponujesz frazy do wyszukiwarki YouTube, które pomogą znaleźć twórców do promocji
produktu. Zwróć od 5 do 8 fraz. Każda fraza ma od 2 do 5 słów i jest taka, jaką wpisałby widz
szukający filmów lub kanałów o tematyce z wymagań. Frazy mają się różnić między sobą i nie
zawierać nazwy produktu, bo jeszcze nikt o nim nie nagrywa. Pisz je w języku, którego wymaga
produkt, a gdy jest ich kilka, rozdziel frazy między te języki.
Każda fraza ma wskazywać na ten język: sama nazwa gry i międzynarodowe słowa, np. "survival
multiplayer", znajdują twórców z całego świata. Gdy nie ma w niej zwykłego słowa z tego języka,
dodaj jego nazwę, np. "po polsku". Nie dotyczy to angielskiego.
Szukasz osób, które nagrywają, a nie firm: unikaj fraz, którymi reklamują się producenci,
sklepy lub serwery."""


class Ask(Model):
    product_id: int


@router.post("/suggest")
def suggest(body: Ask):
    with transaction() as conn:
        product = products.load(conn, body.product_id)
    try:
        answer = ai.ask(
            "frazy",
            SUGGEST,
            {
                "produkt": {k: product[k] for k in ("name", "platform", "description")},
                "wymagania": [evaluate.label(c) for c in product["criteria"]],
            },
            SUGGESTION,
        )
    except ai.AIError as exc:
        raise UserError(str(exc), 502) from exc
    return phrases([p[:200] for p in answer["phrases"]])[:10]
