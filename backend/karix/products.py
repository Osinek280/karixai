import hashlib
from typing import Annotated, Literal, get_args
from urllib.parse import urlsplit

from fastapi import APIRouter
from pydantic import AfterValidator, Field, model_validator

from karix import ai, outreach
from karix.db import transaction
from karix.errors import NotFound, UserError
from karix.forms import Model
from karix.mail import compose

router = APIRouter(prefix="/api/products")

Kind = Literal["topic", "content", "language", "activity", "subscribers", "other"]
TEXT_KINDS = ("topic", "content", "other")
BIGGEST = 10**10


def link(value: str) -> str:
    if value and "://" not in value:
        value = f"https://{value}"
    try:
        parts = urlsplit(value)
        good = parts.scheme in ("http", "https") and "." in (parts.hostname or "")
    except ValueError:
        good = False
    if value and (not good or any(c.isspace() for c in value)):
        raise ValueError("Wpisz poprawny adres strony, np. https://example.com.")
    return value


def template(value: str) -> str:
    if names := compose.unknown(value):
        known = ", ".join(f"{{{name}}}" for name in compose.VARIABLES)
        raise ValueError(f"Nieznane pole {{{names[0]}}}. Dostępne pola: {known}.")
    return value


def line(value: str) -> str:
    return " ".join(value.split())


Link = Annotated[str, AfterValidator(link), Field(max_length=1000)]


class Criterion(Model):
    kind: Kind
    required: bool = True
    text: str = Field("", max_length=1000)
    languages: list[Annotated[str, Field(pattern="^[a-z]{2,3}$")]] = Field([], max_length=30)
    days: int | None = Field(None, ge=1, le=3650)
    minimum: int | None = Field(None, ge=0, le=BIGGEST)
    maximum: int | None = Field(None, ge=0, le=BIGGEST)

    @model_validator(mode="after")
    def complete(self):
        """Every kind keeps only its own fields and cannot be empty."""
        if self.kind in TEXT_KINDS:
            if not self.text:
                raise ValueError("Opisz to wymaganie.")
        else:
            self.text = ""
        if self.kind != "language":
            self.languages = []
        elif not self.languages:
            raise ValueError("Wybierz co najmniej jeden język.")
        if self.kind != "activity":
            self.days = None
        elif not self.days:
            raise ValueError("Podaj liczbę dni.")
        if self.kind != "subscribers":
            self.minimum = self.maximum = None
        elif self.minimum is None and self.maximum is None:
            raise ValueError("Podaj najmniejszą lub największą liczbę subskrypcji.")
        elif None not in (self.minimum, self.maximum) and self.minimum > self.maximum:
            raise ValueError("Najmniejsza liczba jest większa niż największa.")
        return self


class Offer(Model):
    id: int | None = None
    name: Annotated[str, AfterValidator(line)] = Field(max_length=200)
    body: Annotated[str, AfterValidator(template)] = Field(max_length=20_000)

    @model_validator(mode="after")
    def complete(self):
        if not self.name or not self.body:
            raise ValueError("Oferta musi mieć nazwę i treść.")
        return self


class About(Model):
    name: Annotated[str, AfterValidator(line)] = Field("", max_length=200)
    platform: Annotated[str, AfterValidator(line)] = Field("", max_length=200)
    description: str = Field("", max_length=5000)
    url: Link = ""
    trailer: Link = ""


class Product(About):
    subject: Annotated[str, AfterValidator(template), AfterValidator(line)] = Field(
        "", max_length=300
    )
    tag: str = ""
    criteria: list[Criterion] = Field([], max_length=30)
    offers: list[Offer] = Field([], max_length=30)

    @model_validator(mode="after")
    def consistent(self):
        if not self.name:
            raise ValueError("Wpisz nazwę produktu.")
        for kind in ("language", "activity", "subscribers"):
            if sum(c.kind == kind and c.required for c in self.criteria) > 1:
                raise ValueError(
                    "Język, aktywność i liczba subskrypcji mogą mieć po jednym wymaganiu."
                )
        return self


