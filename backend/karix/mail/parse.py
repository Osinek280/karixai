"""What a received mail says: who wrote it, what is new in it and whether a person wrote it.

Nothing here trusts the mail. Broken encodings, missing headers and hidden text are normal.
"""

import hashlib
import html
import re
from collections import Counter
from dataclasses import dataclass, field, fields
from email import message_from_bytes, policy
from email.header import decode_header
from email.utils import getaddresses, parsedate_to_datetime
from html.parser import HTMLParser

LONGEST = 20_000  # Characters of a text that are kept.
READ = 300_000  # Characters in which the new text is looked for.


@dataclass
class Mail:
    message_id: str
    # Ids of the mails it answers, the most probable one first.
    answers: list[str]
    from_email: str
    from_name: str
    to: list[str]
    subject: str
    date: object
    # reply: written by a person. auto: an automatic answer. bounce: it did not arrive.
    # delay: the server is still trying. bulk: a newsletter or a mailing list.
    kind: str = "reply"
    # Only what the sender added, without quotes of the earlier mails.
    text: str = ""
    # The whole text, used when nothing was left after removing the quotes.
    full: str = ""
    attachments: list[str] = field(default_factory=list)
    # Of a bounce: the address that failed, the status code and the explanation.
    failed: str = ""
    status: str = ""
    reason: str = ""


def _decode(value) -> str:
    """A header as readable text, also when it names an unknown encoding."""
    parts = []
    try:
        # Only the line breaks go. The space after them is a part of the text.
        unfolded = re.sub(r"[\r\n]+(?=[ \t])", "", str(value or ""))
        for chunk, charset in decode_header(unfolded):
            if isinstance(chunk, bytes):
                chunk = _text_of(chunk, charset)
            parts.append(chunk)
    except (ValueError, LookupError):
        parts = [str(value)]
    return " ".join("".join(parts).split())


def _text_of(raw: bytes, charset: str | None) -> str:
    """Decode with the declared encoding, but believe the bytes more than the label."""
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        pass
    name = (charset or "").strip("\"' ").lower()
    for candidate in (name, "cp1250"):
        if not candidate or candidate in ("utf-8", "utf8", "us-ascii", "ascii"):
            continue
        try:
            return raw.decode(candidate)
        except (LookupError, ValueError):  # Also a name that cannot be a name.
            continue
    return raw.decode("latin-1")


def _addresses(message, name) -> list[tuple[str, str]]:
    values = [str(v) for v in message.get_all(name, [])]
    return [(_decode(n), a.strip().lower()) for n, a in getaddresses(values) if "@" in a]


IDS = re.compile(r"<[^<>\s]+>")


def ids(value) -> list[str]:
    # Long ids get folded, which puts a space in the middle of them.
    found = IDS.findall(str(value or ""))
    return found or IDS.findall(re.sub(r"\s+", "", str(value or "")))


class _Text(HTMLParser):
    """The visible text of an HTML mail. Quotes of the known mail programs are marked with >."""

    BREAKS = frozenset(
        {"p", "div", "br", "tr", "li", "h1", "h2", "h3", "h4", "ul", "ol", "table", "hr"}
    )
    SKIPPED = frozenset({"script", "style", "head", "title"})
    VOID = frozenset({"br", "hr", "img", "input", "meta", "link", "col", "area", "base", "wbr"})
    HIDDEN = re.compile(
        r"display\s*:\s*none|visibility\s*:\s*hidden|font-size\s*:\s*0(?![.\d]*[1-9])"
    )

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.lines = [[0, ""]]
        # Open tags: name, whether it hides its content, whether it is a quote. They are
        # also counted, because a hostile mail can open hundreds of thousands of them.
        self.open = []
        self.names = Counter()
        self.hidden = self.quotes = 0

    def _line(self):
        if self.lines[-1][1]:
            self.lines.append([self.quotes, ""])
        else:
            self.lines[-1][0] = self.quotes

    def handle_starttag(self, tag, attrs):
        a = {k: (v or "") for k, v in attrs}
        quote = tag == "blockquote" or "gmail_quote_container" in a.get("class", "")
        if tag not in self.VOID:
            hidden = (
                tag in self.SKIPPED
                or bool(self.HIDDEN.search(a.get("style", "").lower()))
                or "hidden" in a
            )
            self.open.append((tag, hidden, quote))
            self.names[tag] += 1
            self.hidden += hidden
            self.quotes += quote
        if tag == "br":
            self.lines.append([self.lines[-1][0], ""])
        elif tag in self.BREAKS or quote:
            self._line()

    def handle_endtag(self, tag):
        closed = None
        while self.names[tag] and closed != tag:
            closed, hidden, quote = self.open.pop()
            self.names[closed] -= 1
            self.hidden -= hidden
            self.quotes -= quote
        if tag in self.BREAKS or tag == "blockquote":
            self._line()

    def handle_data(self, data):
        if self.hidden:
            return
        text = re.sub(r"\s+", " ", data)
        if not self.lines[-1][1]:
            text = text.lstrip()
        self.lines[-1][1] += text

    def result(self) -> str:
        return "\n".join("> " * min(d, 5) + t.rstrip() for d, t in self.lines)


