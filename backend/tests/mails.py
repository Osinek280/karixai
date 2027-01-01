"""Invented difficult mails, written before the code that reads them."""

from email.message import EmailMessage

OFFER_ID = "<offer-1@example.com>"
SUBJECT = "Współpraca: Gra Przykład"
OFFER = "Cześć Kanał,\nproponujemy 500 zł za film o Grze Przykład.\nhttps://example.com/gra"
FOOTER = "Ada z Przykładu\nNie chcesz więcej wiadomości? Napisz STOP."
QUOTED = "\n".join(f"> {line}" for line in f"{OFFER}\n\n{FOOTER}".split("\n"))


def mail(text="Chętnie!", *, sender="Ola <creator@example.com>", to="app@example.com", **headers):
    """A plain reply to the offer. A header given as None is left out."""
    message = EmailMessage()
    values = {
        "From": sender,
        "To": to,
        "Subject": f"Re: {SUBJECT}",
        "Message-ID": "<reply-1@example.net>",
        "In-Reply-To": OFFER_ID,
        "References": OFFER_ID,
        "Date": "Mon, 04 Jan 2027 10:00:00 +0100",
    } | {k.replace("_", "-"): v for k, v in headers.items()}
    for name, value in values.items():
        if value is not None:
            message[name] = value
    message.set_content(text)
    return message.as_bytes()


def html_mail(source, plain=None):
    message = EmailMessage()
    message["From"] = "creator@example.com"
    message["Subject"] = f"Re: {SUBJECT}"
    message["Message-ID"] = "<html-1@example.net>"
    message["In-Reply-To"] = OFFER_ID
    if plain is None:
        message.set_content(source, subtype="html")
    else:
        message.set_content(plain)
        message.add_alternative(source, subtype="html")
    return message.as_bytes()


def bounce(
    address="creator@example.com", action="failed", status="5.1.1", original=OFFER_ID, **headers
):
    extra = "".join(f"{k.replace('_', '-')}: {v}\n" for k, v in headers.items())
    return f"""Return-Path: <>
From: Mail Delivery System <MAILER-DAEMON@mx.example.com>
To: app@example.com
Subject: Undelivered Mail Returned to Sender
Message-ID: <bounce-1@mx.example.com>
Auto-Submitted: auto-replied
MIME-Version: 1.0
{extra}Content-Type: multipart/report; report-type=delivery-status; boundary="B"

--B
Content-Type: text/plain; charset=us-ascii

Your message could not be delivered to one or more recipients.

--B
Content-Type: message/delivery-status

Reporting-MTA: dns; mx.example.com

Final-Recipient: rfc822; {address}
Action: {action}
Status: {status}
Diagnostic-Code: smtp; 550 {status} User unknown

--B
Content-Type: message/rfc822

From: app@example.com
To: {address}
Subject: {SUBJECT}
Message-ID: {original}

Tekst oferty
--B--
""".encode()


# Name, the whole text of a mail, and what the creator really added.
TEXTS = [
    ("no quote", "Dziękuję, nie skorzystam.", "Dziękuję, nie skorzystam."),
    (
        "answer above, Gmail",
        f"Biorę!\n\npon., 4 sty 2027 o 09:12 Ada <app@example.com> napisał(a):\n\n{QUOTED}\n",
        "Biorę!",
    ),
    (
        "attribution broken in two lines",
        f"Sure!\n\nOn Mon, Jan 4, 2027 at 9:12 AM Ada z Przykładu <\napp@example.com> wrote:\n\n{QUOTED}",
        "Sure!",
    ),
    (
        "Thunderbird",
        f"Nie, dziękuję.\n\nW dniu 04.01.2027 o 09:12, Ada pisze:\n{QUOTED}",
        "Nie, dziękuję.",
    ),
    (
        "answer below",
        f"W dniu 4.01.2027 o 09:12, Ada pisze:\n{QUOTED}\n\nZgoda, działamy.",
        "Zgoda, działamy.",
    ),
    (
        "answers between the quotes",
        "On 4 Jan 2027, Ada wrote:\n> proponujemy 500 zł\n\nZa mało.\n\n> za film\n\nMoże być short.",
        "Za mało.\n\nMoże być short.",
    ),
    (
        "Outlook",
        f"Jaki jest termin?\n\n________________________________\nOd: Ada <app@example.com>\nWysłano: poniedziałek, 4 stycznia 2027 09:12\nDo: Ola\nTemat: {SUBJECT}\n\n{OFFER}\n\n{FOOTER}",
        "Jaki jest termin?",
    ),
    (
        "Outlook in English without a line",
        f"No thanks\n\nFrom: Ada <app@example.com>\nSent: Monday, January 4, 2027 9:12 AM\nTo: Ola\nSubject: {SUBJECT}\n\n{OFFER}",
        "No thanks",
    ),
    (
        "original message",
        f"Odpadam.\n\n-----Oryginalna wiadomość-----\nOd: Ada\n\n{OFFER}\n{FOOTER}",
        "Odpadam.",
    ),
    (
        "quote without marks",
        f"Ok, wchodzę w to\n\nW dniu pon., 4.01.2027 o 09:12 Ada <app@example.com> napisał(a):\n\n{OFFER}\n\n{FOOTER}",
        "Ok, wchodzę w to",
    ),
    ("from a phone", "Tak\n\nWysłane z iPhone'a", "Tak"),
    (
        "a field name inside of an answer",
        "Mam dwa pytania.\nOd: kiedy startujemy?\nI ile płacicie?",
        "Mam dwa pytania.\nOd: kiedy startujemy?\nI ile płacicie?",
    ),
    (
        "a date at the beginning of an answer",
        "W dniu premiery mogę nagrać film. Co dalej?",
        "W dniu premiery mogę nagrać film. Co dalej?",
    ),
    ("only a quote", f"On Mon, 4 Jan 2027, Ada wrote:\n{QUOTED}", ""),
]
