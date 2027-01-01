import re
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter
from pydantic import AfterValidator, Field, SecretStr

from karix import ai, secrets
from karix.db import transaction
from karix.errors import NotFound, UserError
from karix.forms import Model
from karix.mail import account as mail
from karix.platforms import youtube

router = APIRouter(prefix="/api/settings")

EMAIL = re.compile(
    r"[a-z0-9_](?:[a-z0-9._%+-]*[a-z0-9_%+-])?@(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,24}",
    re.IGNORECASE,
)


def valid_email(value: str) -> str:
    value = value.strip().lower()
    if not EMAIL.fullmatch(value) or ".." in value:
        raise ValueError("Wpisz poprawny adres e-mail.")
    return value


def one_line(value: str) -> str:
    # A line break in a header of a mail could add another header.
    return " ".join(value.split())


def host(value: str) -> str:
    value = value.strip().lower().rstrip(".")
    label = r"[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?"
    if len(value) > 253 or not re.fullmatch(rf"{label}(\.{label})*", value):
        raise ValueError("Wpisz sam adres serwera, np. poczta.example.com.")
    return value


Email = Annotated[str, AfterValidator(valid_email)]
# An empty text removes the address.
OptionalEmail = Annotated[str, AfterValidator(lambda v: valid_email(v) if v.strip() else "")]
Host = Annotated[str, AfterValidator(host)]
Port = Annotated[int, Field(ge=1, le=65535)]
Security = Literal["ssl", "starttls"]


class Footer(Model):
    footer: str = Field(max_length=5000)


class Notify(Model):
    email: OptionalEmail


class Limit(Model):
    dollars: Annotated[Decimal, Field(ge=0, le=100_000)] | None


class Key(Model):
    key: SecretStr = Field(max_length=500)


class MailAccount(Model):
    kind: Literal["gmail", "custom"]
    sender: Annotated[str, AfterValidator(one_line)] = Field(max_length=200)
    email: Email
    password: SecretStr | None = Field(None, max_length=500)
    login: str = Field("", max_length=300)
    smtp_host: Host | None = None
    smtp_port: Port = 465
    smtp_security: Security = "ssl"
    imap_host: Host | None = None
    imap_port: Port = 993
    imap_security: Security = "ssl"


@router.get("")
def read():
    with transaction() as conn:
        row = conn.execute("SELECT * FROM settings").fetchone()
        account = conn.execute("SELECT * FROM mail_account").fetchone()
        keys = {
            k["name"]: {"hint": k["hint"], "problem": k["problem"], "checked": k["checked"]}
            for k in conn.execute("SELECT * FROM secrets WHERE name <> 'mail'")
        }
        for name in keys:
            if secrets.read(conn, name) is None:
                keys[name]["problem"] = "Nie da się odczytać zapisanego klucza. Wklej go ponownie."
        if account:
            account.pop("id")
            if secrets.read(conn, "mail") is None:
                account["problem"] = "Nie da się odczytać zapisanego hasła. Wpisz je ponownie."
        spent = ai.spent(conn)
    return {
        "footer": row["footer"],
        "notify_email": row["notify_email"],
        "ai_limit": row["ai_limit"],
        "ai_spent": round(spent, 4),
        "ai_model": ai.MODEL,
        "mail": account,
        "openai": keys.get("openai"),
        "youtube": keys.get("youtube"),
    }


@router.put("/footer")
def save_footer(body: Footer):
    with transaction() as conn:
        conn.execute("UPDATE settings SET footer = %s", (body.footer,))
    return {"ok": True}


@router.put("/notify")
def save_notify(body: Notify):
    with transaction() as conn:
        conn.execute("UPDATE settings SET notify_email = %s", (body.email,))
    return {"ok": True}


@router.put("/ai-limit")
def save_limit(body: Limit):
    with transaction() as conn:
        conn.execute("UPDATE settings SET ai_limit = %s", (body.dollars,))
    return {"ok": True}