def from_html(source: str) -> str:
    parser = _Text()
    try:
        parser.feed(source)
        parser.close()
        return parser.result()
    except (ValueError, AssertionError):
        return html.unescape(re.sub(r"<[^>]+>", " ", source))


INVISIBLE = re.compile(
    "[\u00ad\u200b-\u200f\u202a-\u202e\u2060-\u2064\ufeff\x00-\x08\x0b-\x1f\x7f]"
)


def tidy(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\u00a0", " ")
    text = INVISIBLE.sub("", text)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(x.rstrip() for x in text.split("\n"))).strip("\n")


# "On Monday Ada <ada@example.com> wrote:" and the same in other languages. The line
# is often broken in two or three, so it is searched for in joined lines.
WROTE = re.compile(
    r"^\W{0,3}(?:(?:on|w dniu|dnia|am|le|el|il|op|den|dne|em|pon|wt|śr|sr|czw|pt|sob|niedz|ndz|nd"
    r"|mon|tue|wed|thu|fri|sat|sun)\b|\d{1,4}[./-]).{5,300}?"
    r"(?:wrote|napisał\(a\)|napisała?|napisal\(a\)|pisze|schrieb|a écrit|escribió|ha scritto"
    r"|schreef|skrev|napsala?|napsal\(a\)|escreveu)[^:\n]{0,80}:\s*$",
    re.IGNORECASE,
)
SEPARATOR = re.compile(
    r"^\W*-{2,}\s*(?:original message|oryginalna wiadomość|wiadomość oryginalna"
    r"|wiadomość przekazana|forwarded message|ursprüngliche nachricht|message d'origine"
    r"|mensaje original|původní zpráva|treść oryginalnej wiadomości|przekazana wiadomość"
    r"|wiadomość napisana.*|reply message|dalsza część.*)\s*-{2,}\W*$",
    re.IGNORECASE,
)
FIELD = re.compile(
    r"^\W{0,2}(from|od|von|de|da|sent|wysłano|wysłane|data|date|datum|gesendet|envoyé|enviado"
    r"|inviato|to|do|an|à|para|a|temat|subject|betreff|objet|asunto|oggetto|dw|cc|komu)\W{0,3}"
    r":\W{0,3}\s*\S",
    re.IGNORECASE,
)
FIRST_FIELD = re.compile(r"^\W{0,2}(from|od|von|de|da)\W{0,3}:", re.IGNORECASE)
PHONE = re.compile(
    r"^(?:sent from my |get outlook for |wysłane? z(?:e)? (?:mojego |telefonu|iphone|ipad|urządzenia"
    r"|aplikacji|programu|poczty)|wysłano z |pobierz (?:aplikację )?outlook|von meinem .* gesendet"
    r"|envoyé de mon ).{0,80}$",
    re.IGNORECASE,
)


def _cut(lines: list[str]) -> int | None:
    """Where a quoted mail without > begins."""
    for i, line in enumerate(lines):
        if SEPARATOR.match(line):
            return i
        if re.fullmatch(r"\s*_{20,}\s*", line):
            following = [x for x in lines[i + 1 : i + 4] if x.strip()]
            if following and FIRST_FIELD.match(following[0]):
                return i
        if FIRST_FIELD.match(line):
            # One such line can be a part of the answer. A block of them is a header.
            block = [x for x in lines[i : i + 9] if x.strip()][:5]
            if sum(bool(FIELD.match(x)) for x in block) >= 3:
                return i
    return None


