"""Reading the user's mailbox over IMAP. Nothing in the mailbox is ever changed.

Headers come first. The text is downloaded only for mail that belongs to a
conversation, so private mail is neither read nor stored.
"""

import contextlib
import imaplib
import logging
import re
from datetime import UTC, datetime, timedelta

import psycopg

from karix import replies
from karix.db import transaction
from karix.mail import account as accounts
from karix.mail.parse import headers, parse
from karix.queue import task

log = logging.getLogger(__name__)

EVERY = 120  # Seconds between the readings.
FRESH = timedelta(minutes=5)
BATCH = 50
BIGGEST = 3_000_000  # Bytes of one mail. The text stands before the attachments.

MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
LISTED = re.compile(rb'\((?P<flags>[^)]*)\) (?:"(?:[^"\\]|\\.)*"|NIL) (?P<name>.+)$')
# Used when the server does not say which folder is which. Names as IMAP encodes them.
SENT = re.compile(
    r"(?:^|[./])(?:sent|sent items|sent messages|sent mail|wys&aui-ane|elementy wys&aui-ane)$", re.I
)
JUNK = re.compile(
    r"(?:^|[./])(?:junk|junk e-?mail|spam|bulk mail|wiadomo&awqbbw-ci-&awe-mieci)$", re.I
)


def folders(client) -> list[tuple[str, str]]:
    """Pairs of a role and a quoted folder name. Sent mail goes first."""
    status, rows = client.list()
    found = {}
    by_name = {}
    for row in rows if status == "OK" else []:
        if isinstance(row, tuple):  # A name sent as a literal.
            row = row[0].rsplit(b"{", 1)[0] + b'"' + row[1].replace(b'"', b'\\"') + b'"'
        if not row or not (match := LISTED.search(row)):
            continue
        flags = match["flags"].decode("ascii", "replace").lower().split()
        name = match["name"].decode("ascii", "replace").strip()
        plain = name.strip('"')
        if "\\noselect" in flags or "\\nonexistent" in flags:
            continue
        for flag, role in (("\\sent", "sent"), ("\\junk", "junk"), ("\\all", "inbox")):
            if flag in flags:
                found.setdefault(role, name)
        for pattern, role in ((SENT, "sent"), (JUNK, "junk")):
            if pattern.search(plain):
                by_name.setdefault(role, name)
    # Gmail has a folder with all mail, also with what a filter has moved out of the inbox.
    found.setdefault("inbox", "INBOX")
    found = by_name | found
    return [(role, found[role]) for role in ("sent", "inbox", "junk") if role in found]


def _quoted(name):
    return name if name.startswith('"') or name == "INBOX" else f'"{name}"'


def _ok(answer):
    status, data = answer
    if status != "OK":
        raise imaplib.IMAP4.error(str(data))
    return data


def _fetch(client, uids, what):
    """(uid, time of arrival, bytes) for every mail that still exists."""
    data = _ok(client.uid("FETCH", ",".join(map(str, uids)), f"(UID INTERNALDATE {what})"))
    for i, item in enumerate(data):
        if not isinstance(item, tuple):
            continue
        rest = data[i + 1] if i + 1 < len(data) and isinstance(data[i + 1], bytes) else b""
        about = item[0] + b" " + rest  # A server may put the fields on either side.
        uid = re.search(rb"UID (\d+)", about)
        date = re.search(rb'INTERNALDATE "([^"]+)"', about)
        if not uid:
            continue
        at = datetime.now(UTC)
        if date:
            with contextlib.suppress(ValueError):
                at = datetime.strptime(date[1].decode().strip(), "%d-%b-%Y %H:%M:%S %z")
        yield int(uid[1]), at, item[1]


