"""Watching and protecting the calls to outside services (Groq, Gemini, Cohere, web search).

Every call goes through a `Provider`:

* it is counted and timed (outcome, seconds), so `common.metrics` can show which service is slow;
* at most `{NAME}_MAX_CONCURRENT` calls run at once, the rest wait up to `{NAME}_QUEUE_SECONDS`
  and are then refused (`ProviderBusy`), so a burst of users cannot hit a provider's limit all at once;
* a circuit breaker opens after `{NAME}_BREAKER_FAILURES` timeouts, connection errors or 5xx replies in
  a row and refuses calls (`CircuitOpen`) for `{NAME}_BREAKER_COOLDOWN_SECONDS`, then lets one test call
  through. A provider that is down fails fast instead of piling up open streams.

`backoff` is the wait between two attempts (exponential, with full jitter). `cache` makes a small
in-memory cache with an expiry.

Counts and timings only: never a prompt, a reply, a query, a file name or a user id. Each call writes
one log line. `RESILIENCE_ENABLED=false` keeps the counting and turns the limit and the breaker off.
"""

from __future__ import annotations

import asyncio
import logging
import os
import random
import threading
import time
from collections import OrderedDict

logger = logging.getLogger(__name__)

# Upper bounds, in seconds, of the duration buckets (one more bucket holds everything slower)
BUCKETS = (0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0, 30.0, 60.0)

# Kinds of failure that say the provider itself is in trouble. A 429 or a 4xx does not: the provider answered.
TROUBLE = frozenset({"timeout", "connection", "server"})
NOT_AN_ERROR = frozenset({"ok", "cancelled"})

DEFAULT_LIMITS = {"groq": 8, "gemini": 8, "cohere": 4}
DEFAULT_LIMIT = 6
DEFAULT_QUEUE_SECONDS = 20.0
DEFAULT_BREAKER_FAILURES = 5
DEFAULT_BREAKER_COOLDOWN_SECONDS = 30.0

_now = time.monotonic  # tests replace it


# ---------- Errors ----------

class Unavailable(RuntimeError):
    """The call was not made: the provider is down or too busy. Holds no user text."""

    status_code = 503  # callers that look at a status see "service unavailable"

    def __init__(self, provider: str, why: str, retry_after: float = 0.0):
        super().__init__(f"{provider} is {why}")
        self.provider = provider
        self.retry_after = retry_after


class CircuitOpen(Unavailable):
    """The breaker is open: the provider failed several times in a row."""


class ProviderBusy(Unavailable):
    """No free slot came up within the queue time."""


def _status_kind(code: int) -> str:
    if code == 429:
        return "rate_limit"

    if code == 408:
        return "timeout"

    if code >= 500:
        return "server"

    if code >= 400:
        return "client"

    return "ok"


def kind_of(error: BaseException) -> str:
    """What sort of failure an error is: refused, busy, cancelled, rate_limit, timeout, connection,
    server, client or other."""

    if isinstance(error, CircuitOpen):
        return "refused"

    if isinstance(error, ProviderBusy):
        return "busy"

    if isinstance(error, (asyncio.CancelledError, GeneratorExit)):
        return "cancelled"

    status = getattr(error, "status_code", None)

    if isinstance(status, int) and not isinstance(status, bool):
        return _status_kind(status)

    name = type(error).__name__.lower()

    if isinstance(error, TimeoutError) or "timeout" in name:
        return "timeout"

    if isinstance(error, ConnectionError) or "connect" in name or "network" in name:
        return "connection"

    return "other"


def retry_after(source) -> float:
    """The seconds a server asks us to wait, from an error or a response (0 when it asks nothing)."""

    headers = getattr(getattr(source, "response", source), "headers", None) or {}

    try:
        return max(0.0, float(headers.get("retry-after", "")))
    except (TypeError, ValueError, AttributeError):
        return 0.0