def fresh_text(text: str) -> str:
    """The text without the quoted earlier mails. Empty when only quotes are there."""
    lines = text.split("\n")
    result, i, cut_from = [], 0, None
    while i < len(lines):
        if lines[i].lstrip().startswith(">"):
            i += 1
            continue
        for length in (1, 2, 3, 4):
            joined = " ".join(x.strip() for x in lines[i : i + length])
            if lines[i].strip() and WROTE.match(joined):
                rest = [x for x in lines[i + length :] if x.strip()]
                if not rest or not rest[0].lstrip().startswith(">"):
                    # The quote is not marked, so it reaches to the end.
                    cut_from = len(result)
                i += length
                break
        else:
            result.append(lines[i])
            i += 1
            continue
        if cut_from is not None:
            break
    cut = _cut(result)
    if cut is not None:
        result = result[:cut]
    while result and (not result[-1].strip() or PHONE.match(result[-1].strip())):
        result.pop()
    return tidy("\n".join(x for x in result if not PHONE.match(x.strip()))).strip()


AUTO_SUBJECT = re.compile(
    r"^\W*(?:automatic reply|auto(?:matic)?[- ]?(?:reply|response)|auto:|out of (?:the )?office"
    r"|autoodpowiedź|odpowiedź automatyczna|automatyczna odpowiedź|abwesenheit"
    r"|automatische antwort|réponse automatique|respuesta automática|poza biurem)",
    re.IGNORECASE,
)
DAEMON = re.compile(
    r"^(?:mailer-daemon|postmaster|mail-daemon|bounces?)(?:[+=.-].*)?@", re.IGNORECASE
)
BOUNCE_SUBJECT = re.compile(
    r"undeliver|delivery (?:status|failure|has failed|incomplete)|returned (?:to sender|mail)"
    r"|failure notice|mail delivery|niedostarcz|nie dostarcz|nie można dostarczyć|zwrot",
    re.IGNORECASE,
)
DELAY = re.compile(r"delay|opóźni|still trying|will retry|warning: could not send", re.IGNORECASE)
CODE = re.compile(r"\b([245]\.\d{1,3}\.\d{1,3})\b")
ADDRESS = re.compile(r"[a-z0-9._%+=-]+@[a-z0-9.-]+\.[a-z]{2,24}", re.IGNORECASE)


def _payload(part) -> str:
    raw = part.get_payload(decode=True)
    if raw is None:
        raw = str(part.get_payload()).encode("utf-8", "replace")
    return _text_of(raw, part.get_content_charset())


def _bounce(message, mail: Mail):
    """Fill in the details of a report about a mail that did not arrive."""
    actions = []
    for part in message.walk():
        kind = part.get_content_type()
        if kind == "message/delivery-status":
            # The groups of fields come as separate messages.
            groups = part.get_payload() if isinstance(part.get_payload(), list) else []
            for group in groups:
                address = group.get("Original-Recipient") or group.get("Final-Recipient")
                if address and not mail.failed:
                    mail.failed = str(address).split(";")[-1].strip(" <>").lower()
                if group.get("Action"):
                    actions.append(str(group["Action"]).split()[0].strip().lower())
                if group.get("Status") and not mail.status:
                    found = CODE.search(str(group["Status"]))
                    mail.status = found[1] if found else ""
                if group.get("Diagnostic-Code") and not mail.reason:
                    mail.reason = _decode(group["Diagnostic-Code"])[:500]
        elif kind in ("message/rfc822", "text/rfc822-headers", "message/rfc822-headers"):
            inner = part.get_payload()
            if isinstance(inner, list) and inner:
                original = inner[0]
            else:
                original = message_from_bytes(_payload(part).encode("utf-8", "replace"))
            mail.answers = ids(original.get("Message-ID")) + mail.answers
            if not mail.failed and (to := _addresses(original, "To")):
                mail.failed = to[0][1]
    if not mail.failed and (named := message.get("X-Failed-Recipients")):
        mail.failed = str(named).split(",")[0].strip().lower()
    if not mail.status and (found := CODE.search(mail.full)):
        mail.status = found[1]
    if not mail.answers:
        # Old servers only paste the headers of the original into the text.
        mail.answers = re.findall(r"^message-id:\s*(<[^<>\s]+>)", mail.full, re.I | re.M)
    if not mail.failed:
        own = {mail.from_email, *mail.to}
        found = [a.lower() for a in ADDRESS.findall(mail.full) if a.lower() not in own]
        mail.failed = found[0] if found else ""
    mail.reason = mail.reason or " ".join(mail.full.split())[:500]
    late = "failed" not in actions and (
        "delayed" in actions
        or mail.status.startswith("4")
        or (not actions and not mail.status and DELAY.search(f"{mail.subject} {mail.full[:500]}"))
    )
    mail.kind = "delay" if late else "bounce"
    if "failed" not in actions and actions and not late:
        mail.kind = "auto"  # A receipt: the mail was delivered or passed on.


