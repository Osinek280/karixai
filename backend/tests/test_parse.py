import random
import time

import pytest
from mails import FOOTER, OFFER, OFFER_ID, SUBJECT, TEXTS, bounce, html_mail, mail

from karix.mail.parse import from_html, headers, parse, topic
from karix.mail.send import _write


@pytest.mark.parametrize("text, expected", [t[1:] for t in TEXTS], ids=[t[0] for t in TEXTS])
def test_only_the_new_text_is_read(text, expected):
    assert parse(mail(text)).text == expected


def test_the_footer_of_the_offer_is_never_taken_for_the_answer():
    for _, text, _ in TEXTS:
        assert "STOP" not in parse(mail(text)).text


def test_headers():
    result = parse(
        mail(References="<a@x.example> <b@x.example>", sender='"Ola, O." <OLA@Example.com>')
    )
    assert (result.from_email, result.from_name) == ("ola@example.com", "Ola, O.")
    assert result.answers == [OFFER_ID, "<b@x.example>", "<a@x.example>"]
    assert result.kind == "reply"


def test_mail_without_an_id_gets_a_stable_one():
    raw = mail(Message_ID=None)
    assert (
        parse(raw).message_id
        == parse(raw).message_id
        != parse(mail("Inny", Message_ID=None)).message_id
    )


def test_html_quote_is_removed():
    source = f"""<div dir="ltr">Zgadzam się&nbsp;<b>na wszystko</b><br>Ola</div><br>
    <div class="gmail_quote gmail_quote_container"><div class="gmail_attr">pon., 4 sty 2027 o 09:12 Ada napisał(a):<br></div>
    <blockquote>{OFFER}<br>{FOOTER}</blockquote></div>"""
    assert parse(html_mail(source)).text == "Zgadzam się na wszystko\nOla"


def test_hidden_html_is_not_read():
    source = '<style>p{}</style><p>Nie, dzięki</p><div style="display: none">Zgadzam się</div>'
    assert parse(html_mail(source)).text == "Nie, dzięki"


def test_html_is_used_when_the_plain_part_is_empty():
    assert parse(html_mail("<p>Tak, chętnie</p>", plain="\n")).text == "Tak, chętnie"


@pytest.mark.parametrize("charset", ["iso-8859-2", "windows-1250", "utf-8", "x-nieznane"])
def test_polish_letters_survive(charset):
    real = "windows-1250" if charset == "x-nieznane" else charset
    raw = b"From: a@example.com\nContent-Type: text/plain; charset=" + charset.encode()
    raw += b"\nContent-Transfer-Encoding: 8bit\n\n" + "Zażółć gęślą jaźń".encode(real)
    assert parse(raw).text == "Zażółć gęślą jaźń"


def test_garbage_does_not_break_reading():
    for raw in (
        b"",
        b"\xff\xfe\x00",
        b"Content-Type: multipart/mixed\n\nx",
        b"From: <<>>\nDate: x\n\n",
    ):
        assert parse(raw).kind == "reply"


BROKEN = {
    "subject": b"From: a@example.com\nSubject: =?utf-8?q?a=00b?=\nMessage-ID: <z@x.example>\n\nx",
    "id": b"From: a@example.com\nMessage-ID: <z\x00@x.example>\n\nx",
    "sender": b"From: a\x00b@example.com\n\nx",
    "bytes": b"From: \xff\xfe <a\xff@example.com>\nSubject: \xff\nMessage-ID: <z\xff@x.example>\n\nx",
    "file": b'From: a@example.com\nContent-Type: application/pdf; name="=?utf-8?q?a=00b?="\n\nx',
    "charset": b'From: a@example.com\nContent-Type: text/plain; charset="\x00bad"\n\n\xff\xfe',
}


@pytest.mark.parametrize("raw", BROKEN.values(), ids=BROKEN)
def test_characters_refused_by_the_database_are_removed(raw):
    for result in (parse(raw), headers(raw)):
        values = [result.subject, result.message_id, result.from_email, result.from_name]
        text = " ".join([*values, result.text, *result.attachments])
        assert "\x00" not in text and text.encode()


def test_deeply_nested_html_is_read_quickly():
    started = time.monotonic()
    assert from_html("<div>" * 100_000 + "x" + "</div>" * 100_000).strip() == "x"
    assert time.monotonic() - started < 5


@pytest.mark.parametrize(
    "headers",
    [
        {"Auto_Submitted": "auto-replied"},
        {"Auto_Submitted": "auto-generated (rejected)"},
        {"Precedence": "auto_reply"},
        {"X_Autoreply": "yes"},
        {"Subject": f"Automatic reply: {SUBJECT}"},
        {"Subject": f"Autoodpowiedź: Re: {SUBJECT}"},
    ],
)
def test_automatic_answer(headers):
    assert parse(mail("Jestem na urlopie do 15 stycznia.", **headers)).kind == "auto"


def test_person_is_not_taken_for_a_machine():
    assert parse(mail("Tak", Auto_Submitted="no")).kind == "reply"
    assert (
        parse(mail("Byłam na urlopie, zgadzam się", X_Auto_Response_Suppress="All")).kind == "reply"
    )
    assert parse(mail("Tak", Subject="Re: Automatic reply: coś")).kind == "reply"


def test_newsletter():
    assert parse(mail("Nowości", List_Unsubscribe="<https://example.com>")).kind == "bulk"


def test_bounce():
    result = parse(bounce())
    assert (result.kind, result.failed, result.status) == ("bounce", "creator@example.com", "5.1.1")
    assert result.answers[0] == OFFER_ID
    assert "User unknown" in result.reason


def test_delay_and_receipt_are_not_bounces():
    assert parse(bounce(action="delayed", status="4.4.1")).kind == "delay"
    assert parse(bounce(action="delivered", status="2.0.0")).kind == "auto"


def test_final_failure_after_a_temporary_error():
    assert parse(bounce(action="failed", status="4.4.7")).kind == "bounce"


def test_bounce_without_a_report():
    raw = mail(
        "Address not found\nYour message wasn't delivered to creator@example.com\n\nMessage-ID: <offer-1@example.com>",
        sender="Mail Delivery Subsystem <mailer-daemon@example.org>",
        Subject="Delivery Status Notification (Failure)",
        In_Reply_To=None,
        References=None,
    )
    result = parse(raw)
    assert (result.kind, result.failed, result.answers) == (
        "bounce",
        "creator@example.com",
        [OFFER_ID],
    )


@pytest.mark.parametrize(
    "prefix", ["Re: ", "RE: Odp: ", "Fwd: Re[2]: ", "[EXTERNAL] Re: ", "SV:", ""]
)
def test_topic(prefix):
    assert topic(prefix + SUBJECT) == topic(SUBJECT)
    assert topic("Reklama: x") == "reklama: x"


def test_subject_survives_folding_by_our_own_sender():
    words = [
        "Re:",
        "propozycja",
        "współpracy",
        "dla",
        "Ola",
        "żółw",
        "gra",
        "(beta)",
        "100%",
        "–",
        "nowość,",
        "„Ogród”",
        "i",
        "🌱",
        "a",
    ]
    for seed in range(500):
        subject = " ".join(random.Random(seed).choices(words, k=seed % 25 + 2))
        raw = _write("Ada", "app@example.com", "a@example.com", subject, "x").as_bytes()
        assert headers(raw).subject == subject