def backoff(attempt: int, base: float = 0.5, cap: float = 8.0, floor: float = 0.0) -> float:
    """The wait before attempt number `attempt` + 1: a random time up to base * 2^attempt (at most `cap`),
    so a crowd that failed together does not come back together. Never less than `floor`
    (a Retry-After the server sent)."""

    return max(floor, random.uniform(0.0, min(cap, base * 2 ** max(attempt, 0))))


def _env_number(name: str, default, kind):
    try:
        return kind(os.getenv(name, "").strip() or default)
    except ValueError:
        return default


def _enabled() -> bool:
    return os.getenv("RESILIENCE_ENABLED", "true").strip().lower() not in ("0", "false", "no", "off")


# ---------- One provider ----------

class _OpStats:
    __slots__ = ("outcomes", "buckets", "total", "count", "worst")

    def __init__(self):
        self.outcomes: dict[str, int] = {}
        self.buckets = [0] * (len(BUCKETS) + 1)
        self.total = 0.0
        self.count = 0
        self.worst = 0.0

    def add(self, kind: str, seconds: float) -> None:
        self.outcomes[kind] = self.outcomes.get(kind, 0) + 1
        self.count += 1
        self.total += seconds
        self.worst = max(self.worst, seconds)

        for position, bound in enumerate(BUCKETS):
            if seconds <= bound:
                self.buckets[position] += 1
                return

        self.buckets[-1] += 1

    def p95(self) -> float:
        if not self.count:
            return 0.0

        seen = 0

        for position, count in enumerate(self.buckets):
            seen += count

            if seen >= 0.95 * self.count:
                return BUCKETS[position] if position < len(BUCKETS) else self.worst

        return self.worst

    def view(self) -> dict:
        answered = self.count - self.outcomes.get("cancelled", 0)
        errors = sum(count for kind, count in self.outcomes.items() if kind not in NOT_AN_ERROR)

        return {
            "calls": self.count,
            "outcomes": dict(self.outcomes),
            "error_rate": round(errors / answered, 4) if answered else 0.0,
            "mean_seconds": round(self.total / self.count, 4) if self.count else 0.0,
            "p95_seconds": self.p95(),
            "max_seconds": round(self.worst, 4),
            "total_seconds": round(self.total, 4),
            "buckets": list(self.buckets),
        }


class Call:
    """One admitted call. `finish` ends it (once): it records the outcome and frees the slot."""

    def __init__(self, provider: "Provider", op: str, probe: bool):
        self.provider, self.op, self.probe = provider, op, probe
        self.started = _now()
        self._kind: str | None = None
        self._done = False
        self._first = False

    def status(self, code: int) -> None:
        """The HTTP status of a reply that did not raise: a 5xx counts as a failure."""

        kind = _status_kind(code)
        self._kind = None if kind == "ok" else kind

    def first_chunk(self) -> None:
        """The first piece of a stream arrived: how long that took is what a person waits for."""

        if not self._first:
            self._first = True
            self.provider._observe(f"{self.op}_first_chunk", "ok", _now() - self.started)

    def finish(self, error: BaseException | None = None) -> None:
        with self.provider._lock:
            if self._done:
                return

            self._done = True

        seconds = _now() - self.started
        kind = self._kind or (kind_of(error) if error is not None else "ok")
        self.provider._finish(self, kind, seconds)

    def abandon(self) -> None:
        """The caller dropped a stream before its end: free the slot."""

        self.finish(GeneratorExit())


class _Guard:
    """`with provider.call_sync("op") as call:` / `async with provider.call("op") as call:`."""

    def __init__(self, provider: "Provider", op: str):
        self.provider, self.op, self.call = provider, op, None

    def __enter__(self) -> Call:
        self.call = self.provider.begin_sync(self.op)
        return self.call

    def __exit__(self, kind, error, trace) -> bool:
        self.call.finish(error)
        return False

    async def __aenter__(self) -> Call:
        self.call = await self.provider.begin(self.op)
        return self.call

    async def __aexit__(self, kind, error, trace) -> bool:
        self.call.finish(error)
        return False