def headers(raw: bytes) -> Mail:
    """What the headers alone tell, enough to decide if the rest is worth reading."""
    return _clean(_start(message_from_bytes(raw, policy=policy.compat32), raw))


def _clean(mail: Mail) -> Mail:
    """Without characters that the database refuses. Anyone can put them in a mail."""

    def safe(value):
        if isinstance(value, list):
            return [safe(v) for v in value]
        if isinstance(value, str):
            return value.replace("\x00", "").encode("utf-8", "replace").decode()
        return value

    for item in fields(mail):
        setattr(mail, item.name, safe(getattr(mail, item.name)))
    return mail


def _start(message, raw) -> Mail:
    sender = (_addresses(message, "From") or _addresses(message, "Sender") or [("", "")])[0]
    own = ids(message.get("Message-ID"))
    try:
        date = parsedate_to_datetime(str(message.get("Date")))
    except (TypeError, ValueError):
        date = None
    answers = ids(message.get("In-Reply-To"))[:5]
    answers += [i for i in reversed(ids(message.get("References"))) if i not in answers][:50]
    mail = Mail(
        # A mail without an id still needs one, the same at every reading.
        message_id=own[0] if own else f"<{hashlib.sha256(raw).hexdigest()[:40]}@no-message-id>",
        answers=answers,
        from_email=sender[1],
        from_name=sender[0],
        to=[a for name in ("To", "Cc") for _, a in _addresses(message, name)],
        subject=_decode(message.get("Subject"))[:500],
        date=date,
    )

    def header(name):
        return str(message.get(name) or "").split(";")[0].strip().lower()

    report = str(message.get("Content-Type") or "").lower()
    empty_path = header("Return-Path") == "<>"
    if (
        ("multipart/report" in report and "disposition-notification" not in report)
        or message.get("X-Failed-Recipients")
        or (DAEMON.match(mail.from_email) and (empty_path or BOUNCE_SUBJECT.search(mail.subject)))
    ):
        mail.kind = "bounce"
    elif (
        header("Auto-Submitted") not in ("", "no")
        or header("Precedence") == "auto_reply"
        or any(message.get(n) for n in ("X-Autoreply", "X-Autorespond", "X-Mail-Autoreply"))
        or "disposition-notification" in report
        or AUTO_SUBJECT.match(mail.subject)
        or DAEMON.match(mail.from_email)
    ):
        mail.kind = "auto"
    elif message.get("List-Id") or message.get("List-Unsubscribe"):
        mail.kind = "bulk"
    return mail


def parse(raw: bytes) -> Mail:
    message = message_from_bytes(raw, policy=policy.compat32)
    mail = _start(message, raw)
    plain, rich = [], []

    def read(part):
        kind = part.get_content_type()
        name = part.get_filename()
        if name or part.get_content_disposition() == "attachment":
            mail.attachments.append(_decode(name) if name else "załącznik")
        elif kind in ("message/rfc822", "message/delivery-status", "text/rfc822-headers"):
            return  # A forwarded or returned mail is not what the sender says.
        elif part.is_multipart():
            for inner in part.get_payload():
                read(inner)
        elif kind == "text/plain":
            plain.append(_payload(part))
        elif kind == "text/html":
            rich.append(from_html(_payload(part)))

    read(message)
    texts = [tidy("\n".join(plain)[:READ]), tidy("\n".join(rich)[:READ])]
    mail.full = next((t for t in texts if t.strip()), "")[:LONGEST]
    mail.text = next((t for t in (fresh_text(x) for x in texts) if t), "")[:LONGEST]
    if mail.kind == "bounce":
        _bounce(message, mail)
    return _clean(mail)


PREFIX = re.compile(
    r"^\s*(?:(?:re|odp|fw|fwd|pd|aw|wg|sv|vs|antw|rv|tr|ynt|rif|r)(?:\[\d+\]|\s*\(\d+\))?\s*:"
    r"|\[(?:external|ext|zewnętrzne)\])\s*",
    re.IGNORECASE,
)


def topic(subject: str) -> str:
    """The subject without "Re:" and the like, for comparing."""
    subject = " ".join(subject.split())
    while (shorter := PREFIX.sub("", subject, count=1)) != subject:
        subject = shorter
    return subject.strip().casefold()
