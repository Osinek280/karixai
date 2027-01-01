"""A made-up YouTube and OpenAI for trying the application without any keys.

Started only by compose.demo.yaml. Every channel, address and answer is invented.
"""

import hashlib
import json
import re
import threading
import time
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qsl, urlsplit
from urllib.request import Request, urlopen

NAMES = """Zielona Ola;Pan Grządka;Studio Mech;Kosiarka TV;Ogrodowy Bartek;Leniwa Farma;Klocek po Klocku
Nocny Budowniczy;Ala Buduje;Małe Miasta;Cegła i Kawa;Spokojny Gracz;Rolnik z Bloku;Dom z Pikseli
Kuba Testuje;Indyk Studio;Przetrwalnik;Las i Ekran;Gra Warta Świeczki;Ciche Granie;Wiejski Streamer
Patryk Sadzi;Dziki Ogród;Pogromca Chwastów;Kraftowa Ania;Skrzynka z Grami;Biom Siódmy;Trzy Łopaty
Pixel Babci;Motyka;Gry po Pracy;Kącik Niezależnych;Strategia na Luzie;Wieczorne Budowy;Szklarnia
Kompostownik;Tylko Gameplay;Recenzje Oli;Plac Budowy;Warzywniak;Gramy Wolniej;Chata z Kart
Kubik;Osada;Niedzielny Gracz;Budka z Grami;Hodowca Dyń;Stary Spichlerz""".replace("\n", ";").split(
    ";"
)
TITLES = [
    "Buduję ogród od zera",
    "Ta gra o farmie mnie zaskoczyła",
    "Nowa osada, odcinek {n}",
    "Testuję mało znaną grę",
    "Jak urządzić małe miasto",
    "Spokojny wieczór z grą",
]
TEXTS = {
    "met": "pasuje do tego, co pokazują filmy",
    "not_met": "nie pasuje do tego, co pokazują filmy",
    "unknown": "w danych kanału jest o tym za mało",
}


def channel(number):
    name = NAMES[number]
    slug = re.sub(r"[^a-z]", "", name.lower().translate(str.maketrans("ąćęłńóśźż", "acelnoszz")))
    contact = [
        f"Współpraca: {slug}@example.com",
        f"Współpraca: {slug}@example.com",
        f"Kontakt biznesowy: biuro@{slug}.example.com",
        f"Napisz: {slug} (at) example.com",
        "Nie odpisuję na maile.",
        f"Kontakt: {slug}@example.comInstagram: {slug}",
    ][number % 6]
    return {
        "name": name,
        "slug": slug,
        "description": f"Cześć, tu {name}. Nagrywam spokojne filmy o grach, budowaniu i ogrodach."
        f"\n\n{contact}",
        "subscribers": None if number % 11 == 10 else 400 * (number % 7 + 1) ** 3,
        "days": 200 if number % 8 == 7 else number % 9 + 1,
        "language": "en" if number % 13 == 12 else "pl",
    }


def youtube(path, data):
    if path == "search":
        start = int(data.get("pageToken") or 0)
        digest = hashlib.sha256((data["q"] + data["type"]).encode()).digest()
        order = sorted(range(len(NAMES)), key=lambda n: digest[n % 32] * 7 % 31 + n % 5)
        found = order[start : start + 15]
        answer = {"items": [{"snippet": {"channelId": f"demo{n}"}} for n in found]}
        if start + 15 < len(order):
            answer["nextPageToken"] = str(start + 15)
        return answer
    if path == "channels":
        items = []
        for identity in data["id"].split(","):
            about = channel(int(identity[4:]))
            count = about["subscribers"]
            items.append(
                {
                    "id": identity,
                    "snippet": {
                        "title": about["name"],
                        "customUrl": "@" + about["slug"],
                        "description": about["description"],
                        "country": "PL",
                    },
                    "statistics": {"subscriberCount": str(count)}
                    if count
                    else {"hiddenSubscriberCount": True},
                    "contentDetails": {"relatedPlaylists": {"uploads": identity}},
                }
            )
        return {"items": items}
    if path == "playlistItems":
        number = data["playlistId"][4:]
        return {"items": [{"contentDetails": {"videoId": f"{number}-{n}"}} for n in range(6)]}
    if path == "videos":
        items = []
        for identity in data["id"].split(","):
            number, video = map(int, identity.split("-"))
            about = channel(number)
            when = datetime.now(UTC) - timedelta(days=about["days"] + 4 * video)
            items.append(
                {
                    "id": identity,
                    "snippet": {
                        "title": TITLES[(number + video) % len(TITLES)].format(n=video + 1),
                        "description": "Dzięki za oglądanie!",
                        "publishedAt": when.strftime("%Y-%m-%dT%H:%M:%SZ"),
                        "defaultAudioLanguage": about["language"],
                    },
                }
            )
        return {"items": items}
    return {"items": []}


def criteria(_):
    empty = {"text": "", "languages": [], "days": None, "minimum": None, "maximum": None}
    return {
        "criteria": [
            empty | {"kind": "topic", "required": True, "text": "Gry o budowaniu lub ogrodach"},
            empty | {"kind": "content", "required": False, "text": "Pokazy rozgrywki i recenzje"},
            empty | {"kind": "language", "required": True, "languages": ["pl"]},
            empty | {"kind": "activity", "required": True, "days": 30},
            empty | {"kind": "subscribers", "required": True, "minimum": 1000, "maximum": 100_000},
        ]
    }


