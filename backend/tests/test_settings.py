import imaplib
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from fakes import KEY, ai_answer

from karix import ai, secrets
from karix.platforms.youtube import quota_renewal


def problem(status, code, message="", kind=""):
    return status, {"error": {"code": code, "message": message, "type": kind}}


def google(status, reason, message):
    return status, {
        "error": {"code": status, "message": message, "errors": [{"reason": reason}]},
    }


def test_texts_are_saved(api):
    assert api.put("/api/settings/footer", json={"footer": "Pozdrawiam\nAda"}).status_code == 200
    assert api.put("/api/settings/notify", json={"email": " Ada@Example.com "}).status_code == 200
    assert api.put("/api/settings/ai-limit", json={"dollars": 5.5}).status_code == 200
    got = api.get("/api/settings").json()
    assert got["footer"] == "Pozdrawiam\nAda"
    assert got["notify_email"] == "ada@example.com"
    assert got["ai_limit"] == 5.5
    bad = api.put("/api/settings/notify", json={"email": "ada@"})
    assert bad.status_code == 422 and bad.json()["fields"]["email"]
    assert api.put("/api/settings/notify", json={"email": ""}).status_code == 200


# Keys


@pytest.mark.parametrize("name", ["openai", "youtube"])
def test_key_is_checked_encrypted_and_never_shown(name, api, conn, openai, youtube):
    assert api.put(f"/api/settings/keys/{name}", json={"key": f" {KEY}1234 "}).json() == {
        "problem": None
    }
    row = conn.execute("SELECT * FROM secrets").fetchone()
    assert KEY.encode() not in bytes(row["value"])
    assert secrets.read(conn, name) == f"{KEY}1234"
    shown = api.get("/api/settings")
    assert shown.json()[name]["hint"] == "1234"
    assert KEY not in shown.text
    fake = openai if name == "openai" else youtube
    _, data, headers = fake.requests[0]
    sent = headers["Authorization"] if name == "openai" else headers["X-goog-api-key"]
    assert sent.endswith(f"{KEY}1234") and KEY not in str(data)
    api.delete(f"/api/settings/keys/{name}")
    assert api.get("/api/settings").json()[name] is None


def test_refused_key_keeps_the_previous_one(api, conn, openai):
    api.put("/api/settings/keys/openai", json={"key": KEY})
    openai.answer = lambda *_: problem(401, "invalid_api_key")
    answer = api.put("/api/settings/keys/openai", json={"key": KEY + "wrong"})
    assert answer.status_code == 502 and "odrzuciło klucz" in answer.json()["detail"]
    assert secrets.read(conn, "openai") == KEY
    assert "klucz" in api.post("/api/settings/keys/openai/check").json()["problem"]
    assert api.get("/api/settings").json()["openai"]["problem"]


def test_text_that_is_not_a_key_is_not_sent_anywhere(api, openai):
    assert api.put("/api/settings/keys/openai", json={"key": "moje hasło"}).status_code == 422
    assert openai.requests == []


def test_openai_account_without_funds_keeps_the_key_with_a_warning(api, openai):
    openai.answer = lambda *_: problem(429, "insufficient_quota")
    answer = api.put("/api/settings/keys/openai", json={"key": KEY}).json()
    assert "środki" in answer["problem"]
    openai.answer = lambda *_: problem(429, "rate_limit_exceeded")
    assert api.post("/api/settings/keys/openai/check").json() == {"problem": None}


@pytest.mark.parametrize(
    ("reply", "text"),
    [
        (google(400, "badRequest", "API key not valid."), "odrzuciło klucz"),
        (google(403, "accessNotConfigured", "Not enabled"), "nie włączono"),
        (google(403, "ipRefererBlocked", "Blocked"), "Ograniczenia"),
        (google(500, "backendError", "Oops"), "później"),
    ],
)
def test_youtube_problems_are_explained(api, youtube, reply, text):
    youtube.answer = lambda *_: reply
    answer = api.put("/api/settings/keys/youtube", json={"key": KEY})
    assert answer.status_code == 502 and text in answer.json()["detail"]


def test_used_up_youtube_quota_does_not_reject_the_key(api, youtube):
    youtube.answer = lambda *_: google(403, "quotaExceeded", "quota")
    assert api.put("/api/settings/keys/youtube", json={"key": KEY}).json() == {"problem": None}
    renewal = quota_renewal()
    assert (renewal.hour, renewal.utcoffset().total_seconds() / 3600) in {(0, -8), (0, -7)}


def test_lost_encryption_key_is_reported(api, openai):
    api.put("/api/settings/keys/openai", json={"key": KEY})
    os.unlink(os.environ["SECRET_KEY_FILE"])
    assert "ponownie" in api.get("/api/settings").json()["openai"]["problem"]


# Asking the AI

SCHEMA = {
    "type": "object",
    "properties": {"a": {"type": "integer"}},
    "required": ["a"],
    "additionalProperties": False,
}


def test_ai_answers_and_its_cost_is_counted(api, conn, openai):
    with pytest.raises(ai.AIError, match="Brakuje klucza"):
        ai.ask("test", "Policz", {}, SCHEMA)
    api.put("/api/settings/keys/openai", json={"key": KEY})
    openai.answer = lambda *_: (200, ai_answer({"a": 1}))
    assert ai.ask("test", "Policz", {"tekst": "zażółć"}, SCHEMA) == {"a": 1}
    sent = openai.requests[-1][1]
    assert sent["store"] is False and "zażółć" in sent["input"]
    assert "zażółć" not in sent["instructions"]
    # 600 new, 400 cached and 200 written tokens.
    assert float(ai.spent(conn)) == pytest.approx(0.0006 + 0.00002 + 0.001)
    api.put("/api/settings/ai-limit", json={"dollars": 0.001})
    with pytest.raises(ai.AIError, match="limit"):
        ai.ask("test", "Policz", {}, SCHEMA)


