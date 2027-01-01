"""Finding addresses in descriptions written by people.

Missing an address costs little. Writing to a wrong person costs a lot, so an
address is certain only when nothing around it raises a doubt.
"""

import re
import unicodedata
from dataclasses import dataclass

COUNTRIES = """ac ad ae af ag ai al am ao aq ar as at au aw ax az ba bb bd be bf bg bh bi bj bm bn
bo br bs bt bw by bz ca cc cd cf cg ch ci ck cl cm cn co cr cu cv cw cx cy cz de dj dk dm do dz ec
ee eg er es et eu fi fj fk fm fo fr ga gd ge gf gg gh gi gl gm gn gp gq gr gs gt gu gw gy hk hm hn
hr ht hu id ie il im in io iq ir is it je jm jo jp ke kg kh ki km kn kp kr kw ky kz la lb lc li lk
lr ls lt lu lv ly ma mc md me mg mh mk ml mm mn mo mp mq mr ms mt mu mv mw mx my mz na nc ne nf ng
ni nl no np nr nu nz om pa pe pf pg ph pk pl pm pn pr ps pt pw py qa re ro rs ru rw sa sb sc sd se
sg sh si sk sl sm sn so sr ss st su sv sx sy sz tc td tf tg th tj tk tl tm tn to tr tt tv tw tz ua
ug uk us uy uz va vc ve vg vi vn vu wf ws ye yt za zm zw"""
COMMON = "com net org info biz eu pl gg tv me io co de uk fr es it nl cz sk ua"
OTHER = """edu gov mil int name pro mobi jobs travel museum aero coop cat asia tel post xyz online
site store shop app dev studio agency media games game gaming live video film music art design blog
club life world today news digital network team email social click link space website tech cloud
software solutions group company business marketing productions pictures photography photos zone fun
top vip page one global center company events house works tools cafe restaurant fitness yoga run
fans rocks ninja guru expert academy school education training support services systems ltd gmbh
inc llc ventures partners capital finance money city berlin london wien moscow tokyo nyc paris
audio band show stream streaming tube watch movie theater beer wine pub bar food kitchen recipes
garden farm green earth eco bike cars auto camera graphics ink gallery market deals sale"""
TLDS = set(f"{COUNTRIES} {COMMON} {OTHER}".split())
FILES = {"png", "jpg", "jpeg", "gif", "webp", "svg", "mp4", "mp3", "pdf", "zip", "html", "js"}

ADDRESS = re.compile(
    r"([A-Za-z0-9](?:[A-Za-z0-9._%+'-]*[A-Za-z0-9_+-])?)@"
    r"((?:[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?\.)+[A-Za-z]{2,24})"
)
AT = r"(?:\s*[\[({<]\s*(?:at|małpa|malpa|@)\s*[\])}>]\s*|\s+(?:małpa|malpa)\s+|\s+@\s+|@\s+)"
DOT = r"(?:\s*[\[({<]\s*(?:dot|kropka|\.)\s*[\])}>]\s*|\s+(?:dot|kropka)\s+|\.)"
LABEL = r"[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?"
HIDDEN = re.compile(
    rf"(?<![\w.%+-])([A-Za-z0-9][A-Za-z0-9._%+-]*){AT}({LABEL}(?:{DOT}{LABEL})+)", re.IGNORECASE
)

BUSINESS = re.compile(
    r"wsp[oó][lł]prac|biznes|business|reklam|sponsor|collab|partner|promo|inquir|enquir|ofert"
    r"|marketing|booking|management|menad[zż]|manag|komerc|\bpr\b|media",
    re.IGNORECASE,
)
SOMEONE_ELSE = re.compile(
    r"muzyk|music|song|utw[oó]r|grafik|artwork|graphic|monta[zż]|edit|miniatur|thumbnail|intro"
    r"|licen|copyright|prawa autorskie|donat|wp[lł]at|paypal|napiwk|tip\b|sklep|wydawc|publisher"
    r"|producent|lektor|t[lł]umacz|kursu?\b|zamówie",
    re.IGNORECASE,
)
PRIVATE = re.compile(
    r"\b(?:personal|private|prywatn\w*|fan ?mail)\b|dla (?:widz[oó]w|fan[oó]w)", re.IGNORECASE
)
NEVER = re.compile(r"^(?:no-?_?reply|do-?not-?reply|mailer-daemon|postmaster)$")
TRAP = re.compile(r"no_?-?spam|usu[nń]|remove|delete|twoj|your|imi[eę]", re.IGNORECASE)
GLUED = re.compile(r"^(?:e-?mail|mail|kontakt|contact|adres)(?=[a-z]{3,})", re.IGNORECASE)
REAL_WORDS = re.compile(r"^(?:mail(?:er|ing|box|owy|owe)|kontaktow)", re.IGNORECASE)


@dataclass(frozen=True)
class Found:
    email: str
    business: bool
    doubt: str = ""  # Empty for a certain address.


