import pytest
from fakes import KEY, ai_answer

from karix.mail import compose


def product(**changes):
    return {
        "name": "Ogródek 3000",
        "platform": "PC",
        "description": "Spokojna gra o ogrodzie.",
        "url": "example.com/gra",
        "trailer": "",
        "subject": "{produkt} i {kanał}",
        "criteria": [
            {"kind": "topic", "required": True, "text": "Ogrodnictwo"},
            {"kind": "language", "required": True, "languages": ["pl"]},
            {"kind": "activity", "required": True, "days": 30},
            {"kind": "subscribers", "required": False, "minimum": 1000},
        ],
        "offers": [
            {"name": "Pierwsza", "body": "Cześć {kanał}!\n\n{opis}\n{strona}"},
            {"name": "Druga", "body": "Więcej: {Produkt}"},
        ],
    } | changes


def test_product_is_saved_whole(api):
    made = api.post("/api/products", json=product()).json()
    assert made["url"] == "https://example.com/gra"
    assert made["missing"] == [] and made["version"] == 1
    assert [c["kind"] for c in made["criteria"]] == ["topic", "language", "activity", "subscribers"]
    assert api.get("/api/products").json() == [made]
    assert api.get(f"/api/products/{made['id']}").json() == made
    api.delete(f"/api/products/{made['id']}")
    assert api.get("/api/products").json() == []
    assert api.get(f"/api/products/{made['id']}").status_code == 404


def test_offers_keep_their_identity_when_moved_and_edited(api):
    made = api.post("/api/products", json=product()).json()
    first, second = made["offers"]
    offers = [
        {"id": second["id"], "name": "Druga", "body": "Nowa treść"},
        {"id": first["id"], "name": "Pierwsza", "body": "B"},
        {"id": first["id"], "name": "Kopia", "body": "C"},
        {"id": 999, "name": "Obca", "body": "D"},
    ]
    path = f"/api/products/{made['id']}"
    saved = api.put(path, json=product(offers=offers)).json()
    assert [o["id"] for o in saved["offers"]][:2] == [second["id"], first["id"]]
    assert len({o["id"] for o in saved["offers"]} - {999}) == 4
    assert saved["version"] == 1  # An offer does not change who fits.
    saved = api.put(path, json=product(offers=offers[1:2], description="Inny")).json()
    assert [o["id"] for o in saved["offers"]] == [first["id"]]
    assert saved["version"] == 2


def test_unfinished_product_can_be_saved_and_says_what_is_missing(api):
    made = api.post("/api/products", json={"name": "Szkic"}).json()
    assert len(made["missing"]) == 4
    made = api.post(
        "/api/products", json=product(offers=[{"name": "A", "body": "{zwiastun}"}])
    ).json()
    assert made["missing"] == ["zwiastun"]


@pytest.mark.parametrize(
    ("changes", "text"),
    [
        ({"name": " "}, "nazwę"),
        ({"url": "nie strona"}, "adres"),
        ({"url": "javascript:alert(1)"}, "adres"),
        ({"subject": "{kanal}"}, "Nieznane pole"),
        ({"offers": [{"name": "A", "body": "{cena}"}]}, "Nieznane pole"),
        ({"offers": [{"name": "A", "body": ""}]}, "nazwę i treść"),
        ({"criteria": [{"kind": "topic"}]}, "Opisz"),
        ({"criteria": [{"kind": "language"}]}, "język"),
        ({"criteria": [{"kind": "activity"}]}, "dni"),
        ({"criteria": [{"kind": "subscribers", "minimum": 5, "maximum": 1}]}, "większa"),
        ({"criteria": [{"kind": "activity", "days": 1}, {"kind": "activity", "days": 2}]}, "jedn"),
    ],
)
def test_mistakes_are_explained(api, changes, text):
    answer = api.post("/api/products", json=product(**changes))
    assert answer.status_code == 422
    assert text in " ".join(answer.json()["fields"].values())


def test_preview_is_the_mail_with_the_footer(api):
    api.put("/api/settings/footer", json={"footer": "Ada\nexample.com"})
    draft = {k: v for k, v in product().items() if k not in ("criteria", "offers")}
    shown = api.post(
        "/api/products/preview", json=draft | {"body": "Hej {kanał} {zwiastun}"}
    ).json()
    assert shown["subject"] == "Ogródek 3000 i Przykładowy kanał"
    assert shown["text"] == "Hej Przykładowy kanał {zwiastun}\n\nAda\nexample.com"
    assert shown["missing"] == ["zwiastun"] and shown["footer"] is True


def test_values_are_not_treated_as_templates():
    data = compose.values(product(), "{opis}\nBcc: x")
    assert compose.fill("Do { KANAŁ }", data) == ("Do {opis} Bcc: x", set())


def test_suggested_requirements_are_filtered(api, openai):
    empty = {"text": "", "languages": [], "days": None, "minimum": None, "maximum": None}
    openai.answer = lambda *_: (
        200,
        ai_answer(
            {
                "criteria": [
                    empty | {"kind": "topic", "required": True, "text": "Ogrody"},
                    empty | {"kind": "language", "required": True, "languages": ["pl"]},
                    empty | {"kind": "language", "required": True, "languages": ["en"]},
                    empty | {"kind": "activity", "required": True},
                ]
            }
        ),
    )
    about = {"name": "A", "description": "Gra"}
    assert api.post("/api/products/suggest", json=about).status_code == 502  # No key yet.
    api.put("/api/settings/keys/openai", json={"key": KEY})
    got = api.post("/api/products/suggest", json=about).json()
    assert [(c["kind"], c["languages"]) for c in got] == [("topic", []), ("language", ["pl"])]
    assert api.post("/api/products/suggest", json={"name": "A"}).status_code == 422


def test_second_tab_cannot_undo_the_first(api):
    made = api.post("/api/products", json=product()).json()
    path = f"/api/products/{made['id']}"
    first = api.put(path, json=product(tag=made["tag"], name="Pierwsza karta"))
    assert first.status_code == 200 and first.json()["tag"] != made["tag"]
    assert api.put(path, json=product(tag=made["tag"], name="Druga")).status_code == 409
    assert api.put(path, json=product(tag=first.json()["tag"], name="Druga")).status_code == 200
