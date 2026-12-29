import ipaddress
import math
import os
import threading
import time
from collections import deque
from collections.abc import Callable

from dotenv import load_dotenv

import shared_counts


load_dotenv()


# How often (in calls) to throw away users who have gone quiet
SWEEP_EVERY = 1000


class SlidingWindowRateLimiter:
    """Allow at most `max_events` per `window_seconds` for each key.

    "Sliding" means the window always looks back from right now, so there is
    no moment (like the start of a new minute) where a user can suddenly
    send a double burst.

    Counters live in this process's memory, which a restart empties. A limiter
    with a `shared` name is also counted in Redis (see shared_counts.py), and
    is over its limit when either count says so: the one in Redis outlives a
    restart, the one here goes on when Redis is down. Shared are the limits longer
    than a minute and those on what costs an AI call or an upload. The others only
    stop floods, and each orchestrator can do that by itself.
    """

    def __init__(
        self,
        max_events: int,
        window_seconds: float,
        clock: Callable[[], float] = time.monotonic,
        shared: str = "",
    ) -> None:

        if max_events < 1 or window_seconds <= 0:
            raise ValueError("max_events and window_seconds must be positive")

        self.max_events = max_events
        self.window_seconds = window_seconds
        self._clock = clock
        self.shared = shared  # its name in Redis: change it and the counts start again

        self._events: dict[str, deque[float]] = {}
        self._lock = threading.Lock()
        self._calls = 0

    def allow(self, key: str) -> tuple[bool, float]:
        """Count one event for `key`.

        Returns (True, 0.0) if it is allowed, or (False, seconds_to_wait)
        if the key is over its limit. Blocked attempts are not counted, so
        hammering the limit does not make the wait longer.
        """

        now = self._clock()

        with self._lock:
            self._calls += 1

            if self._calls % SWEEP_EVERY == 0:
                self._sweep(now)

            events = self._events.setdefault(key, deque())

            # Forget events that have left the window
            cutoff = now - self.window_seconds

            while events and events[0] <= cutoff:
                events.popleft()

            if len(events) >= self.max_events:
                # Free again once the oldest event leaves the window
                wait = events[0] + self.window_seconds - now
                return False, max(wait, 0.0)

            events.append(now)

        # Outside the lock: a slow Redis must not hold up the other keys
        answer = self._in_redis(shared_counts.allow, key)

        if answer is None or answer[0]:
            return True, 0.0

        self._take_back(key, now)

        return answer

    def _in_redis(self, ask, key: str):
        return ask(self.shared, key, self.max_events, self.window_seconds) if self.shared else None

    def _take_back(self, key: str, event: float) -> None:
        """Forget one event that was counted here and then refused: blocked attempts are not counted."""

        with self._lock:
            events = self._events.get(key)

            if events and event in events:
                events.remove(event)

            if not events:
                self._events.pop(key, None)

    def check(self, key: str) -> tuple[bool, float]:
        """Like allow(), but counts nothing: is `key` under its limit now?"""

        here = self._check_here(key)

        return (self._in_redis(shared_counts.check, key) or here) if here[0] else here

    def _check_here(self, key: str) -> tuple[bool, float]:
        """check(), by the count in memory."""

        now = self._clock()

        with self._lock:
            events = self._events.get(key)

            if not events:
                return True, 0.0

            cutoff = now - self.window_seconds

            while events and events[0] <= cutoff:
                events.popleft()

            if len(events) >= self.max_events:
                return False, max(events[0] + self.window_seconds - now, 0.0)

            return True, 0.0

    def count(self, key: str) -> int:
        """How many events `key` has in the window now. Counts nothing (for the admin page)."""

        return max(self._count_here(key), self._in_redis(shared_counts.count, key) or 0)

    def _count_here(self, key: str) -> int:
        """count(), by the count in memory."""

        now = self._clock()

        with self._lock:
            events = self._events.get(key)

            if not events:
                return 0

            cutoff = now - self.window_seconds

            while events and events[0] <= cutoff:
                events.popleft()

            return len(events)

    def record(self, key: str) -> None:
        """Count one event for `key` without asking (see check())."""

        with self._lock:
            self._events.setdefault(key, deque()).append(self._clock())

        self._in_redis(shared_counts.record, key)

    def reset(self, key: str) -> None:
        """Forget every event of `key`."""

        with self._lock:
            self._events.pop(key, None)

        if self.shared:
            shared_counts.reset(self.shared, key)

    def _sweep(self, now: float) -> None:
        cutoff = now - self.window_seconds

        quiet = [
            key
            for key, events in self._events.items()
            if not events or events[-1] <= cutoff
        ]

        for key in quiet:
            del self._events[key]


