"""Logins that were checked a moment ago, kept in Redis so the next request need not ask the database again.

Only a login that is in order gets in: not expired, not blocked, no new password owed, and extended just before.
What is kept is the hash of the session id and the user id, for LOGIN_CACHE_SECONDS (default 30, 0 = off). The
database stays the truth: whatever is not found here is looked up there, so without Redis everything works as before.

Ending a login (logout, new password, block, account deleted) comes after the change in the database. It leaves a mark
that outlives every copy, so a request that read the database just before cannot put the login back. When Redis
does not answer at that moment, this process remembers it itself; another process may accept the login until its copy
ends, LOGIN_CACHE_SECONDS at most.

Whether someone is an administrator is never kept here: a right that was taken away ends at once.
"""

import os
import threading
import time

import redis_store
from common import resilience

MARK_EXTRA_SECONDS = 60  # longer than a request can wait between its look at the database and `remember`

_GET = """
local user = redis.call('GET', 'login:session:' .. ARGV[1])
if not user or redis.call('EXISTS', 'login:ended-user:' .. user) == 1 then return false end
return user
"""

_PUT = """
if redis.call('EXISTS', 'login:ended:' .. ARGV[1], 'login:ended-user:' .. ARGV[2]) > 0 then return 0 end
redis.call('SET', 'login:session:' .. ARGV[1], ARGV[2], 'PX', ARGV[3])
return 1
"""



class _Counted(resilience.TTLCache):
    """Holds nothing: the hits and misses the System page shows."""

    def count(self, hit: bool) -> None:
        with self._lock:
            self.hits += hit
            self.misses += not hit


_counted = resilience.count_cache(_Counted("logins", 0, 0))
_lock = threading.Lock()
_untold: dict[str, float] = {}  # logins and users whose end Redis did not hear of -> until when that matters


def seconds() -> float:
    try:
        return max(0.0, float(os.getenv("LOGIN_CACHE_SECONDS", "30")))
    except ValueError:
        return 30.0


def on() -> bool:
    return seconds() > 0 and bool(redis_store.url())


def _is_untold(*names: str) -> bool:
    now = time.monotonic()

    with _lock:
        return any(_untold.get(name, 0) > now for name in names)


def user_of(session_id: str) -> str | None:
    """The user of a login that was checked a moment ago, or None: then the database has to say."""

    if not on():
        return None

    found = redis_store.call("login_get", lambda client: client.register_script(_GET)(args=[session_id]))
    user_id = found.decode() if isinstance(found, bytes) else found
    known = bool(user_id) and not _is_untold(session_id, user_id)
    _counted.count(known)

    return user_id if known else None


def remember(session_id: str, user_id: str, at_most: float) -> None:
    """Call it only right after the database said that the login is in order."""

    keep = min(seconds(), at_most)

    if keep > 0 and not _is_untold(session_id, user_id):
        redis_store.call("login_put", lambda client: client.register_script(_PUT)(args=[session_id, user_id, round(keep * 1000)]))


def _end(key: str, name: str, *copies: str) -> None:
    if not redis_store.url():
        return

    def mark(client):
        with client.pipeline(transaction=True) as steps:
            steps.set(key, 1, px=round((seconds() + MARK_EXTRA_SECONDS) * 1000))
            for copy in copies:
                steps.delete(copy)
            return steps.execute()

    if redis_store.call("login_end", mark) is None:
        now = time.monotonic()

        with _lock:
            for old in [one for one, until in _untold.items() if until <= now]:
                del _untold[old]

            _untold[name] = now + seconds() + MARK_EXTRA_SECONDS


def end_session(session_id: str) -> None:
    _end(f"login:ended:{session_id}", session_id, f"login:session:{session_id}")


def end_user(user_id: str) -> None:
    """Every login of the user. A new one works at once; for a minute or so the database is asked about it."""

    _end(f"login:ended-user:{user_id}", user_id)
