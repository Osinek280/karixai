"""The user's own mailbox: signing in over SMTP and IMAP, and readable errors.

Gmail works with an app password. Connections without encryption are not supported.
"""

import imaplib
import os
import smtplib
import socket
import ssl
from contextlib import suppress
from dataclasses import dataclass

from karix import secrets
from karix.errors import UserError

TIMEOUT = 20
GMAIL = {
    "smtp_host": "smtp.gmail.com",
    "smtp_port": 465,
    "smtp_security": "ssl",
    "imap_host": "imap.gmail.com",
    "imap_port": 993,
    "imap_security": "ssl",
}


class MailError(UserError):
    """The mailbox cannot be used. `auth` means that the sign-in was refused."""

    def __init__(self, message, auth=False):
        super().__init__(message, 502)
        self.auth = auth


@dataclass(frozen=True)
class Account:
    kind: str
    sender: str
    email: str
    login: str
    password: str
    smtp_host: str
    smtp_port: int
    smtp_security: str
    imap_host: str
    imap_port: int
    imap_security: str


def saved(conn) -> Account | None:
    row = conn.execute("SELECT * FROM mail_account").fetchone()
    password = secrets.read(conn, "mail")
    if not row or password is None:
        return None
    fields = {k: v for k, v in row.items() if k not in ("id", "problem", "checked")}
    return Account(**fields, password=password)


def _tls():
    # An additional certificate authority is only needed for a private mail server.
    context = ssl.create_default_context()
    if extra := os.environ.get("MAIL_CA_FILE"):
        context.load_verify_locations(extra)
    return context


def explain(exc: Exception, account: Account, side: str) -> MailError:
    """Turn a technical error into what the user can do about it."""
    host = account.smtp_host if side == "smtp" else account.imap_host
    port = account.smtp_port if side == "smtp" else account.imap_port
    what = "wysyłki (SMTP)" if side == "smtp" else "odbierania (IMAP)"
    if isinstance(exc, smtplib.SMTPAuthenticationError | imaplib.IMAP4.error) and not isinstance(
        exc, imaplib.IMAP4.abort
    ):
        if account.kind == "gmail":
            return MailError(
                "Gmail odrzucił logowanie. Wpisz hasło aplikacji (16 znaków), a nie zwykłe hasło do konta.",
                auth=True,
            )
        return MailError(
            f"Serwer {what} odrzucił logowanie. Sprawdź login i hasło.",
            auth=True,
        )
    if isinstance(exc, UnicodeError):
        return MailError("Login lub hasło zawiera znaki, których serwery poczty nie obsługują.")
    if isinstance(exc, socket.gaierror):
        return MailError(f"Nie ma serwera {host}. Sprawdź adres serwera {what}.")
    if isinstance(exc, ssl.SSLCertVerificationError):
        return MailError(
            f"Certyfikat serwera {host} jest nieprawidłowy. Sprawdź adres serwera {what}."
        )
    if isinstance(exc, ssl.SSLError | smtplib.SMTPNotSupportedError):
        return MailError(
            f"Serwer {host} nie przyjął szyfrowania na porcie {port}. Sprawdź port i szyfrowanie serwera {what}."
        )
    if isinstance(exc, TimeoutError | ConnectionError):
        return MailError(
            f"Serwer {host} nie odpowiada na porcie {port}. Sprawdź port serwera {what}."
        )
    return MailError(f"Nie udało się połączyć z serwerem {what}. Spróbuj ponownie później.")


def open_smtp(account: Account) -> smtplib.SMTP:
    """A signed-in connection. Raises MailError; nothing was sent in that case."""
    client = None
    try:
        where = (account.smtp_host, account.smtp_port)
        if account.smtp_security == "ssl":
            client = smtplib.SMTP_SSL(*where, timeout=TIMEOUT, context=_tls())
        else:
            client = smtplib.SMTP(*where, timeout=TIMEOUT)
            client.starttls(context=_tls())
        client.login(account.login, account.password)
        return client
    except (OSError, UnicodeError, smtplib.SMTPException) as exc:
        if client:
            client.close()
        raise explain(exc, account, "smtp") from exc


def open_imap(account: Account) -> imaplib.IMAP4:
    client = None
    try:
        where = (account.imap_host, account.imap_port)
        if account.imap_security == "ssl":
            client = imaplib.IMAP4_SSL(*where, timeout=TIMEOUT, ssl_context=_tls())
        else:
            client = imaplib.IMAP4(*where, timeout=TIMEOUT)
            client.starttls(_tls())
        # Spaces and quotes in a password must reach the server as they are.
        client.login(account.login, account.password)
        return client
    except (OSError, UnicodeError, imaplib.IMAP4.error) as exc:
        if client:
            client.shutdown()
        raise explain(exc, account, "imap") from exc


def verify(account: Account):
    """Sign in to both servers and leave. Sends nothing and changes no mail."""
    client = open_smtp(account)
    with suppress(OSError, smtplib.SMTPException):
        client.quit()
    client = open_imap(account)
    try:
        try:
            status, _ = client.select("INBOX", readonly=True)
        except (OSError, imaplib.IMAP4.error) as exc:
            raise explain(exc, account, "imap") from exc
        if status != "OK":
            raise MailError("Logowanie działa, ale nie da się odczytać folderu odebranych.")
    finally:
        with suppress(OSError, imaplib.IMAP4.error):
            client.logout()
