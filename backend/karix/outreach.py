"""The link between an evaluation and a conversation.

Called inside of the transaction that changed something. Each function decides on
its own whether there is anything to do and can be called any number of times.
"""


def consider(conn, evaluation_id: int):
    """Start a conversation with a creator that fits, or withdraw one not sent yet."""


def consider_creator(conn, creator_id: int):
    """The same for all products, after an address was added, accepted or rejected."""
    for row in conn.execute(
        "SELECT id FROM evaluations WHERE creator_id = %s ORDER BY id", (creator_id,)
    ).fetchall():
        consider(conn, row["id"])


def product_removed(conn, product_id: int):
    """Close the conversations of a removed product and cancel what was not sent."""