def load(conn, product_id: int) -> dict:
    product = conn.execute(
        "SELECT * FROM products WHERE id = %s AND removed IS NULL", (product_id,)
    ).fetchone()
    if not product:
        raise NotFound("Nie ma takiego produktu.")
    for name in ("criteria", "offers"):
        product[name] = conn.execute(
            f"SELECT * FROM {name} WHERE product_id = %s ORDER BY position", (product_id,)
        ).fetchall()
    product["missing"] = missing(product)
    # Tells two states of a product apart, so one browser tab cannot undo another.
    product["tag"] = hashlib.sha256(repr(sorted(product.items())).encode()).hexdigest()[:16]
    return product


def missing(product) -> list[str]:
    """What the product still lacks before creators can be looked for."""
    result = []
    if not product["description"]:
        result.append("opis produktu")
    if not any(c["required"] for c in product["criteria"]):
        result.append("co najmniej jedno wymaganie obowiązkowe")
    if not product["offers"]:
        result.append("co najmniej jedna oferta")
    if not product["subject"]:
        result.append("temat maila")
    used = set()
    for text in [product["subject"]] + [o["body"] for o in product["offers"]]:
        used |= compose.fill(text, compose.values(product, "kanał"))[1]
    return result + sorted(name for name in used if name not in result)


@router.get("")
def index():
    with transaction() as conn:
        ids = conn.execute(
            "SELECT id FROM products WHERE removed IS NULL ORDER BY created DESC, id DESC"
        ).fetchall()
        return [load(conn, row["id"]) for row in ids]


@router.get("/{product_id}")
def read(product_id: int):
    with transaction() as conn:
        return load(conn, product_id)


ABOUT = ("name", "platform", "description", "url", "trailer", "subject")
RULES = ("kind", "required", "text", "languages", "days", "minimum", "maximum")


def _write(conn, product_id, body: Product, before):
    for position, criterion in enumerate(body.criteria):
        values = [getattr(criterion, name) for name in RULES]
        conn.execute(
            f"""INSERT INTO criteria(product_id, position, {", ".join(RULES)})
            VALUES (%s, %s, {", ".join(["%s"] * len(RULES))})""",
            [product_id, position, *values],
        )
    known = {offer["id"] for offer in before}
    kept = set()
    for position, offer in enumerate(body.offers):
        if offer.id in known - kept:
            # The same row, because conversations remember which offers were used.
            kept.add(offer.id)
            conn.execute(
                "UPDATE offers SET position = %s, name = %s, body = %s WHERE id = %s",
                (position, offer.name, offer.body, offer.id),
            )
        else:
            conn.execute(
                "INSERT INTO offers(product_id, position, name, body) VALUES (%s, %s, %s, %s)",
                (product_id, position, offer.name, offer.body),
            )
    conn.execute("DELETE FROM offers WHERE id = ANY(%s)", (list(known - kept),))


@router.post("")
def create(body: Product):
    with transaction() as conn:
        row = conn.execute(
            f"INSERT INTO products({', '.join(ABOUT)}) VALUES (%s, %s, %s, %s, %s, %s) RETURNING id",
            [getattr(body, name) for name in ABOUT],
        ).fetchone()
        _write(conn, row["id"], body, [])
        return load(conn, row["id"])


@router.put("/{product_id}")
def update(product_id: int, body: Product):
    from karix import evaluate  # It needs this module too.

    with transaction() as conn:
        conn.execute("SELECT 1 FROM products WHERE id = %s FOR UPDATE", (product_id,))
        old = load(conn, product_id)
        if body.tag and body.tag != old["tag"]:
            raise UserError(
                "Ten produkt zmieniono w międzyczasie w innej karcie. Odśwież stronę.", 409
            )
        rules = [tuple(c[name] for name in RULES) for c in old["criteria"]]
        new_rules = [tuple(getattr(c, name) for name in RULES) for c in body.criteria]
        outdated = rules != new_rules or any(
            old[name] != getattr(body, name) for name in ("name", "platform", "description")
        )
        conn.execute("DELETE FROM criteria WHERE product_id = %s", (product_id,))
        conn.execute(
            f"UPDATE products SET {', '.join(f'{n} = %s' for n in ABOUT)}, version = version + %s "
            "WHERE id = %s",
            [*(getattr(body, name) for name in ABOUT), int(outdated), product_id],
        )
        _write(conn, product_id, body, old["offers"])
        if outdated:
            evaluate.restart(conn, product_id)
        return load(conn, product_id)