# Chat messages: this many per user in any window of this many seconds
CHAT_RATE_LIMIT_MESSAGES = int(os.getenv("CHAT_RATE_LIMIT_MESSAGES", "10"))
CHAT_RATE_LIMIT_WINDOW_SECONDS = float(
    os.getenv("CHAT_RATE_LIMIT_WINDOW_SECONDS", "60")
)

chat_limiter = SlidingWindowRateLimiter(
    max_events=CHAT_RATE_LIMIT_MESSAGES,
    window_seconds=CHAT_RATE_LIMIT_WINDOW_SECONDS,
    shared="chat",
)


# Heartbeats: per user, across all connections. Each one reads the database.
# A page sends one every 25 seconds, so this only stops floods.
ping_limiter = SlidingWindowRateLimiter(
    max_events=int(os.getenv("PING_RATE_LIMIT", "120")), window_seconds=60
)

# Everything a user sends over the chat connection, valid or not, across all their tabs. It only stops
# floods: invalid messages are answered before any other limit is reached.
ws_frame_limiter = SlidingWindowRateLimiter(
    max_events=int(os.getenv("WS_FRAME_LIMIT", "300")), window_seconds=60
)


# Chat connections being opened, per IP address: each one with a cookie reads the database before anyone is known.
# A page opens one, and again after a lost connection, so this only stops floods.
ws_connect_limiter = SlidingWindowRateLimiter(
    max_events=int(os.getenv("WS_CONNECT_LIMIT", "120")), window_seconds=60
)


# Document uploads: this many per user in any window of this many seconds
DOC_UPLOAD_RATE_LIMIT = int(os.getenv("DOC_UPLOAD_RATE_LIMIT", "5"))
DOC_UPLOAD_RATE_LIMIT_WINDOW_SECONDS = float(
    os.getenv("DOC_UPLOAD_RATE_LIMIT_WINDOW_SECONDS", "60")
)

doc_upload_limiter = SlidingWindowRateLimiter(
    max_events=DOC_UPLOAD_RATE_LIMIT,
    window_seconds=DOC_UPLOAD_RATE_LIMIT_WINDOW_SECONDS,
    shared="doc_upload",
)


# Journal summaries (each one asks the model): per user, per minute
# Sorting spending into types asks the model, once for each item it has not seen
spending_types_limiter = SlidingWindowRateLimiter(
    max_events=int(os.getenv("SPENDING_TYPES_RATE_LIMIT", "15")), window_seconds=60, shared="spending_types"
)

journal_summary_limiter = SlidingWindowRateLimiter(
    max_events=int(os.getenv("JOURNAL_SUMMARY_RATE_LIMIT", "6")), window_seconds=60, shared="journal_summary"
)

# Memory searches (each one calls the embedding API): per user, per minute
memory_search_limiter = SlidingWindowRateLimiter(max_events=15, window_seconds=60, shared="memory_search")


# ---------- The visitor's IP address ----------

# Set to true ONLY where Cloudflare is in front of the service and the
# service cannot be reached without it (Render: every *.onrender.com service).
# Cloudflare then sets CF-Connecting-IP to the real visitor address and
# overwrites any value the visitor sent. Anywhere else the header could be
# faked, so it is ignored and the address of the connection is used.
TRUST_CLOUDFLARE = os.getenv("TRUST_CLOUDFLARE", "false").lower() in ("1", "true", "yes")