class Provider:
    def __init__(self, name: str):
        prefix = "".join(char if char.isalnum() else "_" for char in name.upper())
        on = _enabled()

        self.name = name
        self.limit = _env_number(f"{prefix}_MAX_CONCURRENT", DEFAULT_LIMITS.get(name, DEFAULT_LIMIT), int) if on else 0
        self.queue_seconds = _env_number(f"{prefix}_QUEUE_SECONDS", DEFAULT_QUEUE_SECONDS, float)
        self.threshold = _env_number(f"{prefix}_BREAKER_FAILURES", DEFAULT_BREAKER_FAILURES, int) if on else 0
        self.cooldown = _env_number(f"{prefix}_BREAKER_COOLDOWN_SECONDS", DEFAULT_BREAKER_COOLDOWN_SECONDS, float)

        self._lock = threading.Lock()
        self._free = threading.Condition(self._lock)
        self.in_flight = 0
        self._failures = 0
        self._opened_at: float | None = None
        self._probing = False
        self._ops: dict[str, _OpStats] = {}

    # --- breaker ---

    def _state_locked(self) -> str:
        if self._opened_at is None:
            return "closed"

        return "open" if _now() - self._opened_at < self.cooldown else "half_open"

    def _admit(self, op: str) -> bool:
        """Raise CircuitOpen while the breaker is open. True when this call is the one allowed to test."""

        with self._lock:
            if self._opened_at is None:
                return False

            waited = _now() - self._opened_at

            if waited < self.cooldown or self._probing:
                self._ops.setdefault(op, _OpStats()).add("refused", 0.0)
                raise CircuitOpen(self.name, "not answering", max(self.cooldown - waited, 0.0))

            self._probing = True

            return True

    def _give_up(self, op: str, probe: bool) -> None:
        with self._lock:
            if probe:
                self._probing = False

            self._ops.setdefault(op, _OpStats()).add("busy", 0.0)

        raise ProviderBusy(self.name, "busy", self.queue_seconds)

    # --- slots ---

    def _take_sync(self, deadline: float) -> bool:
        with self._free:
            while self.limit and self.in_flight >= self.limit:
                wait = deadline - _now()

                if wait <= 0:
                    return False

                self._free.wait(wait)

            self.in_flight += 1

            return True

    async def _take(self, deadline: float) -> bool:
        while True:
            with self._lock:
                if not self.limit or self.in_flight < self.limit:
                    self.in_flight += 1
                    return True

            if _now() >= deadline:
                return False

            await asyncio.sleep(0.02)

    def begin_sync(self, op: str = "call") -> Call:
        probe = self._admit(op)

        if not self._take_sync(_now() + self.queue_seconds):
            self._give_up(op, probe)

        return Call(self, op, probe)

    async def begin(self, op: str = "call") -> Call:
        probe = self._admit(op)

        if not await self._take(_now() + self.queue_seconds):
            self._give_up(op, probe)

        return Call(self, op, probe)

    def call_sync(self, op: str = "call") -> _Guard:
        return _Guard(self, op)

    def call(self, op: str = "call") -> _Guard:
        return _Guard(self, op)

    # --- the end of a call ---

    def _observe(self, op: str, kind: str, seconds: float) -> None:
        with self._lock:
            self._ops.setdefault(op, _OpStats()).add(kind, seconds)

    def _finish(self, call: Call, kind: str, seconds: float) -> None:
        opened = closed = False

        with self._lock:
            self._ops.setdefault(call.op, _OpStats()).add(kind, seconds)

            if kind in TROUBLE:
                self._failures += 1

                if self.threshold and (call.probe or (self._opened_at is None and self._failures >= self.threshold)):
                    opened = self._opened_at is None
                    self._opened_at = _now()
            elif kind not in ("cancelled", "refused", "busy"):  # the provider answered: it is up
                closed = self._opened_at is not None
                self._failures = 0
                self._opened_at = None

            if call.probe:
                self._probing = False

            self.in_flight -= 1
            in_flight = self.in_flight
            self._free.notify()

        logger.info(
            "provider call provider=%s op=%s outcome=%s ms=%d in_flight=%d",
            self.name, call.op, kind, round(seconds * 1000), in_flight,
        )

        if opened:
            logger.warning(
                "provider breaker open provider=%s failures=%d cooldown_s=%d", self.name, self.threshold, self.cooldown,
            )
        elif closed:
            logger.info("provider breaker closed provider=%s", self.name)

    def record(self, op: str, kind: str, seconds: float) -> None:
        """Count a call that was made TO this service (see `served`): the outcome and the time, nothing
        more. It limits nothing and never opens a breaker."""

        self._observe(op, kind, seconds)

    # --- what the metrics show ---

    def snapshot(self) -> dict:
        with self._lock:
            waited = _now() - self._opened_at if self._opened_at is not None else 0.0

            return {
                "limit": self.limit,
                "in_flight": self.in_flight,
                "breaker": {
                    "state": self._state_locked(),
                    "failures": self._failures,
                    "retry_in_seconds": round(max(self.cooldown - waited, 0.0), 1) if self._opened_at is not None else 0.0,
                },
                "ops": {op: stats.view() for op, stats in sorted(self._ops.items())},
            }