def phrases(_):
    return {
        "phrases": [
            "gry o ogrodzie",
            "gry farmerskie po polsku",
            "budowanie miasta gameplay",
            "spokojne gry recenzja",
            "małe gry niezależne",
        ]
    }


def evaluation(data):
    about = data["kanał"]
    seed = sum(map(ord, about["nazwa"]))
    results = []
    for rule in data["wymagania"]:
        status = "met"
        if rule["rodzaj"] != "language":
            status = ["met", "met", "met", "met", "unknown", "met", "not_met"][
                (seed + rule["id"]) % 7
            ]
        quote = about["filmy"][0]["tytuł"] if about["filmy"] else about["nazwa"]
        reason = f"Przykładowa ocena: {TEXTS[status]}."
        results.append({"id": rule["id"], "status": status, "reason": reason, "quote": quote})
    return {"results": results, "summary": "Spokojne filmy o grach, budowaniu i ogrodach."}


def reply(data):
    """The kind of an answer, guessed from a few words."""
    text = data["odpowiedź"]
    rules = [
        ("opt_out", r"nie pisz|usuń|wypisz"),
        ("own_price", r"za mało|moja stawka|\d+ ?(?:zł|eur|usd)"),
        ("decline", r"\bnie\b|odmawiam|rezygnuję"),
        ("question", r"\?"),
        ("accept", r"zgoda|zgadzam|biorę|chętnie|\btak\b|\bok\b"),
    ]
    found = [name for name, words in rules if re.search(words, text, re.IGNORECASE)]
    return {
        "intent": found[0] if found else "unclear",
        "certain": True,
        "quote": text,
        "summary": "Przykładowe streszczenie odpowiedzi.",
    }


def reminder(data):
    return {"text": f"Cześć, przypominam się z moją propozycją.\n\n{data['oferta']}"}


ANSWERS = {
    "wymagania": criteria,
    "frazy": phrases,
    "ocena": evaluation,
    "odpowiedz": reply,
    "wstep": lambda _: {"text": "Dziękuję za odpowiedź. Mam jeszcze inną propozycję."},
    "odpowiedz_na_pytanie": lambda _: {
        "text": "Dziękuję za pytanie. Potwierdzę szczegóły i wrócę z odpowiedzią.",
        "missing": ["przykładowa informacja, o którą pyta twórca"],
    },
    "ponowienie": reminder,
}


def openai(body):
    form = body.get("text", {}).get("format")
    text = "OK"
    if form:
        make = ANSWERS.get(form["name"])
        if not make:
            return 400, {"error": {"message": f"No made-up answer for {form['name']}"}}
        text = json.dumps(make(json.loads(body["input"])), ensure_ascii=False)
    return 200, {
        "status": "completed",
        "output": [{"type": "message", "content": [{"type": "output_text", "text": text}]}],
        "usage": {"input_tokens": 0, "output_tokens": 0},
    }


PRODUCT = {
    "name": "Ogródek 3000",
    "platform": "Steam",
    "description": "Spokojna gra o prowadzeniu miejskiego ogrodu.",
    "url": "https://example.com/ogrodek",
    "subject": "{produkt}: propozycja współpracy dla {kanał}",
    "criteria": [
        {"kind": "topic", "text": "Gry o budowaniu, rolnictwie lub ogrodach"},
        {"kind": "language", "languages": ["pl"]},
        {"kind": "activity", "days": 30},
        {"kind": "subscribers", "required": False, "minimum": 1000, "maximum": 200_000},
    ],
    "offers": [
        {
            "name": "Klucz do gry",
            "body": "Cześć {kanał}!\n\nTworzymy grę {produkt}. {opis}\n\nChętnie wyślemy Ci klucz "
            "do gry w zamian za szczery film.\nWięcej: {strona}",
        },
        {
            "name": "Klucz i wynagrodzenie",
            "body": "Możemy też zapłacić 300 zł za film o grze {produkt} i dorzucić 5 kluczy "
            "dla Twoich widzów.",
        },
    ],
}


def fill():
    """Everything that has to be typed before the first search, only into an empty database."""

    def call(method, path, body=None):
        request = Request(
            f"http://api:8000/api{path}",
            method=method,
            data=json.dumps(body).encode() if body is not None else None,
            headers={"Content-Type": "application/json"},
        )
        with urlopen(request, timeout=30) as answer:
            return json.load(answer)

    for _ in range(60):
        try:
            if not call("GET", "/products"):
                for name in ("openai", "youtube"):
                    call("PUT", f"/settings/keys/{name}", {"key": "made-up-key-for-the-demo"})
                footer = "Pozdrawiam,\nAnna Przykładowa\nStudio Przykład"
                call("PUT", "/settings/footer", {"footer": footer})
                call("PUT", "/settings/notify", {"email": "anna@example.com"})
                call("POST", "/products", PRODUCT)
            return
        except OSError:
            time.sleep(1)


class Handler(BaseHTTPRequestHandler):
    def reply(self, status, body):
        raw = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        parts = urlsplit(self.path)
        name = parts.path.rsplit("/", 1)[-1]
        self.reply(200, youtube(name, dict(parse_qsl(parts.query))))

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.reply(*openai(body))

    def log_message(self, *_):
        pass


if __name__ == "__main__":
    threading.Thread(target=fill, daemon=True).start()
    ThreadingHTTPServer(("0.0.0.0", 9000), Handler).serve_forever()