def _visitor(address: str) -> str:
    """The part of an address that stands for one visitor. A home or phone with IPv6 has a whole /64 network and
    can use a new address for every request, so the network counts. An IPv4 address written as IPv6 is read as
    IPv4: otherwise all of them would share one network."""

    found = ipaddress.ip_address(address)

    if found.version == 6:
        if found.ipv4_mapped:
            return str(found.ipv4_mapped)

        return str(ipaddress.ip_network((int(found), 64), strict=False))

    return str(found)


def client_ip(request) -> str:
    """The visitor's IP address (for IPv6, their network), for rate limits. `request` is a Starlette
    Request or WebSocket. X-Forwarded-For is never trusted: a visitor can
    put any address in it."""

    if TRUST_CLOUDFLARE:
        header = (request.headers.get("cf-connecting-ip") or "").strip()

        try:
            return _visitor(header)
        except ValueError:
            pass  # missing or not an address: fall back to the connection

    host = request.client.host if request.client else "unknown"

    try:
        return _visitor(host)
    except ValueError:
        return host


# Login attempts: per IP address, counting every attempt
LOGIN_IP_LIMIT = int(os.getenv("LOGIN_IP_LIMIT", "10"))
LOGIN_IP_WINDOW_SECONDS = float(os.getenv("LOGIN_IP_WINDOW_SECONDS", "900"))

login_ip_limiter = SlidingWindowRateLimiter(
    max_events=LOGIN_IP_LIMIT,
    window_seconds=LOGIN_IP_WINDOW_SECONDS,
    shared="login_ip",
)

# New accounts: per IP address
SIGNUP_IP_LIMIT = int(os.getenv("SIGNUP_IP_LIMIT", "5"))
SIGNUP_IP_WINDOW_SECONDS = float(os.getenv("SIGNUP_IP_WINDOW_SECONDS", "3600"))

signup_ip_limiter = SlidingWindowRateLimiter(
    max_events=SIGNUP_IP_LIMIT,
    window_seconds=SIGNUP_IP_WINDOW_SECONDS,
    shared="signup_ip",
)

# Sign-up forms sent, per IP address, also those with a password or name that is refused. Such a form does not
# count as a sign-up, so nobody is locked out while looking for a good password; this only stops floods.
signup_try_limiter = SlidingWindowRateLimiter(
    max_events=int(os.getenv("SIGNUP_TRY_LIMIT", "30")), window_seconds=SIGNUP_IP_WINDOW_SECONDS, shared="signup_try",
)


# "Forgot password" requests: per IP address, and per e-mail address (the second is what stops one
# person's inbox being flooded with mails). Both are counted whether or not the account exists.
FORGOT_IP_LIMIT = int(os.getenv("FORGOT_IP_LIMIT", "5"))
FORGOT_IP_WINDOW_SECONDS = float(os.getenv("FORGOT_IP_WINDOW_SECONDS", "3600"))
FORGOT_EMAIL_LIMIT = int(os.getenv("FORGOT_EMAIL_LIMIT", "3"))
FORGOT_EMAIL_WINDOW_SECONDS = float(os.getenv("FORGOT_EMAIL_WINDOW_SECONDS", "3600"))

forgot_ip_limiter = SlidingWindowRateLimiter(max_events=FORGOT_IP_LIMIT, window_seconds=FORGOT_IP_WINDOW_SECONDS, shared="forgot_ip")
forgot_email_limiter = SlidingWindowRateLimiter(max_events=FORGOT_EMAIL_LIMIT, window_seconds=FORGOT_EMAIL_WINDOW_SECONDS, shared="forgot_email")

