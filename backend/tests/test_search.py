import json
from datetime import UTC, datetime, timedelta

import pytest
from fakes import KEY, ai_answer
from test_products import product

from karix import creators, evaluate, queue
from karix.platforms.youtube import quota_renewal


def stamp(days=1):
    return (datetime.now(UTC) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")


class FakeYouTube:
    """A small YouTube: channels, their videos, and search results by phrase."""

    def __init__(self):
        self.channels = {}
        self.results = {}  # (phrase, type) -> pages of channel ids
        self.searches = []
        self.problem = None

    def add(self, name, **about):
        self.channels[name] = {
            "description": f"Ogrody. Współpraca: {name}@example.com",
            "subscribers": "5000",
            "language": "pl",
            "days": 1,
            "titles": ["Mój ogród", "Grządki", "Podlewanie"],
            "video_text": "",
        } | about

    def answer(self, path, data, headers):
        calls = {
            "/search": self.search,
            "/channels": self.list_channels,
            "/playlistItems": self.playlist,
            "/videos": self.videos,
            "/i18nLanguages": lambda _: {},
        }
        return self.problem or (200, calls[path](data))

    def search(self, data):
        self.searches.append(data)
        pages = self.results.get((data["q"], data["type"]), [[]])
        number = int(data.get("pageToken", 0))
        answer = {"items": [{"snippet": {"channelId": c}} for c in pages[number]]}
        if number + 1 < len(pages):
            answer["nextPageToken"] = str(number + 1)
        return answer

    def list_channels(self, data):
        ids = [i for i in data["id"].split(",") if i in self.channels]
        return {
            "items": [
                {
                    "id": i,
                    "snippet": {"title": i.title(), "description": self.channels[i]["description"]},
                    "statistics": {"subscriberCount": self.channels[i]["subscribers"]}
                    if self.channels[i]["subscribers"]
                    else {"hiddenSubscriberCount": True},
                    "contentDetails": {"relatedPlaylists": {"uploads": "UU" + i}},
                }
                for i in ids
            ]
        }

    def playlist(self, data):
        name = data["playlistId"][2:]
        count = len(self.channels[name]["titles"])
        return {
            "items": [{"contentDetails": {"videoId": f"{name}:{n}"}} for n in range(count)],
        }

    def videos(self, data):
        items = []
        for video in data["id"].split(","):
            name, number = video.split(":")
            channel = self.channels[name]
            snippet = {
                "title": channel["titles"][int(number)],
                "description": channel["video_text"],
                "publishedAt": stamp(channel["days"] + int(number)),
            }
            if channel["language"]:
                snippet["defaultAudioLanguage"] = channel["language"]
            items.append({"id": video, "snippet": snippet})
        return {"items": items}


@pytest.fixture
def tube(youtube):
    fake = FakeYouTube()
    youtube.answer = fake.answer
    return fake


def judge(status="met", quote=None, **by_kind):
    """An AI that gives the same answer for every requirement, unless told otherwise."""

    def answer(path, data, headers):
        if "text" not in data:
            return 200, ai_answer("OK")
        asked = json.loads(data["input"])
        found = asked["kanał"]["filmy"][0]["tytuł"] if asked["kanał"]["filmy"] else ""
        return 200, ai_answer(
            {
                "results": [
                    {
                        "id": r["id"],
                        "status": by_kind.get(r["rodzaj"], status),
                        "reason": "Bo tak",
                        "quote": found if quote is None else quote,
                    }
                    for r in asked["wymagania"]
                ],
                "summary": "Kanał o ogrodach.",
            }
        )

    return answer


@pytest.fixture
def ready(api, tube, openai):
    """Keys and a product are in place."""
    openai.answer = judge()
    for name in ("openai", "youtube"):
        assert api.put(f"/api/settings/keys/{name}", json={"key": KEY}).status_code == 200
    return api.post("/api/products", json=product()).json()["id"]


def search(api, product_id, **changes):
    body = {"product_id": product_id, "phrases": ["ogród"], "wanted": 10} | changes
    answer = api.post("/api/searches", json=body)
    assert answer.status_code == 200, answer.text
    return answer.json()["id"]


def results(api, **params):
    return {r["name"].lower(): r for r in api.get("/api/evaluations", params=params).json()["rows"]}


def test_from_a_phrase_to_evaluated_creators(api, tube, ready):
    tube.add("ada")
    tube.add("bob", days=90)
    tube.add("cid", language="de")
    tube.add("dan", subscribers=None)
    tube.add("eve", description="Ogrody")
    tube.results = {
        ("ogród", "video"): [["bob", "ada", "ada", "nikt"]],
        ("ogród", "channel"): [["ada", "cid", "dan", "eve"]],
    }
    made = search(api, ready)
    queue.run_all()
    shown = api.get(f"/api/searches/{made}").json()
    assert (shown["state"], shown["found"], shown["checked"], shown["matched"]) == ("done", 6, 5, 3)
    got = results(api, search=made)
    assert {n: (r["status"], r["contact"]) for n, r in got.items()} == {
        "ada": ("match", "certain"),
        "bob": ("no_match", "certain"),
        "cid": ("no_match", "certain"),
        "dan": ("match", "certain"),
        "eve": ("match", "none"),
    }
    topic = got["ada"]["results"][0]
    assert (topic["status"], topic["quote"]) == ("met", "Mój ogród")
    assert got["bob"]["results"][0]["status"] == "skipped"
    assert got["dan"]["results"][3]["status"] == "unknown" and got["ada"]["score"] == 1
    assert got["ada"]["contacts"][0]["email"] == "ada@example.com"
    # Only recent videos are searched, in the required language.
    assert tube.searches[0]["publishedAfter"] and tube.searches[0]["relevanceLanguage"] == "pl"
    assert "publishedAfter" not in tube.searches[1]


def test_hard_requirements_are_checked_before_paying(api, tube, ready, openai):
    tube.add("bob", days=90)
    tube.results = {("ogród", "video"): [["bob"]]}
    before = len(openai.requests)
    search(api, ready, channels=False)
    queue.run_all()
    assert len(openai.requests) == before
    assert [s["type"] for s in tube.searches] == ["video"]


def test_limit_counts_only_new_creators_and_asks_for_more_pages(api, tube, ready):
    names = [f"k{n}" for n in range(8)]
    for name in names:
        tube.add(name)
    tube.results = {("ogród", "channel"): [names[:3], names[3:6], names[6:]]}
    first = search(api, ready, wanted=2, videos=False)
    queue.run_all()
    assert len(tube.searches) == 1
    assert len(results(api, search=first)) == 2
    second = search(api, ready, wanted=4, videos=False)
    queue.run_all()
    shown = api.get(f"/api/searches/{second}").json()
    assert (shown["checked"], shown["known"]) == (4, 2)
    assert len(tube.searches) == 3
    assert len(results(api)) == 6


def test_creators_from_the_base_are_evaluated_for_another_product(api, tube, ready):
    tube.add("ada")
    tube.results = {("ogród", "channel"): [["ada"]]}
    search(api, ready, videos=False)
    queue.run_all()
    other = api.post("/api/products", json=product(name="Inny")).json()["id"]
    search(api, other, phrases=["nic"])
    queue.run_all()
    assert results(api, product=other)["ada"]["status"] == "match"


def test_used_up_quota_pauses_the_search_until_the_renewal(api, conn, tube, ready):
    tube.add("ada")
    tube.results = {("ogród", "channel"): [["ada"]]}
    tube.problem = (403, {"error": {"errors": [{"reason": "quotaExceeded"}]}})
    made = search(api, ready, videos=False)
    queue.run_all()
    shown = api.get(f"/api/searches/{made}").json()
    assert shown["state"] == "running" and "limit" in shown["note"]
    task = conn.execute("SELECT * FROM tasks WHERE kind = 'search'").fetchone()
    assert task["run_at"] == quota_renewal().replace(microsecond=0)
    tube.problem = None
    conn.execute("UPDATE tasks SET run_at = now()")
    queue.run_all()
    shown = api.get(f"/api/searches/{made}").json()
    assert (shown["state"], shown["note"], shown["matched"]) == ("done", None, 1)


def test_pause_resume_and_stop(api, tube, ready):
    tube.add("ada")
    tube.results = {("ogród", "channel"): [["ada"]]}
    made = search(api, ready)
    api.post(f"/api/searches/{made}/pause")
    queue.run_all()
    assert results(api) == {}
    api.post(f"/api/searches/{made}/resume")
    queue.run_all()
    assert set(results(api)) == {"ada"}
    assert api.post(f"/api/searches/{made}/stop").status_code == 409


def test_search_needs_a_complete_product_a_key_and_a_source(api, ready):
    body = {"product_id": ready, "phrases": ["a"]}
    wrong = body | {"videos": False, "channels": False}
    assert api.post("/api/searches", json=wrong).status_code == 422
    assert api.post("/api/searches", json=body | {"phrases": [" "]}).status_code == 422
    draft = api.post("/api/products", json={"name": "Szkic"}).json()["id"]
    assert (
        "uzupełnij" in api.post("/api/searches", json=body | {"product_id": draft}).json()["detail"]
    )
    api.delete("/api/settings/keys/youtube")
    assert "klucza YouTube" in api.post("/api/searches", json=body).json()["detail"]


def found(api, tube, product_id, **about):
    tube.add("ada", **about)
    tube.results = {("ogród", "channel"): [["ada"]]}
    search(api, product_id, videos=False)
    queue.run_all()
    return results(api)["ada"]


@pytest.mark.parametrize("quote", ["Tego nikt nie napisał", "a", "", "ogr"])
def test_ai_claim_without_a_quote_from_the_channel_is_not_trusted(api, tube, ready, openai, quote):
    openai.answer = judge(quote=quote)
    row = found(api, tube, ready)
    assert row["status"] == "review"
    assert "Bez potwierdzenia" in row["results"][0]["reason"]


@pytest.mark.parametrize(
    ("quote", "trusted"),
    [
        ('"język": "pl"', True),  # The AI likes to quote a field with its name.
        ("I love to grow all kinds of old roses in my garden", True),
        ("I never grow any kinds of old roses in my garden", False),
        ("I love gardens", False),
    ],
)
def test_small_slips_in_a_quote_are_forgiven(api, tube, ready, openai, quote, trusted):
    openai.answer = judge(quote=quote)
    about = "I'm Ada and I like to grow all kinds of old roses in my garden"
    topic = found(api, tube, ready, description=about)["results"][0]
    assert topic["status"] == ("met" if trusted else "unknown")


def test_best_results_of_every_phrase_come_first(api, tube, ready):
    for name in ("a1", "a2", "a3", "b1", "b2"):
        tube.add(name)
    tube.results = {
        ("ogród", "channel"): [["a1", "a2", "a3"]],
        ("warzywa", "channel"): [["b1", "b2", "a3"]],
    }
    search(api, ready, phrases=["ogród", "warzywa"], videos=False, wanted=3)
    queue.run_all()
    assert set(results(api)) == {"a1", "a3", "b1"}


def test_missing_answer_for_a_requirement_means_review(api, tube, ready, openai):
    openai.answer = lambda *_: (200, ai_answer({"results": [], "summary": ""}))
    assert found(api, tube, ready)["status"] == "review"


@pytest.mark.parametrize("language", ["", "en"])
def test_language_is_left_to_the_ai_when_the_settings_are_unclear(
    api, tube, ready, openai, language
):
    openai.answer = judge(language="unknown")
    titles = ["Mój ogród", "Grządki"]  # Too few videos to trust their settings.
    assert found(api, tube, ready, language=language, titles=titles)["status"] == "review"


@pytest.mark.parametrize(
    ("titles", "asked"),
    [(["Mój ogród", "Grządki", "Zażółć"], True), (["My garden", "Beds", "Café"], False)],
)
def test_english_setting_denied_by_the_titles_is_left_to_the_ai(
    api, tube, ready, openai, titles, asked
):
    row = found(api, tube, ready, language="en", titles=titles)
    assert row["status"] == ("match" if asked else "no_match")


def test_doubtful_address_waits_for_the_user(api, tube, ready):
    row = found(api, tube, ready, description="Ogrody, ada (at) example.com")
    assert (row["verdict"], row["status"], row["contact"]) == ("match", "review", "doubtful")
    contact = row["contacts"][0]
    api.put(f"/api/contacts/{contact['id']}", json={"accepted": False})
    assert results(api)["ada"]["contact"] == "none"
    api.put(f"/api/contacts/{contact['id']}", json={"accepted": True})
    assert results(api)["ada"]["status"] == "match"
    added = api.post(f"/api/creators/{row['creator_id']}/contacts", json={"email": "x@example.com"})
    assert added.status_code == 200
    assert len(results(api)["ada"]["contacts"]) == 2


def test_user_decision_wins_and_survives_a_new_evaluation(api, tube, ready):
    row = found(api, tube, ready)
    path = f"/api/evaluations/{row['id']}"
    assert api.put(f"{path}/decision", json={"decision": "no_match"}).json()["status"] == "no_match"
    api.post(f"{path}/again")
    queue.run_all()
    assert api.get(path).json()["status"] == "no_match"
    assert api.put(f"{path}/decision", json={"decision": None}).json()["status"] == "match"


def test_changed_requirements_evaluate_again_without_paying_twice(api, tube, ready, openai):
    found(api, tube, ready)
    paid = len(openai.requests)
    rules = product()["criteria"]
    rules[3] = {"kind": "subscribers", "required": True, "minimum": 10_000}
    api.put(f"/api/products/{ready}", json=product(criteria=rules))
    assert results(api)["ada"]["status"] == "waiting"
    queue.run_all()
    assert results(api)["ada"]["status"] == "no_match"
    rules[3]["minimum"] = 2000
    api.put(f"/api/products/{ready}", json=product(criteria=rules))
    queue.run_all()
    assert results(api)["ada"]["status"] == "match"
    assert len(openai.requests) == paid


def test_evaluation_waits_for_the_ai(api, conn, tube, ready, openai):
    openai.answer = lambda *_: (429, {"error": {"code": "insufficient_quota"}})
    assert found(api, tube, ready)["status"] == "waiting"
    openai.answer = judge()
    conn.execute("UPDATE secrets SET problem = NULL")
    conn.execute("UPDATE tasks SET run_at = now()")
    queue.run_all()
    assert results(api)["ada"]["status"] == "match"


def test_old_data_is_refreshed_or_cleared(api, conn, tube, ready):
    found(api, tube, ready)
    conn.execute("UPDATE creators SET fetched = now() - interval '26 days'")
    tube.channels["ada"]["subscribers"] = "7000"
    creators.refresh()
    row = conn.execute("SELECT * FROM creators").fetchone()
    assert row["subscribers"] == 7000 and row["fetched"] > datetime.now(UTC) - timedelta(hours=1)
    # Without access to the platform nothing may be kept for longer.
    conn.execute("UPDATE creators SET fetched = now() - interval '29 days 1 hour'")
    tube.problem = (500, {})
    with pytest.raises(queue.Later):
        creators.refresh()
    row = conn.execute("SELECT * FROM creators").fetchone()
    assert row["expired"] and row["description"] == "" and row["videos"] == []
    # The computer is online again.
    tube.problem = None
    creators.refresh()
    row = conn.execute("SELECT * FROM creators").fetchone()
    assert not row["expired"] and row["subscribers"] == 7000
    del tube.channels["ada"]
    conn.execute("UPDATE creators SET fetched = now() - interval '26 days'")
    creators.refresh()
    assert conn.execute("SELECT gone FROM creators").fetchone()["gone"]


def test_address_removed_from_the_channel_is_forgotten(api, conn, tube, ready):
    row = found(api, tube, ready, description="Ogrody. stary@example.com i inny@example.com")
    inny = next(c for c in row["contacts"] if c["email"].startswith("inny"))
    api.put(f"/api/contacts/{inny['id']}", json={"accepted": False})
    api.post(f"/api/creators/{row['creator_id']}/contacts", json={"email": "moj@example.com"})
    tube.channels["ada"]["description"] = "Ogrody. nowy@example.com"
    conn.execute("UPDATE creators SET fetched = now() - interval '26 days'")
    creators.refresh()
    usable = {c["email"]: c["usable"] for c in results(api)["ada"]["contacts"]}
    assert usable == {"nowy@example.com": True, "moj@example.com": True, "inny@example.com": False}


def test_silence_is_checked_again_before_a_rejection(api, conn, tube, ready):
    found(api, tube, ready)
    conn.execute(
        """UPDATE creators SET fetched = now() - interval '20 days',
        latest = now() - interval '20 days'"""
    )
    rules = [{"kind": "activity", "days": 14}]
    other = api.post("/api/products", json=product(name="Inny", criteria=rules)).json()["id"]
    search(api, other, phrases=["nic"])
    queue.run_all()
    assert results(api, product=other)["ada"]["status"] == "match"


def test_failed_search_says_so(api, conn, tube, ready):
    made = search(api, ready)
    conn.execute("UPDATE tasks SET state = 'failed', error = 'Ojej' WHERE kind = 'search'")
    assert "Ojej" in api.get(f"/api/searches/{made}").json()["note"]
    api.post(f"/api/searches/{made}/resume")
    queue.run_all()
    assert api.get(f"/api/searches/{made}").json()["state"] == "done"


@pytest.mark.parametrize("params", [{"page": 10**18}, {"product": 10**30}, {"page": 0}])
def test_impossible_filters_are_refused(api, params):
    assert api.get("/api/evaluations", params=params).status_code == 422
    assert api.get("/api/evaluations", params={"q": "\x00"}).status_code == 200


def test_removing_a_product_stops_its_searches(api, conn, tube, ready):
    made = search(api, ready)
    api.delete(f"/api/products/{ready}")
    queue.run_all()
    row = conn.execute("SELECT state FROM searches WHERE id = %s", (made,)).fetchone()
    assert row["state"] == "stopped" and results(api) == {}


def test_phrases_from_the_ai(api, ready, openai):
    openai.answer = lambda *_: (200, ai_answer({"phrases": ["Ogród", " ogród ", "warzywa", ""]}))
    answer = api.post("/api/searches/suggest", json={"product_id": ready}).json()
    assert answer == ["Ogród", "warzywa"]


def test_filters_and_failed_tasks(api, conn, tube, ready):
    found(api, tube, ready)
    assert results(api, q="AD") and not results(api, q="a%")
    assert results(api, status="match") and not results(api, status="review")
    conn.execute("INSERT INTO tasks(kind, lane, state) VALUES ('queue.clean', 'misc', 'failed')")
    failed = api.get("/api/status").json()["failed"][0]["id"]
    assert api.post(f"/api/tasks/{failed}/retry").status_code == 200
    assert api.get("/api/status").json()["failed"] == []


def test_verdict():
    def rule(status, required=True):
        return {"status": status, "required": required}

    assert evaluate.verdict([rule("met"), rule("not_met", False), rule("met", False)]) == (
        "match",
        1,
    )
    assert evaluate.verdict([rule("met"), rule("unknown")])[0] == "review"
    assert evaluate.verdict([rule("unknown"), rule("not_met")])[0] == "no_match"
    assert evaluate.verdict([rule("met", False)])[0] == "review"
