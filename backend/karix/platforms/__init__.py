"""Places where creators publish.

A platform is a module with `search`, `profiles`, `link` and `verify`. Nothing
outside of this package knows how a particular platform works. The key of a
platform is a secret of the same name.
"""

from datetime import UTC, datetime, timedelta

from karix import queue, secrets
from karix.platforms import youtube
from karix.platforms.youtube import PlatformError

PLATFORMS = {"youtube": youtube}


def key(conn, platform: str) -> str:
    value = secrets.read(conn, platform)
    if not value:
        raise PlatformError("Brakuje klucza YouTube. Dodaj go w Ustawieniach.", setup=True)
    return value


def later(exc: PlatformError) -> queue.Later:
    """When to try again after a problem."""
    pause = timedelta(minutes=10 if exc.setup else 3)
    return queue.Later(exc.until or datetime.now(UTC) + pause, str(exc))