@router.delete("/{product_id}")
def remove(product_id: int):
    with transaction() as conn:
        load(conn, product_id)
        conn.execute("UPDATE products SET removed = now() WHERE id = %s", (product_id,))
        conn.execute(
            """UPDATE searches SET state = 'stopped', finished = now()
            WHERE product_id = %s AND state IN ('running', 'paused')""",
            (product_id,),
        )
        outreach.product_removed(conn, product_id)
    return {"ok": True}


class Draft(About):
    subject: str = Field("", max_length=300)
    body: str = Field("", max_length=20_000)
    channel: str = Field("Przykładowy kanał", max_length=200)


@router.post("/preview")
def preview(draft: Draft):
    """The first mail exactly as it would be sent, before the product is saved."""
    with transaction() as conn:
        footer = conn.execute("SELECT footer FROM settings").fetchone()["footer"]
    return compose.offer_mail(draft.model_dump(), draft.body, draft.channel, footer) | {
        "footer": bool(footer.strip())
    }


SUGGESTION = {
    "type": "object",
    "additionalProperties": False,
    "required": ["criteria"],
    "properties": {
        "criteria": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": list(RULES),
                "properties": {
                    "kind": {
                        "type": "string",
                        "enum": list(get_args(Kind)),
                    },
                    "required": {"type": "boolean"},
                    "text": {"type": "string"},
                    "languages": {"type": "array", "items": {"type": "string"}},
                    "days": {"type": ["integer", "null"]},
                    "minimum": {"type": ["integer", "null"]},
                    "maximum": {"type": ["integer", "null"]},
                },
            },
        }
    },
}
SUGGEST = """Pomagasz firmie, która szuka twórców internetowych do promocji produktu.
Zaproponuj od 4 do 7 wymagań wobec twórcy, po polsku. Rodzaje wymagań:
- topic: tematyka kanału (pole text), obowiązkowe,
- content: rodzaj publikowanych treści (pole text),
- language: języki materiałów jako kody ISO 639-1 (pole languages),
- activity: najwięcej dni od ostatniej publikacji (pole days),
- subscribers: liczba subskrypcji (pola minimum i maximum, jedno może być null),
- other: inne istotne kryterium (pole text).
Nieużywane pola: pusty tekst, pusta lista lub null. Rodzaje language, activity i subscribers mogą
wystąpić po jednym razie. Jedno kryterium opisuje jedną rzecz, którą da się sprawdzić na
podstawie nazwy i opisu kanału oraz tytułów i opisów filmów. Obowiązkowe są tylko warunki,
bez których promocja nie ma sensu, a węższe upodobania, np. konkretny tryb gry, są dodatkowe.
Zawsze podaj language i activity. Zawsze dodaj też obowiązkowe wymaganie other, że nie jest to
kanał producenta, sklepu, serwera lub innej firmy, która promuje głównie własny produkt.
Nie podawaj rzeczy oczywistych, np. że twórca ma kanał. Język dobierz do języka opisu produktu, jeśli opis nie
wskazuje innego rynku."""


@router.post("/suggest")
def suggest(body: About):
    if not body.description:
        raise UserError("Najpierw opisz produkt. Na tej podstawie AI dobierze wymagania.")
    try:
        answer = ai.ask(
            "wymagania",
            SUGGEST,
            body.model_dump(include={"name", "platform", "description"}),
            SUGGESTION,
        )
    except ai.AIError as exc:
        raise UserError(str(exc), 502) from exc
    result, seen = [], set()
    for item in answer["criteria"]:
        try:
            criterion = Criterion(**item)
        except ValueError:
            continue  # An incomplete suggestion is worth less than none.
        if criterion.kind in seen and criterion.kind not in TEXT_KINDS:
            continue
        seen.add(criterion.kind)
        result.append(criterion)
    if not result:
        raise UserError("AI nie podało użytecznych wymagań. Spróbuj ponownie.", 502)
    return result
