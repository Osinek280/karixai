"""Does a creator meet the requirements of a product?

Numbers and dates are compared first, for free. The AI judges the rest, and only
for the creators that are still in the game.
"""

import hashlib
import json
import re
from datetime import UTC, datetime, timedelta

from psycopg.types.json import Jsonb

from karix import ai, creators, outreach, platforms, products
from karix.db import transaction
from karix.emails import clean
from karix.errors import NotFound
from karix.queue import Later, enqueue, task

MET, NOT_MET, UNKNOWN, SKIPPED = "met", "not_met", "unknown", "skipped"


def label(criterion) -> str:
    kind = criterion["kind"]
    if kind == "language":
        return "Język: " + ", ".join(criterion["languages"])
    if kind == "activity":
        return f"Film w ciągu ostatnich {criterion['days']} dni"
    if kind == "subscribers":
        low, high = criterion["minimum"], criterion["maximum"]
        ends = [f"od {low}" if low is not None else "", f"do {high}" if high is not None else ""]
        return "Subskrypcje " + " ".join(e for e in ends if e)
    return criterion["text"]


def _foreign(videos) -> bool:
    """Do most titles have letters that English does not use?"""
    marked = sum(any(c.isalpha() and not c.isascii() for c in clean(v["title"])) for v in videos)
    return marked * 2 >= len(videos)


def plain(criterion, creator, now) -> tuple[str, str] | None:
    """The status and the reason, or None when the AI has to look."""
    kind = criterion["kind"]
    if kind == "subscribers":
        count = creator["subscribers"]
        if count is None:
            return UNKNOWN, "Kanał ukrywa liczbę subskrypcji"
        low, high = criterion["minimum"], criterion["maximum"]
        good = (low is None or count >= low) and (high is None or count <= high)
        return (MET if good else NOT_MET), f"{count:,} subskrypcji".replace(",", " ")
    if kind == "activity":
        if creator["latest"] is None:
            return NOT_MET, "Kanał nie ma publicznych filmów"
        good = creator["latest"] >= now - timedelta(days=criterion["days"])
        return (MET if good else NOT_MET), f"Ostatni film: {creator['latest']:%d.%m.%Y}"
    if kind == "language":
        spoken = [v["language"] for v in creator["videos"] if v.get("language")]
        # Channels often leave a wrong default, so only an agreement of several videos counts.
        if len(spoken) >= 3 and len(set(spoken)) == 1:
            good = spoken[0] in criterion["languages"]
            if not good and spoken[0] == "en" and _foreign(creator["videos"]):
                return None  # English is the usual wrong setting, and the titles deny it.
            return (MET if good else NOT_MET), f"Język ustawiony w filmach: {spoken[0]}"
    return None


SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["results", "summary"],
    "properties": {
        "results": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["id", "status", "reason", "quote"],
                "properties": {
                    "id": {"type": "integer"},
                    "status": {"type": "string", "enum": [MET, NOT_MET, UNKNOWN]},
                    "reason": {"type": "string"},
                    "quote": {"type": "string"},
                },
            },
        },
        "summary": {"type": "string"},
    },
}
INSTRUCTIONS = """Oceniasz, czy twórca internetowy spełnia wymagania firmy, która chce mu
zaproponować współpracę przy promocji produktu. Dostajesz nazwę i opis kanału oraz tytuły
i opisy najnowszych filmów.

Dla każdego wymagania z listy zwróć jego id oraz:
- status: "met", gdy dane wyraźnie to potwierdzają, "not_met", gdy wyraźnie temu przeczą,
  "unknown", gdy danych jest za mało. Nie zgaduj.
- reason: jedno krótkie zdanie po polsku,
- quote: krótki, ciągły fragment nazwy, tytułu albo opisu, na którym opierasz ocenę, przepisany
  znak w znak i w oryginalnym języku. Przy "met" i "not_met" jest konieczny.
Oceniaj główną treść kanału, a nie pojedynczy film.
Rodzaj treści wynika zwykle z tytułów: nie wymagaj, aby twórca nazwał go wprost. Pierwsze
wrażenia, wyzwania, poradniki i przejścia gry pokazują rozgrywkę, a same zwiastuny,
quizy i wiadomości nie.
Gdy wymaganie mówi, czym kanał nie jest albo czego nie robi, daj "met", jeśli nic w danych nie
wskazuje na coś przeciwnego. Jako quote podaj wtedy fragment typowy dla tego kanału.
Przy języku liczy się ten, w którym twórca zwraca się do widzów. Wskazują na niego zdania
w tytułach i opisach, a nie nazwy własne, hashtagi i pojedyncze słowa:
- zdania konsekwentnie w wymaganym języku i nic, co temu przeczy: "met", także gdy filmy są bez
  komentarza lub mają inną wartość pola "język", bo twórcy często ustawiają je błędnie,
- zdania konsekwentnie w innym języku i żadnego śladu wymaganego: "not_met",
- angielskie zdania, ale kraj, pole "język" filmu albo wtrącenia wskazują na inny język: "unknown",
  bo wielu twórców podpisuje filmy po angielsku, a mówi inaczej.
W summary opisz po polsku w jednym zdaniu, o czym jest kanał."""


