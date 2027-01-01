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
    if response.status_code == 404 and resource == "playlistItems":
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


def search(key, phrase, source, page=None, language=None, since=None) -> tuple[list[str], str]:
    """Channel ids in the order of relevance and the next page. Costs one of 100 daily searches."""
    params = {"part": "snippet", "type": source, "q": phrase, "maxResults": 50}
    if page:
        params["pageToken"] = page
    if language:
        params["relevanceLanguage"] = language
    if since and source == "video":
        params["publishedAfter"] = since.strftime("%Y-%m-%dT%H:%M:%SZ")
    answer = call(key, "search", **params)
    ids = [item["snippet"]["channelId"] for item in answer.get("items", []) if "snippet" in item]
    return list(dict.fromkeys(ids)), answer.get("nextPageToken") or ""


VIDEOS = 10


def profiles(key, ids: list[str]) -> list[dict]:
    """Up to 50 channels with their latest videos. Channels that do not exist are left out."""
    answer = call(
        key,
        "channels",
        part="snippet,statistics,contentDetails",
        id=",".join(ids),
        maxResults=50,
    )
    channels = answer.get("items", [])
    latest = {}
    for channel in channels:
        uploads = channel.get("contentDetails", {}).get("relatedPlaylists", {}).get("uploads")
        latest[channel["id"]] = _uploads(key, uploads) if uploads else []
    wanted = [video for videos in latest.values() for video in videos]
    videos = {}
    for start in range(0, len(wanted), 50):
        answer = call(key, "videos", part="snippet", id=",".join(wanted[start : start + 50]))
        for item in answer.get("items", []):
            snippet = item["snippet"]
            if snippet.get("liveBroadcastContent") == "upcoming":
                continue  # Announced, not published.
            videos[item["id"]] = {
                "id": item["id"],
                "title": snippet.get("title", ""),
                "description": snippet.get("description", ""),
                "published": snippet["publishedAt"],
                "language": _language(snippet.get("defaultAudioLanguage")),
            }
    return [_profile(c, [videos[v] for v in latest[c["id"]] if v in videos]) for c in channels]


def _uploads(key, playlist):
    try:
        answer = call(
            key, "playlistItems", part="contentDetails", playlistId=playlist, maxResults=VIDEOS
        )
    except LookupError:  # A channel without any video has no such list.
        return []
    return [item["contentDetails"]["videoId"] for item in answer.get("items", [])]


def _language(code: str | None) -> str:
    short = (code or "").split("-")[0].lower()
    return "" if short in ("zxx", "und") else short


def _profile(channel, videos):
    snippet, statistics = channel["snippet"], channel.get("statistics", {})
    hidden = statistics.get("hiddenSubscriberCount") or "subscriberCount" not in statistics
    pictures = snippet.get("thumbnails", {})
    picture = pictures.get("medium") or pictures.get("default") or {}
    videos.sort(key=lambda v: v["published"], reverse=True)
    return {
        "external_id": channel["id"],
        "name": snippet.get("title", ""),
        "handle": snippet.get("customUrl", ""),
        "avatar": picture.get("url", ""),
        "description": snippet.get("description", ""),
        "country": snippet.get("country", ""),
        "subscribers": None if hidden else int(statistics["subscriberCount"]),
        "videos": videos,
    }


def link(external_id: str) -> str:
    return f"https://www.youtube.com/channel/{external_id}"