# ---------- A small cache with an expiry ----------

class TTLCache:
    """The newest `size` entries, each kept `ttl` seconds. Values are stored as given: copy them in and out."""

    def __init__(self, name: str, size: int, ttl: float):
        self.name, self.size, self.ttl = name, size, ttl
        self._items: OrderedDict = OrderedDict()
        self._lock = threading.Lock()
        self.hits = 0
        self.misses = 0

    def get(self, key):
        with self._lock:
            found = self._items.get(key)

            if found is not None and found[0] > _now():
                self._items.move_to_end(key)
                self.hits += 1
                return found[1]

            if found is not None:
                del self._items[key]

            self.misses += 1

            return None

    def put(self, key, value) -> None:
        if self.size <= 0 or self.ttl <= 0:
            return

        with self._lock:
            self._items[key] = (_now() + self.ttl, value)
            self._items.move_to_end(key)

            while len(self._items) > self.size:
                self._items.popitem(last=False)

    def clear(self) -> None:
        with self._lock:
            self._items.clear()
            self.hits = self.misses = 0

    def snapshot(self) -> dict:
        with self._lock:
            return {"hits": self.hits, "misses": self.misses, "size": len(self._items), "limit": self.size}


# ---------- What exists ----------

_providers: dict[str, Provider] = {}
_caches: dict[str, TTLCache] = {}
_registry = threading.Lock()


def provider(name: str) -> Provider:
    """The one `Provider` of that name, made on first use."""

    with _registry:
        found = _providers.get(name)

        if found is None:
            found = _providers[name] = Provider(name)

        return found


def served(name: str) -> Provider:
    """A provider for the calls this service RECEIVES, to be counted with `record`: no limit and no breaker
    (a service that is only called must never refuse a caller because of its own numbers). Name it apart
    from the caller's provider of the same service, for example "records (served)"."""

    found = provider(name)
    found.limit = found.threshold = 0

    return found


def count_cache(one: TTLCache) -> TTLCache:
    """Show a cache that keeps its entries somewhere else among the others."""

    with _registry:
        return _caches.setdefault(one.name, one)


def cache(name: str, size: int, ttl: float) -> TTLCache:
    with _registry:
        found = _caches.get(name)

        if found is None:
            found = _caches[name] = TTLCache(name, size, ttl)
        else:
            found.size, found.ttl = size, ttl

        return found


def snapshot() -> dict:
    with _registry:
        providers, caches = dict(_providers), dict(_caches)

    return {
        "providers": {name: item.snapshot() for name, item in sorted(providers.items())},
        "caches": {name: item.snapshot() for name, item in sorted(caches.items())},
    }


def reset() -> None:
    """Forget every provider's counts and breaker and empty the caches (tests start each test clean)."""

    with _registry:
        _providers.clear()

        for item in _caches.values():
            item.clear()
