"""Relay tickets: the proof that a records call belongs to a request a signed-in user is making right now.

The orchestrator issues one ticket for each request it forwards to the retriever on behalf of a
session user, and closes it when that request ends. The retriever sends the ticket back with every
records call; the relay worker looks it up here and uses the ticket's user, never one the retriever names.

A ticket works while its request is open (never longer than MAX_LIFETIME_SECONDS), and for a short
grace after it closes, for work that finishes after the answer (such as indexing a journal entry).
The grace never extends a ticket that has already run out its lifetime. Tickets are random, kept in
memory in this process only, and never logged.

Several orchestrators may run at once. Each has a name of its own (INSTANCE, new at every start), its tickets begin
with it ("<name>.<secret>") and its relay stream carries it, so the retriever sends a call back to the one that knows
the ticket. The name is no secret; no ticket ever has to leave the process that made it.
"""

import secrets
import threading
import time

MAX_LIFETIME_SECONDS = 600.0   # longer than any chat request (the browser gives up after 70 s)
GRACE_SECONDS = 120.0
MAX_PER_USER = 200

INSTANCE = secrets.token_hex(8)

_now = time.monotonic
_lock = threading.Lock()
# ticket -> [user_id, issued_at, closed_at or None]
_tickets: dict[str, list] = {}


def _alive(entry: list, now: float) -> bool:
    _, issued, closed = entry

    if now - issued >= MAX_LIFETIME_SECONDS:
        return False

    return closed is None or now - closed < GRACE_SECONDS


def _purge(now: float) -> None:
    for ticket in [t for t, entry in _tickets.items() if not _alive(entry, now)]:
        del _tickets[ticket]


def issue(user_id: str) -> str:
    """A new ticket for this user. At the cap the oldest ticket of that user is dropped, so a
    user cannot fill the table and the newest request always gets one."""

    now = _now()

    with _lock:
        _purge(now)

        mine = [t for t, entry in _tickets.items() if entry[0] == user_id]
        if len(mine) >= MAX_PER_USER:
            del _tickets[mine[0]]  # dicts keep insertion order: the oldest

        ticket = f"{INSTANCE}.{secrets.token_urlsafe(32)}"
        _tickets[ticket] = [user_id, now, None]

        return ticket


def lookup(ticket: str | None) -> str | None:
    """The user the ticket belongs to, or None when it is unknown, closed past its grace or expired."""

    if not ticket:
        return None

    now = _now()

    with _lock:
        entry = _tickets.get(ticket)

        if entry is None:
            return None

        if not _alive(entry, now):
            del _tickets[ticket]
            return None

        return entry[0]


def close(ticket: str | None) -> None:
    """The request that carried the ticket has ended: it keeps working only for the grace."""

    if not ticket:
        return

    with _lock:
        entry = _tickets.get(ticket)

        if entry is not None and entry[2] is None:
            entry[2] = _now()


def drop_user(user_id: str) -> None:
    """The account is being deleted: what it still has running may not write records any more."""

    with _lock:
        for ticket in [t for t, entry in _tickets.items() if entry[0] == user_id]:
            del _tickets[ticket]


def reset() -> None:
    """For tests."""

    with _lock:
        _tickets.clear()