@pytest.mark.parametrize(
    "answer",
    [
        ai_answer("", status="incomplete"),
        ai_answer("nie json"),
        {"status": "completed", "output": [{"type": "message", "content": [{"type": "refusal"}]}]},
    ],
)
def test_unusable_ai_answer_is_an_error(api, openai, answer):
    api.put("/api/settings/keys/openai", json={"key": KEY})
    openai.answer = lambda *_: (200, answer)
    with pytest.raises(ai.AIError):
        ai.ask("test", "Policz", {}, SCHEMA)


def test_ai_waits_after_a_problem_and_then_tries_again(api, conn, openai):
    api.put("/api/settings/keys/openai", json={"key": KEY})
    openai.answer = lambda *_: problem(429, "insufficient_quota")
    for _ in range(2):
        with pytest.raises(ai.AIError, match="środki"):
            ai.ask("test", "Policz", {}, SCHEMA)
    assert len(openai.requests) == 2  # The check of the key and one question.
    conn.execute("UPDATE secrets SET checked = now() - interval '1 hour'")
    openai.answer = lambda *_: (200, ai_answer({"a": 2}))
    assert ai.ask("test", "Policz", {}, SCHEMA) == {"a": 2}
    assert api.get("/api/settings").json()["openai"]["problem"] is None


# The mailbox, against a real mail server


def test_mailbox_is_checked_and_saved_without_the_password(api, conn, mailserver):
    assert api.put("/api/settings/mail", json=mailserver.account()).json() == {"ok": True}
    shown = api.get("/api/settings")
    assert shown.json()["mail"]["email"] == "app@example.com"
    assert "password" not in shown.json()["mail"] and '"secret"' not in shown.text
    assert api.post("/api/settings/mail/check").json() == {"problem": None}
    # The name can be changed without typing the password again.
    changed = mailserver.account(sender="Ola\r\nBcc: x@example.com", password=None)
    assert api.put("/api/settings/mail", json=changed).status_code == 200
    assert conn.execute("SELECT sender FROM mail_account").fetchone()["sender"] == (
        "Ola Bcc: x@example.com"
    )
    # A saved password never goes to another server.
    moved = api.put("/api/settings/mail", json=changed | {"smtp_host": "127.0.0.1"})
    assert moved.status_code == 422 and "hasło" in moved.json()["detail"]


@pytest.mark.parametrize(
    ("changes", "text"),
    [
        ({"password": "wrong"}, "odrzucił logowanie"),
        ({"smtp_host": "127.0.0.1"}, "Certyfikat"),
        ({"smtp_host": "nope.invalid"}, "Nie ma serwera"),
        ({"smtp_port": 1}, "nie odpowiada"),
        ({"smtp_security": "starttls", "smtp_port": "smtp"}, "szyfrowania"),
        ({"imap_port": "imap"}, "szyfrowania"),
        ({"password": "zażółć"}, "znaki"),
    ],
)
def test_wrong_mailbox_details_are_explained_and_not_saved(api, mailserver, changes, text):
    changes = {
        k: getattr(mailserver, v) if v in ("smtp", "imap") else v for k, v in changes.items()
    }
    answer = api.put("/api/settings/mail", json=mailserver.account(**changes))
    assert answer.status_code == 502 and text in answer.json()["detail"]
    assert api.get("/api/settings").json()["mail"] is None


def test_gmail_uses_its_servers_and_a_password_without_spaces(api, monkeypatch):
    from karix import settings

    seen = []
    monkeypatch.setattr(settings.mail, "verify", seen.append)
    body = {"kind": "gmail", "sender": "", "email": "ada@gmail.com", "password": "abcd efgh ijkl"}
    assert api.put("/api/settings/mail", json=body).status_code == 200
    assert seen[0].password == "abcdefghijkl"
    assert (seen[0].smtp_host, seen[0].imap_host) == ("smtp.gmail.com", "imap.gmail.com")
    assert seen[0].login == "ada@gmail.com"


def test_broken_connection_after_signing_in_is_explained(api, mailserver, monkeypatch):
    def broken(*_, **__):
        raise imaplib.IMAP4.abort("EOF")

    monkeypatch.setattr(imaplib.IMAP4, "select", broken)
    answer = api.put("/api/settings/mail", json=mailserver.account())
    assert answer.status_code == 502 and "odbierania" in answer.json()["detail"]


@pytest.mark.parametrize("name", ["mail..example.com", "a" * 70 + ".example.com", "-a.example.com"])
def test_impossible_server_name_is_refused(api, mailserver, name):
    answer = api.put("/api/settings/mail", json=mailserver.account(smtp_host=name))
    assert answer.status_code == 422 and "serwera" in answer.json()["fields"]["smtp_host"]


def test_first_secrets_saved_at_once_can_all_be_read():
    for _ in range(20):
        Path(os.environ["SECRET_KEY_FILE"]).unlink(missing_ok=True)
        with ThreadPoolExecutor(4) as pool:
            made = list(pool.map(lambda _: secrets._fernet().encrypt(b"x"), range(4)))
        assert [secrets._fernet().decrypt(m) for m in made] == [b"x"] * 4


def test_characters_that_cannot_be_stored_are_dropped(api):
    assert api.put("/api/settings/footer", json={"footer": "A\x00da"}).status_code == 200
    assert api.get("/api/settings").json()["footer"] == "Ada"
