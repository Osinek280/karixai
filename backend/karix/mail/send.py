"""The only way out for mail to creators."""

from collections.abc import Callable

from karix.queue import task

# Called right before a message of this kind is sent: check(conn, conversation, message).
# Returns None when it may go, or the reason to hold it, and then asks again later.
CHECKS: dict[str, Callable] = {}


def check(kind: str):
    def register(function):
        CHECKS[kind] = function
        return function

    return register


@task("mail.send", lane="mail")
def run():
    """Send everything that is due."""