def _letters(text: str) -> str:
    return re.sub(r"\W+", " ", clean(text)).casefold().strip()


MIN_QUOTE = 4  # Letters. Anything shorter can be found in every text.


def _quoted(piece: str, source: str) -> bool:
    """Is it in the source, give or take a changed word at the edge of a long quote?"""
    words, padded = piece.split(), f" {source} "
    if f" {piece} " in padded:
        return True
    # Some languages do not separate words with spaces.
    if len(piece) >= 12 and not piece.isascii() and piece in source:
        return True
    enough = max(5, -(-len(words) * 3 // 4))
    return any(
        f" {' '.join(words[start : start + enough])} " in padded
        for start in range(len(words) - enough + 1)
    )


def _question(product, creator, criteria) -> dict:
    return {
        "produkt": {k: product[k] for k in ("name", "platform", "description")},
        "wymagania": [
            {
                "id": number,
                "rodzaj": c["kind"],
                "wymaganie": label(c),
            }
            for number, c in criteria
        ],
        "kanał": {
            "nazwa": creator["name"],
            "opis": creator["description"][:2000],
            "kraj": creator["country"],
            "filmy": [
                {"tytuł": v["title"], "opis": v["description"][:400], "język": v["language"]}
                for v in creator["videos"]
            ],
        },
    }


def _judge(question, answer) -> dict[int, dict]:
    """The AI's results, without those it cannot support with the data."""
    channel = question["kanał"]
    source = _letters(
        " ".join(
            # With the names of the short fields, because the AI quotes them together.
            [channel["nazwa"], channel["opis"], f"kraj {channel['kraj']}"]
            + [f"{v['tytuł']} {v['opis']} język {v['język']}" for v in channel["filmy"]]
        )
    )
    judged = {}
    for item in answer["results"]:
        status, reason, quote = item["status"], item["reason"].strip(), item["quote"].strip()
        pieces = [_letters(p) for p in re.split(r"\.\.\.|…|\n| \| ", quote)]
        pieces = [p for p in pieces if p]
        if len("".join(pieces)) < MIN_QUOTE or not all(_quoted(p, source) for p in pieces):
            quote = ""
            if status != UNKNOWN:
                status = UNKNOWN
                reason = f"Bez potwierdzenia w danych kanału. {reason}"
        judged[item["id"]] = {"status": status, "reason": reason, "quote": quote}
    return judged


def verdict(results) -> tuple[str, int]:
    required = {r["status"] for r in results if r["required"]}
    score = sum(r["status"] == MET for r in results if not r["required"])
    if NOT_MET in required:
        return "no_match", score
    if not required or required - {MET}:
        return "review", score
    return "match", score


def _outdated(creator, product, now) -> bool:
    """A channel must not be rejected for silence when it was last looked at long ago."""
    if creator["gone"] or creator["fetched"] > now - timedelta(days=1):
        return False
    return creator["expired"] or any(
        c["kind"] == "activity" and plain(c, creator, now)[0] == NOT_MET
        for c in product["criteria"]
    )


@task("evaluate", lane="ai")
def evaluate(evaluation_id: int):
    with transaction() as conn:
        row = conn.execute("SELECT * FROM evaluations WHERE id = %s", (evaluation_id,)).fetchone()
        if not row:
            return
        try:
            product = products.load(conn, row["product_id"])
        except NotFound:
            return  # The product was removed in the meantime.
        creator = conn.execute(
            "SELECT * FROM creators WHERE id = %s", (row["creator_id"],)
        ).fetchone()
    now = datetime.now(UTC)
    if _outdated(creator, product, now):
        try:
            creator = creators.fetch_again(creator)
        except platforms.PlatformError as exc:
            raise platforms.later(exc) from exc
    results = {}
    for number, criterion in enumerate(product["criteria"]):
        if found := plain(criterion, creator, now):
            results[number] = {"status": found[0], "reason": found[1], "quote": ""}
    if creator["gone"]:
        gone = {"status": NOT_MET, "reason": "Ten kanał już nie istnieje", "quote": ""}
        results = dict.fromkeys(range(len(product["criteria"])), gone)
    rest = [(n, c) for n, c in enumerate(product["criteria"]) if n not in results]
    out = any(
        results[n]["status"] == NOT_MET and product["criteria"][n]["required"] for n in results
    )
    asked, answer, summary = row["asked"], row["answer"], ""
    if out:
        for number, _ in rest:
            results[number] = {
                "status": SKIPPED,
                "reason": "Nie sprawdzano, bo kanał nie spełnia innego wymagania",
                "quote": "",
            }
    elif rest:
        question = _question(product, creator, rest)
        raw = json.dumps([question, ai.MODEL, INSTRUCTIONS], sort_keys=True).encode()
        digest = hashlib.sha256(raw).hexdigest()
        if digest != asked or not answer:
            try:
                answer, asked = ai.ask("ocena", INSTRUCTIONS, question, SCHEMA), digest
            except ai.AIError as exc:
                if exc.setup or exc.wait:
                    pause = timedelta(minutes=10 if exc.setup else 2)
                    raise Later(datetime.now(UTC) + pause, str(exc)) from exc
                answer, asked = None, None
        judged = _judge(question, answer) if answer else {}
        summary = answer["summary"].strip() if answer else ""
        for number, _ in rest:
            results[number] = judged.get(
                number, {"status": UNKNOWN, "reason": "AI nie dało oceny", "quote": ""}
            )
    final = [
        {"kind": c["kind"], "label": label(c), "required": c["required"]} | results[n]
        for n, c in enumerate(product["criteria"])
    ]
    decided, score = verdict(final)
    with transaction() as conn:
        # The lock makes a change of the requirements wait, or be seen here.
        version = conn.execute(
            "SELECT version FROM products WHERE id = %s FOR SHARE", (product["id"],)
        ).fetchone()["version"]
        if version != product["version"]:
            request(conn, evaluation_id)
            return
        conn.execute(
            """UPDATE evaluations SET verdict = %s, results = %s, summary = %s, score = %s,
                version = %s, asked = %s, answer = %s, updated = now() WHERE id = %s""",
            (
                decided,
                Jsonb(final),
                summary,
                score,
                version,
                asked,
                Jsonb(answer) if answer else None,
                evaluation_id,
            ),
        )
        outreach.consider(conn, evaluation_id)


def request(conn, evaluation_id: int, priority=0):
    enqueue(
        conn,
        "evaluate",
        {"evaluation_id": evaluation_id},
        key=f"evaluate:{evaluation_id}",
        priority=priority,
    )


def start(conn, product_id, creator_id, search_id=None) -> bool:
    """Evaluate a creator for a product, unless it was done before."""
    row = conn.execute(
        """INSERT INTO evaluations(product_id, creator_id, search_id) VALUES (%s, %s, %s)
        ON CONFLICT DO NOTHING RETURNING id""",
        (product_id, creator_id, search_id),
    ).fetchone()
    if row:
        request(conn, row["id"])
    return bool(row)


def restart(conn, product_id):
    """The requirements changed, so every creator is evaluated again."""
    for row in conn.execute(
        "UPDATE evaluations SET verdict = 'waiting' WHERE product_id = %s RETURNING id",
        (product_id,),
    ).fetchall():
        request(conn, row["id"])


def evaluate_known(conn, product_id) -> int:
    """Creators found for other products may fit this one too."""
    rows = conn.execute(
        """SELECT c.id FROM creators c WHERE NOT c.gone AND NOT EXISTS
            (SELECT 1 FROM evaluations e WHERE e.creator_id = c.id AND e.product_id = %s)""",
        (product_id,),
    ).fetchall()
    for row in rows:
        start(conn, product_id, row["id"])
    return len(rows)