def _read_folder(client, account, role, folder, since):
    """Pass on everything new. Progress is saved together with the mail it concerns."""
    _ok(client.select(_quoted(folder), readonly=True))
    validity = int((client.response("UIDVALIDITY")[1] or [b"0"])[0] or 0)
    with transaction() as conn:
        row = conn.execute(
            "SELECT * FROM mail_folders WHERE email = %s AND folder = %s", (account.email, folder)
        ).fetchone()
    last = row["uid"] if row and row["uidvalidity"] == validity else 0
    if last:
        found = _ok(client.uid("SEARCH", None, f"UID {last + 1}:* UNDRAFT"))
    else:
        day = (since - timedelta(days=1)).astimezone(UTC)
        found = _ok(
            client.uid(
                "SEARCH", None, f"SINCE {day.day}-{MONTHS[day.month - 1]}-{day.year} UNDRAFT"
            )
        )
    # "9:*" always returns the last mail, also when its number is lower.
    uids = sorted(u for u in map(int, (found[0] or b"").split()) if u > last)
    for start in range(0, len(uids), BATCH):
        part = uids[start : start + BATCH]
        wanted = {}
        for uid, _, raw in _fetch(client, part, "BODY.PEEK[HEADER]"):
            with _skipping(folder, uid), transaction() as conn:
                head = headers(raw)
                if replies.concerns(conn, head, account.email, role == "sent"):
                    wanted[uid] = head
        for uid in sorted(wanted):
            for _, at, raw in _fetch(client, [uid], f"BODY.PEEK[]<0.{BIGGEST}>"):
                read = False
                with _skipping(folder, uid), transaction() as conn:
                    replies.receive(conn, parse(raw), at, account.email, role == "sent")
                    _remember(conn, account.email, folder, validity, uid)
                    read = True
                if not read and role != "sent":
                    with _skipping(folder, uid), transaction() as conn:
                        replies.unreadable(conn, wanted[uid])
        with transaction() as conn:
            _remember(conn, account.email, folder, validity, part[-1])
    if not uids and not row:
        with transaction() as conn:
            _remember(conn, account.email, folder, validity, 0)


@contextlib.contextmanager
def _skipping(folder, uid):
    """One broken mail, which anyone can send, must not stop the reading of all others."""
    try:
        yield
    except (OSError, imaplib.IMAP4.error, psycopg.OperationalError):
        raise  # It is not about this mail. The next reading starts from it again.
    except Exception:
        log.exception("Mail %s in %s cannot be read, skipping it", uid, folder)


def _remember(conn, email, folder, validity, uid):
    conn.execute(
        """INSERT INTO mail_folders(email, folder, uidvalidity, uid) VALUES (%s, %s, %s, %s)
        ON CONFLICT(email, folder) DO UPDATE SET uidvalidity = excluded.uidvalidity,
            uid = excluded.uid""",
        (email, folder, validity, uid),
    )


def _report(email, problem, checked=None, names=()):
    with transaction() as conn:
        conn.execute(
            """INSERT INTO mailbox(email, checked, problem, folders) VALUES (%s, %s, %s, %s)
            ON CONFLICT(id) DO UPDATE SET email = excluded.email, problem = excluded.problem,
                checked = coalesce(excluded.checked,
                    CASE WHEN mailbox.email = excluded.email THEN mailbox.checked END),
                folders = CASE WHEN excluded.problem IS NULL THEN excluded.folders
                    ELSE mailbox.folders END""",
            (email, checked, problem, list(names)),
        )


@task("inbox.read", lane="mail")
def read():
    """Look for answers. A problem is shown in the panel, and the next reading tries again."""
    with transaction() as conn:
        account = accounts.saved(conn)
        since = conn.execute(
            """SELECT min(m.at) AS at FROM messages m JOIN conversations c ON c.id = m.conversation_id
            WHERE m.direction = 'out' AND m.at IS NOT NULL AND c.mode <> 'test'"""
        ).fetchone()["at"]
    if not account or not since:
        return
    started = datetime.now(UTC)
    try:
        client = accounts.open_imap(account)
    except accounts.MailError as exc:
        _report(account.email, str(exc))
        return
    try:
        found = folders(client)
        for role, folder in found:
            _read_folder(client, account, role, folder, since)
    except (OSError, imaplib.IMAP4.error) as exc:
        log.warning("Reading the mailbox failed: %s", exc)
        _report(account.email, "Odczyt skrzynki został przerwany. Aplikacja spróbuje ponownie.")
        return
    finally:
        with contextlib.suppress(OSError, imaplib.IMAP4.error):
            client.logout()
    _report(account.email, None, started, [role for role, _ in found])


def fresh(conn) -> bool:
    """Whether the current mailbox was read a moment ago, without problems."""
    return bool(
        conn.execute(
            """SELECT 1 FROM mailbox b JOIN mail_account a ON a.email = b.email
            WHERE b.problem IS NULL AND b.checked > now() - %s""",
            (FRESH,),
        ).fetchone()
    )
