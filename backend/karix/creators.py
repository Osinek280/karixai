"""Creators and their addresses, independent of any product."""

from psycopg.types.json import Jsonb

from karix import platforms
from karix.db import transaction
from karix.emails import gather
from karix.queue import task

KEPT_TEXT = 1500  # Characters of a video description, enough for the evaluation.


def save(conn, platform: str, profile: dict) -> int:
    videos = profile["videos"]
    row = conn.execute(
        """INSERT INTO creators(platform, external_id, name, handle, avatar, description, country,
            subscribers, latest, videos)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT(platform, external_id) DO UPDATE SET name = excluded.name,
            handle = excluded.handle, avatar = excluded.avatar,
            description = excluded.description, country = excluded.country,
            subscribers = excluded.subscribers, latest = excluded.latest,
            videos = excluded.videos, fetched = now(), gone = false, expired = false
        RETURNING id""",
        (
            platform,
            profile["external_id"],
            profile["name"],
            profile["handle"],
            profile["avatar"],
            profile["description"],
            profile["country"],
            profile["subscribers"],
            videos[0]["published"] if videos else None,
            Jsonb([v | {"description": v["description"][:KEPT_TEXT]} for v in videos]),
        ),
    ).fetchone()
    # Searched for in the whole texts: an address usually stands at the end.
    found = gather(profile["description"], videos)
    conn.execute(
        """DELETE FROM contacts WHERE creator_id = %s AND accepted IS NULL
        AND source <> 'wpisany ręcznie' AND email <> ALL(%s)""",
        (row["id"], [c["email"] for c in found]),
    )
    for contact in found:
        conn.execute(
            """INSERT INTO contacts(creator_id, email, business, certain, reason, source)
            VALUES (%s, %s, %s, %s, %s, %s)
            ON CONFLICT(creator_id, email) DO UPDATE SET business = excluded.business,
                certain = excluded.certain, reason = excluded.reason, source = excluded.source
            WHERE contacts.source <> 'wpisany ręcznie'""",
            (
                row["id"],
                contact["email"],
                contact["business"],
                contact["certain"],
                contact["reason"],
                contact["source"],
            ),
        )
    return row["id"]


# A certain or accepted address comes first, then a business one.
USABLE = "coalesce(accepted, certain)"


def contacts(conn, creator_id: int) -> list[dict]:
    return conn.execute(
        f"""SELECT *, {USABLE} AS usable FROM contacts WHERE creator_id = %s
        ORDER BY {USABLE} DESC, accepted DESC NULLS LAST,
            source = 'opis kanału' DESC, business DESC, id""",
        (creator_id,),
    ).fetchall()


def clear(conn, ids, gone: bool):
    """Forget what the platform said. The name stays, so the history is readable.

    `gone` means that the channel does not exist, otherwise it will be fetched again.
    """
    conn.execute(
        """UPDATE creators SET description = '', videos = '[]', subscribers = NULL, latest = NULL,
            avatar = '', country = '', gone = %s, expired = %s WHERE id = ANY(%s)""",
        (gone, not gone, ids),
    )


@task("creators.refresh", lane="search")
def refresh():
    """Platform data may be kept for 30 days. Refresh it earlier, or clear it."""
    for name, platform in platforms.PLATFORMS.items():
        while True:
            with transaction() as conn:
                rows = conn.execute(
                    """SELECT id, external_id FROM creators WHERE platform = %s AND NOT gone
                    AND (expired OR fetched < now() - interval '25 days')
                    ORDER BY fetched LIMIT 50""",
                    (name,),
                ).fetchall()
            if not rows:
                break
            try:
                with transaction() as conn:
                    key = platforms.key(conn, name)
                profiles = platform.profiles(key, [r["external_id"] for r in rows])
            except platforms.PlatformError as exc:
                with transaction() as conn:
                    old = conn.execute(
                        """SELECT id FROM creators WHERE platform = %s AND NOT gone
                        AND NOT expired AND fetched < now() - interval '29 days'""",
                        (name,),
                    ).fetchall()
                    clear(conn, [r["id"] for r in old], gone=False)
                raise platforms.later(exc) from exc
            found = {p["external_id"]: p for p in profiles}
            with transaction() as conn:
                for profile in profiles:
                    save(conn, name, profile)
                clear(conn, [r["id"] for r in rows if r["external_id"] not in found], gone=True)


def fetch_again(creator) -> dict:
    """The creator with the present data of the platform."""
    name = creator["platform"]
    with transaction() as conn:
        key = platforms.key(conn, name)
    profiles = platforms.PLATFORMS[name].profiles(key, [creator["external_id"]])
    with transaction() as conn:
        if profiles:
            save(conn, name, profiles[0])
        else:
            clear(conn, [creator["id"]], gone=True)
        return conn.execute("SELECT * FROM creators WHERE id = %s", (creator["id"],)).fetchone()