# Tries of a reset link, per IP address: a link holds 256 bits of randomness, so this only stops noise
RESET_TRY_LIMIT = int(os.getenv("RESET_TRY_LIMIT", "10"))
RESET_TRY_WINDOW_SECONDS = float(os.getenv("RESET_TRY_WINDOW_SECONDS", "900"))

reset_try_limiter = SlidingWindowRateLimiter(max_events=RESET_TRY_LIMIT, window_seconds=RESET_TRY_WINDOW_SECONDS, shared="reset_try")


# Links that confirm an e-mail address: tries per IP address, and mails per account
verify_try_limiter = SlidingWindowRateLimiter(
    max_events=int(os.getenv("VERIFY_TRY_LIMIT", "10")), window_seconds=900, shared="verify_try"
)
verify_mail_limiter = SlidingWindowRateLimiter(
    max_events=int(os.getenv("VERIFY_MAIL_LIMIT", "3")), window_seconds=3600, shared="verify_mail"
)


# The devices and the security history on the account page, per user
account_limiter = SlidingWindowRateLimiter(max_events=int(os.getenv("ACCOUNT_RATE_LIMIT", "60")), window_seconds=60)

# The administrator's Quality page, per administrator
quality_limiter = SlidingWindowRateLimiter(max_events=int(os.getenv("QUALITY_RATE_LIMIT", "60")), window_seconds=60)


def use_shared_ai() -> None:
    """Count one request that asks the language model towards the app's day, or refuse it with a 429.
    Call it last, when the request is really going to be made."""

    from fastapi import HTTPException

    allowed, retry_after = global_chat_limiter.allow("all")

    if not allowed:
        raise HTTPException(
            status_code=429,
            detail="The app has reached today's AI limit. Please try again tomorrow.",
            headers={"Retry-After": str(max(1, math.ceil(retry_after)))},
        )


def too_many(retry_after: float, what: str):
    """The 429 the frontend shows, with Retry-After in whole seconds."""

    from fastapi import HTTPException

    wait = max(1, math.ceil(retry_after))

    return HTTPException(
        status_code=429,
        detail=f"Too many {what}. Please wait {wait} seconds and try again.",
        headers={"Retry-After": str(wait)},
    )


# Logins for one account (email). Each attempt is counted BEFORE the password
# is checked, so parallel guesses cannot all slip through, and a correct
# password clears the counts. Emails that have no account are counted the same
# way, so the answer never shows which exist.
#
# Per email AND address, the tight limit: a stranger's wrong guesses lock out
# only the stranger, not the account's owner.
LOGIN_FAILURE_LIMIT = int(os.getenv("LOGIN_FAILURE_LIMIT", "5"))
LOGIN_FAILURE_WINDOW_SECONDS = float(os.getenv("LOGIN_FAILURE_WINDOW_SECONDS", "900"))

login_failure_limiter = SlidingWindowRateLimiter(
    max_events=LOGIN_FAILURE_LIMIT,
    window_seconds=LOGIN_FAILURE_WINDOW_SECONDS,
    shared="login_failure",
)


# Per email from ALL addresses, a much higher limit, so a guesser who switches
# addresses is still stopped
LOGIN_ACCOUNT_LIMIT = int(os.getenv("LOGIN_ACCOUNT_LIMIT", "50"))

login_account_limiter = SlidingWindowRateLimiter(
    max_events=LOGIN_ACCOUNT_LIMIT,
    window_seconds=LOGIN_FAILURE_WINDOW_SECONDS,
    shared="login_account",
)


# Changing the password asks for the current one, so it can be guessed through a stolen session.
# Every try is counted BEFORE the password is checked, per user, and a correct one clears the count.
PASSWORD_CHANGE_LIMIT = int(os.getenv("PASSWORD_CHANGE_LIMIT", "5"))

password_change_limiter = SlidingWindowRateLimiter(
    max_events=PASSWORD_CHANGE_LIMIT,
    window_seconds=LOGIN_FAILURE_WINDOW_SECONDS,
    shared="password_change",
)

