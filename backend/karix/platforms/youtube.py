"""YouTube Data API v3."""

import os
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import httpx2

URL = os.environ.get("YOUTUBE_URL", "https://www.googleapis.com/youtube/v3")


class PlatformError(Exception):
    """`setup` means that the user must act, `until` tells when a limit is renewed."""

    def __init__(self, message, setup=False, until: datetime | None = None):
        super().__init__(message)
        self.setup = setup
        self.until = until


def quota_renewal(now: datetime | None = None) -> datetime:
    """Quotas are renewed at midnight Pacific time. A few minutes are added."""
    pacific = ZoneInfo("America/Los_Angeles")
    now = (now or datetime.now(pacific)).astimezone(pacific)
    tomorrow = (now + timedelta(days=1)).replace(hour=0, minute=5, second=0, microsecond=0)
    return tomorrow


def call(key: str, resource: str, **params) -> dict:
    try:
        response = httpx2.get(
            f"{URL}/{resource}",
            params=params,
            # In a header, so the key never lands in a log with the address.
            headers={"X-goog-api-key": key},
            timeout=30,
        )
    except httpx2.HTTPError as exc:
        raise PlatformError("YouTube nie odpowiada. Spróbuj ponownie później.") from exc
    if response.status_code == 200:
        return response.json()
    try:
        error = response.json()["error"]
        reasons = {e.get("reason") for e in error.get("errors", [])}
        reasons |= {d.get("reason") for d in error.get("details", [])}
        message = str(error.get("message", ""))
    except (ValueError, KeyError, TypeError, AttributeError):
        reasons, message = set(), ""
    if reasons & {"quotaExceeded", "dailyLimitExceeded"} or (
        response.status_code == 429 and "per day" in message
    ):
        raise PlatformError(
            "Dzienny limit YouTube jest wyczerpany. Odnowi się około 9:00.",
            until=quota_renewal(),
        )
    if response.status_code == 404:
        raise LookupError(resource)
    if reasons & {"keyInvalid", "API_KEY_INVALID", "badRequest"} and "key" in message.lower():
        raise PlatformError("Google odrzuciło klucz YouTube. Skopiuj go ponownie.", setup=True)
    if reasons & {"accessNotConfigured", "SERVICE_DISABLED"}:
        raise PlatformError(
            "W projekcie Google Cloud nie włączono YouTube Data API v3.", setup=True
        )
    if reasons & {
        "API_KEY_SERVICE_BLOCKED",
        "API_KEY_IP_ADDRESS_BLOCKED",
        "API_KEY_HTTP_REFERRER_BLOCKED",
        "ipRefererBlocked",
    }:
        raise PlatformError(
            "Ograniczenia klucza nie pozwalają na użycie z tej aplikacji. Zmień je w Google Cloud.",
            setup=True,
        )
    raise PlatformError("YouTube odrzucił zapytanie. Spróbuj ponownie później.")


def verify(key: str):
    """The cheapest request there is: one unit out of ten thousand a day."""
    call(key, "i18nLanguages", part="id")