@router.put("/mail")
def save_mail(body: MailAccount):
    """Save the mailbox, but only after signing in to it succeeded."""
    fields = body.model_dump(exclude={"password"})
    if body.kind == "gmail":
        fields |= mail.GMAIL | {"login": body.email}
    elif not body.smtp_host or not body.imap_host:
        raise UserError("Podaj serwer wysyłki (SMTP) i odbierania (IMAP).")
    fields["login"] = fields["login"] or body.email
    fields["sender"] = fields["sender"] or body.email
    password = body.password.get_secret_value() if body.password else ""
    if body.kind == "gmail":
        password = re.sub(r"\s", "", password)  # Google shows it in groups of four.
    with transaction() as conn:
        old = mail.saved(conn)
    if not password:
        # The saved password must never be sent to a server it was not meant for.
        same = old and all(
            getattr(old, name) == fields[name] for name in ("login", "smtp_host", "imap_host")
        )
        if not same:
            raise UserError("Wpisz hasło do tej skrzynki.")
        password = old.password
    account = mail.Account(**fields, password=password)
    mail.verify(account)
    columns = list(fields)
    with transaction() as conn:
        conn.execute("DELETE FROM mail_account")
        conn.execute(
            f"INSERT INTO mail_account({', '.join(columns)}) "
            f"VALUES ({', '.join(['%s'] * len(columns))})",
            [fields[c] for c in columns],
        )
        secrets.save(conn, "mail", password)
        conn.execute("UPDATE settings SET hold_until = NULL")
    return {"ok": True}


@router.post("/mail/check")
def check_mail():
    with transaction() as conn:
        account = mail.saved(conn)
    if not account:
        raise NotFound("Najpierw podłącz skrzynkę.")
    problem = None
    try:
        mail.verify(account)
    except mail.MailError as exc:
        problem = str(exc)
    with transaction() as conn:
        conn.execute("UPDATE mail_account SET problem = %s, checked = now()", (problem,))
        if not problem:
            conn.execute("UPDATE settings SET hold_until = NULL")
    return {"problem": problem}


@router.delete("/mail")
def remove_mail():
    with transaction() as conn:
        conn.execute("DELETE FROM mail_account")
        conn.execute("DELETE FROM secrets WHERE name = 'mail'")
    return {"ok": True}


KeyName = Literal["openai", "youtube"]


def verify_key(name: str, key: str) -> str | None:
    """Check a key. Returns a problem that leaves the key itself good.

    Raises UserError when the key was refused or could not be checked at all.
    """
    try:
        ai.verify(key) if name == "openai" else youtube.verify(key)
    except ai.AIError as exc:
        if exc.recognized:
            return str(exc) if exc.setup else None
        raise UserError(str(exc), 502) from exc
    except youtube.PlatformError as exc:
        if exc.until:  # A used up daily limit says nothing bad about the key.
            return None
        raise UserError(str(exc), 502) from exc
    return None


@router.put("/keys/{name}")
def save_key(name: KeyName, body: Key):
    from karix import replies  # It needs this module too.

    key = body.key.get_secret_value().strip()
    if not re.fullmatch(r"[\x21-\x7e]{20,}", key):
        raise UserError("To nie wygląda na cały klucz. Skopiuj go ponownie.")
    problem = verify_key(name, key)
    with transaction() as conn:
        secrets.save(conn, name, key, key[-4:], problem)
        if name == "openai" and not problem:
            replies.resume(conn)
    return {"problem": problem}


@router.post("/keys/{name}/check")
def check_key(name: KeyName):
    with transaction() as conn:
        key = secrets.read(conn, name)
    if not key:
        raise NotFound("Najpierw wklej klucz.")
    try:
        problem = verify_key(name, key)
    except UserError as exc:
        problem = str(exc)
    secrets.note_problem(name, problem)
    return {"problem": problem}


@router.delete("/keys/{name}")
def remove_key(name: KeyName):
    with transaction() as conn:
        conn.execute("DELETE FROM secrets WHERE name = %s", (name,))
    return {"ok": True}