# Downloads of one's own data: each reads everything the user has, from every service
export_limiter = SlidingWindowRateLimiter(
    max_events=int(os.getenv("EXPORT_DAILY_LIMIT", "2")), window_seconds=24 * 3600, shared="export",
)


# The AI services' quotas are shared by everyone, so each user gets a share.
# Changes that cost an embedding call (facts, forget / remember):
ai_write_limiter = SlidingWindowRateLimiter(
    max_events=int(os.getenv("AI_WRITE_LIMIT", "30")), window_seconds=60, shared="ai_write"
)

# Chat messages per user per day (the per-minute limit alone allows 14,400)
chat_daily_limiter = SlidingWindowRateLimiter(
    max_events=int(os.getenv("CHAT_DAILY_LIMIT", "300")), window_seconds=86400, shared="chat_daily"
)

# Everything that asks the language model, of everyone together, per day (one key, "all"): chat messages,
# study questions and card sets, journal summaries and continued chats. It caps the cost, whatever each account is allowed.
# Embeddings (uploads, memory search) are not counted here.
global_chat_limiter = SlidingWindowRateLimiter(
    max_events=int(os.getenv("GLOBAL_CHAT_DAILY_LIMIT", "2000")), window_seconds=86400, shared="app_daily"
)


# Every API request: per IP address. A wide limit that only stops floods;
# the limits above are the tight ones for the sensitive routes.
API_IP_LIMIT = int(os.getenv("API_IP_LIMIT", "300"))
API_IP_WINDOW_SECONDS = float(os.getenv("API_IP_WINDOW_SECONDS", "60"))

api_ip_limiter = SlidingWindowRateLimiter(
    max_events=API_IP_LIMIT,
    window_seconds=API_IP_WINDOW_SECONDS,
)

# Never limited: health checks (Render's own probe) and CORS preflights
API_LIMIT_EXEMPT_PATHS = {"/api/health"}

# Journal reads and writes, per user. A search decrypts the user's entries.
journal_limiter = SlidingWindowRateLimiter(
    max_events=int(os.getenv("JOURNAL_RATE_LIMIT", "120")), window_seconds=60
)

# Listing, making, renaming and deleting spaces, per user.
spaces_limiter = SlidingWindowRateLimiter(
    max_events=int(os.getenv("SPACES_RATE_LIMIT", "60")), window_seconds=60
)

# Reminders, per user. Every open page asks once a minute.
reminders_limiter = SlidingWindowRateLimiter(
    max_events=int(os.getenv("REMINDERS_RATE_LIMIT", "120")), window_seconds=60
)

# Recurring expenses, per user
recurring_limiter = SlidingWindowRateLimiter(
    max_events=int(os.getenv("RECURRING_RATE_LIMIT", "60")), window_seconds=60
)

# Study page reads and reviews, per user. Cards are decrypted on every read.
study_limiter = SlidingWindowRateLimiter(
    max_events=int(os.getenv("STUDY_RATE_LIMIT", "120")), window_seconds=60
)

# Questions asked on the Study page, per user. Each one also counts as one of the day's chat messages.
study_ask_limiter = SlidingWindowRateLimiter(
    max_events=int(os.getenv("STUDY_ASK_RATE_LIMIT", "20")), window_seconds=60, shared="study_ask"
)

# Thumbs up and down on the Study page, per user.
study_feedback_limiter = SlidingWindowRateLimiter(
    max_events=int(os.getenv("STUDY_FEEDBACK_RATE_LIMIT", "30")), window_seconds=60
)

# Making study cards asks the model several times: a few runs an hour, per user.
study_generate_limiter = SlidingWindowRateLimiter(
    max_events=int(os.getenv("STUDY_GENERATE_RATE_LIMIT", "10")), window_seconds=3600, shared="study_generate"
)

# Tracker reads and writes, per user. A list or total decrypts the user's records.
records_limiter = SlidingWindowRateLimiter(
    max_events=int(os.getenv("RECORDS_RATE_LIMIT", "120")), window_seconds=60
)
