"""Invented examples of how addresses are written on channels.

The rule: an address that could be wrong or somebody else's is never certain.
"""

import pytest

from karix.emails import find, gather

CERTAIN = [
    ("Kontakt: ada@example.com", "ada@example.com"),
    ("ada@example.com", "ada@example.com"),
    ("Napisz na Ada.Nowak+yt@Example.COM.", "ada.nowak+yt@example.com"),
    ("✉️ada@example.com✉️", "ada@example.com"),
    ("<ada@example.com>, dzięki!", "ada@example.com"),
    ("(ada@example.co.uk)", "ada@example.co.uk"),
    ("mailto:ada@example.com?subject=Hej", "ada@example.com"),
    ("e-mail:ada@example.pl|instagram: @ada", "ada@example.pl"),
    ("- ada@example-studio.gg", "ada@example-studio.gg"),
    ("kontakt\u200b@example.com", "kontakt@example.com"),
    ("ada＠example.com", "ada@example.com"),
    ("biuro@sub.example.com\nWięcej", "biuro@sub.example.com"),
    ("Współpraca/reklama: ada_99@example.com", "ada_99@example.com"),
]
DOUBTFUL = [
    ("ada@example.comInstagram: ada", "ada@example.com"),
    ("ada@example.cominstagram", "ada@example.com"),
    ("ada@example.com.Zapraszam", "ada@example.com"),
    ("ada@example.plZapraszam", "ada@example.pl"),
    ("ada@example.comŻycie", "ada@example.com"),
    ("łada@example.com", "ada@example.com"),
    ("ada(at)example.com", "ada@example.com"),
    ("ada [at] example [dot] com", "ada@example.com"),
    ("ada (małpa) example (kropka) com", "ada@example.com"),
    ("ada @ example.com", "ada@example.com"),
    ("Emailada@example.com", "emailada@example.com"),
    ("...da@example.com", "da@example.com"),
    ("ada@example.nieznane", "ada@example.nieznane"),
    ("ada@example.com/sklep", "ada@example.com"),
    ("Muzyka: band@example.com", "band@example.com"),
    ("Montaż i miniatury\nola@example.com", "ola@example.com"),
    ("Donate PayPal: ada@example.com", "ada@example.com"),
    ("Personal email: ada@example.com", "ada@example.com"),
    ("Mail dla widzów: ada@example.com", "ada@example.com"),
    ("usuń_to_ada@example.com", None),
    ("adaUSUN@example.com", "adausun@example.com"),
    ("adaNOSPAM@example.com", "adanospam@example.com"),
]
NOTHING = [
    "@ada",
    "https://www.tiktok.com/@ada.example",
    "Notes by @ada.app, Instagram @ada.games",
    "https://user@example.com/plik",
    "@ada@social.example.com",
    "grafika logo@2x.png",
    "noreply@example.com",
    "no-reply@example.com",
    "ada@example",
    "ada..nowak@example.com",
    "cena 5@ sztuka.",
    "look at example.com now",
    "",
]


@pytest.mark.parametrize(("text", "email"), CERTAIN)
def test_certain(text, email):
    assert [(f.email, f.doubt) for f in find(text)] == [(email, "")]


@pytest.mark.parametrize(("text", "email"), DOUBTFUL)
def test_doubtful(text, email):
    found = find(text)
    assert all(f.doubt for f in found)
    if email:
        assert [f.email for f in found] == [email]


@pytest.mark.parametrize("text", NOTHING)
def test_nothing(text):
    assert find(text) == []


def test_several_addresses_and_their_purpose():
    found = find("Widzowie: fani@example.com\nWspółpraca: biznes@example.com")
    assert [(f.email, f.business) for f in found] == [
        ("fani@example.com", False),
        ("biznes@example.com", True),
    ]


def video(text):
    return {"title": "Film", "description": text}


def test_address_from_a_single_video_is_doubtful():
    contacts = gather("", [video("Kontakt: sponsor@example.com"), video(""), video("")])
    assert [(c["email"], c["certain"]) for c in contacts] == [("sponsor@example.com", False)]
    contacts = gather("", [video("Kontakt: ada@example.com"), video("Kontakt: ada@example.com")])
    assert contacts[0]["certain"] is True
    contacts = gather("ada@example.com", [video("Muzyka: ada@example.com")])
    assert contacts[0]["certain"] is True


def test_business_address_comes_first():
    contacts = gather("fani@example.com\nreklama: biznes@example.com", [])
    assert [c["email"] for c in contacts] == ["biznes@example.com", "fani@example.com"]