def clean(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    return "".join(c for c in text if unicodedata.category(c) != "Cf")


def _domain(domain: str) -> tuple[str | None, str]:
    """The domain without what was glued to it, and a doubt."""
    labels = domain.split(".")
    last = labels[-1]
    if last.lower() in TLDS:
        return domain, ""
    if last.lower() in FILES:
        return None, ""
    if len(labels) > 2 and labels[-2].lower() in TLDS and last[0].isupper():
        return ".".join(labels[:-1]), "Adres jest sklejony z dalszym tekstem"
    # A capital letter after a small one shows where the next word starts.
    parts = re.match(r"([a-z]+)(?=[A-Z])", last)
    if parts and parts[1] in TLDS:
        return ".".join([*labels[:-1], parts[1]]), "Adres jest sklejony z dalszym tekstem"
    for end in range(min(len(last) - 3, 6), 1, -1):
        if last[:end].lower() in COMMON.split():
            return (
                ".".join([*labels[:-1], last[:end]]),
                "Adres jest sklejony z dalszym tekstem",
            )
    return domain, "Nietypowe zakończenie adresu"


def _context(text: str, start: int) -> str:
    """The words that introduce the address: its line, or the one above it."""
    lines = text[:start].split("\n")
    here = lines[-1]
    if not re.search(r"\w{2}", here) and len(lines) > 1:
        above = [line for line in lines[:-1] if line.strip()]
        here = above[-1] if above else ""
    return here[-120:]


def _check(text, match, email_start, local, domain) -> tuple[str | None, str]:
    before, after = text[:email_start], text[match.end() :]
    token = re.split(r"\s", before)[-1]
    if "://" in token or before.endswith(("@", "/")):
        return None, ""  # A link or a profile, not an address.
    if ".." in local or NEVER.match(local.lower()):
        return None, ""
    domain, doubt = _domain(domain)
    if domain is None:
        return None, ""
    if (before and (before[-1].isalnum() or before[-1] in "._%+'")) or after[:1].isalnum():
        doubt = doubt or "Adres jest sklejony z innym tekstem"
    elif after.startswith(("/", "@", "_")):
        doubt = doubt or "Dalszy ciąg adresu jest niejasny"
    if GLUED.match(local) and not REAL_WORDS.match(local):
        doubt = doubt or "Początek adresu może być sklejony z innym słowem"
    if TRAP.search(local):
        doubt = doubt or "Adres może zawierać dopisek do usunięcia"
    return f"{local}@{domain}".lower(), doubt


def find(text: str) -> list[Found]:
    text = clean(text)
    found: dict[str, Found] = {}

    def add(email, doubt, start):
        context = _context(text, start)
        business = bool(BUSINESS.search(context) or BUSINESS.search(email.split("@")[0]))
        if not business and SOMEONE_ELSE.search(context):
            doubt = doubt or "Adres może należeć do kogoś innego, np. autora muzyki lub montażu"
        if not business and PRIVATE.search(context):
            doubt = doubt or "Adres jest podany jako prywatny lub dla widzów"
        old = found.get(email)
        if old is None or (old.doubt and not doubt):
            found[email] = Found(email, business or bool(old and old.business), doubt)

    taken = []
    for match in ADDRESS.finditer(text):
        taken.append(match.span())
        email, doubt = _check(text, match, match.start(), match[1], match[2])
        if email:
            add(email, doubt, match.start())
    for match in HIDDEN.finditer(text):
        if any(match.start() < end and start < match.end() for start, end in taken):
            continue
        domain = re.sub(DOT, ".", match[2], flags=re.IGNORECASE)
        email, _ = _check(text, match, match.start(), match[1].rstrip("."), domain)
        if email and email.rsplit(".", 1)[1] in TLDS:
            add(email, "Adres był zapisany bez zwykłego znaku @", match.start())
    return list(found.values())


def gather(description: str, videos: list[dict]) -> list[dict]:
    """All addresses of a channel, the best one first."""
    merged: dict[str, dict] = {}
    for place in [None, *videos]:
        for item in find(description if place is None else place["description"]):
            entry = merged.setdefault(
                item.email,
                {"business": False, "doubt": item.doubt, "channel": False, "videos": 0},
            )
            entry["business"] |= item.business
            if place is None:
                # The own description decides, whatever the videos say.
                entry["channel"], entry["doubt"] = True, item.doubt
            else:
                entry["videos"] += 1
                if not entry["channel"] and not item.doubt:
                    entry["doubt"] = ""
    result = []
    for email, entry in merged.items():
        doubt = entry["doubt"]
        if not doubt and not entry["channel"] and entry["videos"] < 2:
            doubt = "Adres jest tylko w opisie jednego filmu"
        result.append(
            {
                "email": email,
                "business": entry["business"],
                "certain": not doubt,
                "reason": doubt,
                "source": "opis kanału" if entry["channel"] else "opisy filmów",
                "order": (
                    bool(doubt),
                    not entry["business"],
                    not entry["channel"],
                    -entry["videos"],
                ),
            }
        )
    result.sort(key=lambda c: c.pop("order"))
    return result
