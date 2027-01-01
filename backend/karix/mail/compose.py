"""The text of a mail: an offer with its variables filled in, and the footer.

The preview and the real mail are both made here, so they cannot differ.
"""

import re

# A variable and the name of the data it needs.
VARIABLES = {
    "kanał": "nazwa kanału",
    "produkt": "nazwa produktu",
    "opis": "opis produktu",
    "platforma": "platforma produktu",
    "strona": "strona produktu",
    "zwiastun": "zwiastun",
}
PATTERN = re.compile(r"\{\s*([^{}\n]{1,40}?)\s*\}")


def unknown(template: str) -> list[str]:
    return sorted({n for n in PATTERN.findall(template) if n.lower() not in VARIABLES})


def values(product, channel: str) -> dict[str, str]:
    return {
        "kanał": " ".join(channel.split()),
        "produkt": product["name"],
        "opis": product["description"],
        "platforma": product["platform"],
        "strona": product["url"],
        "zwiastun": product["trailer"],
    }


def fill(template: str, data: dict[str, str]) -> tuple[str, set[str]]:
    """The text, and the names of the data that it needs but that are empty."""
    missing = set()

    def put(match):
        name = match.group(1).lower()
        value = data.get(name, "").strip()
        if not value:
            missing.add(VARIABLES.get(name, match.group(0)))
        return value or match.group(0)

    # One pass: braces inside of a value are never treated as another variable.
    return PATTERN.sub(put, template).strip(), missing


def with_footer(text: str, footer: str) -> str:
    return f"{text.strip()}\n\n{footer.strip()}" if footer.strip() else text.strip()


def offer_mail(product, body: str, channel: str, footer: str) -> dict:
    data = values(product, channel)
    subject, no_subject = fill(product["subject"], data)
    text, no_text = fill(body, data)
    return {
        "subject": " ".join(subject.split()),
        "text": with_footer(text, footer),
        "missing": sorted(no_subject | no_text),
    }
