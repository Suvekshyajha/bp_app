"""Finds our own answer to a question about using the app, by meaning, with RedisVL (HELP_CACHE_URL; empty = off).

    python help_cache.py        # puts the answers into Redis (again only when they changed)

What makes it safe:

* Redis holds only the questions we wrote (help_answers.py) and the name of each answer. A user's question is
  looked up and never stored: the chat service signs in as a Redis user that may search and nothing else, so
  Redis itself refuses it every write and every other read (docker-compose.yml).
* Redis gives back a name; the text shown comes from our code. Whoever changes Redis cannot put words into the app.
* On another machine only an encrypted address (rediss://) is accepted.
* Off, down, slow or not loaded: the message is answered like any other. Logs hold no question and no address.
"""

import hashlib
import json
import logging
import os
import sys
import threading
import time
from pathlib import Path
from urllib.parse import quote, urlsplit

import help_answers
from common import embeddings, resilience

logger = logging.getLogger(__name__)

PREFIX = "help:"  # the only keys the Redis user of the chat service can search
TIMEOUT_SECONDS = 0.5
WARN_EVERY_SECONDS = 60
# How far a question may be from one of ours (cosine distance, 0 = the same). Measured with tune_help.py
MAX_DISTANCE = float(os.getenv("HELP_CACHE_MAX_DISTANCE", "0.12"))

_lock = threading.Lock()
_made: tuple | None = None  # (address, index name, cache)
_warned: dict[str, float] = {}


def problem_with(url: str, reader: bool = True) -> str | None:
    """Why an address may not be used, or None. The address itself holds a password: never show it."""

    try:
        parts = urlsplit(url)
        host, _ = parts.hostname, parts.port
    except ValueError:
        return "it is not an address"

    if parts.scheme not in ("redis", "rediss") or not host:
        return "it must start with redis:// or rediss://"
    if not parts.password:
        return "it has no password"
    if reader and parts.username in (None, "", "default"):
        return "it must name the read-only user (help), not the main one"
    if parts.scheme == "redis" and host not in ("127.0.0.1", "localhost", "::1"):
        return "Redis on another machine needs rediss:// (encrypted)"

    return None


def _warn(kind: str, text: str) -> None:
    now = time.monotonic()

    if now - _warned.get(kind, float("-inf")) >= WARN_EVERY_SECONDS:
        _warned[kind] = now
        logger.warning("%s", text)


def index_name() -> str:
    """Another text, model or size gives another index, so an old one is never read by mistake."""

    told = [embeddings.DENSE_MODEL, embeddings.DENSE_DIM, embeddings.QUERY_FORMAT, sorted(help_answers.ENTRIES.items())]

    return PREFIX + hashlib.sha256(json.dumps(told).encode()).hexdigest()[:12]


def _cache(url: str, **options):
    # Imported here: it takes a second, and nothing needs it while the cache is off
    import redis
    from redis.backoff import NoBackoff
    from redis.retry import Retry
    from redisvl.extensions.cache.llm import SemanticCache
    from redisvl.utils.vectorize import CustomVectorizer

    client = redis.Redis.from_url(
        url, socket_timeout=options.pop("timeout"), socket_connect_timeout=TIMEOUT_SECONDS, retry=Retry(NoBackoff(), 1),
        health_check_interval=30,
    )

    # The vectorizer only says how long a vector is: every vector is made by _vector and handed over
    return SemanticCache(
        name=index_name(), distance_threshold=MAX_DISTANCE, redis_client=client,
        vectorizer=CustomVectorizer(lambda _text, **_more: [0.0] * embeddings.DENSE_DIM), **options,
    )


def _reader(url: str):
    global _made

    with _lock:
        if _made is None or _made[:2] != (url, index_name()):
            # create_index=False: it sends no command about the index, which this user may not
            _made = (url, index_name(), _cache(url, timeout=TIMEOUT_SECONDS, create_index=False))

        return _made[2]


def _vector(text: str) -> list[float]:
    return embeddings.embed_query(text)["dense"]


def _vectors(texts: list[str]) -> list[list[float]]:
    return embeddings.embed_questions(texts)


def _nearest(url: str, vector: list[float]) -> str | None:
    """The name of the closest answer within MAX_DISTANCE. Only the vector is sent, never the words."""

    found = _reader(url).check(vector=vector, num_results=1, return_fields=["response"])

    return found[0]["response"] if found else None


def answer(message: str) -> str | None:
    """Our answer to a question about using the app, or None: then it is an ordinary message. Never raises."""

    url = os.getenv("HELP_CACHE_URL", "").strip()

    if not url or not help_answers.may_ask(message):
        return None

    if problem := problem_with(url):
        _warn("address", f"HELP_CACHE_URL is not used: {problem}.")
        return None

    provider = resilience.provider("redis")
    provider.limit = 0  # no queue: an ordinary answer is better than waiting

    try:
        vector = _vector(message)

        with provider.call_sync("help_search"):
            name = _nearest(url, vector)
    except resilience.Unavailable:
        return None
    except Exception as error:  # its text can hold the address
        _warn("failed", f"No help answer could be looked up ({type(error).__name__}). Is Redis running, and was help_cache.py run?")
        return None

    entry = help_answers.ENTRIES.get(name) if name else None
    logger.info("Help answers: %s", "found" if entry else "none")

    return entry.answer if entry else None


def load(url: str) -> int:
    """Put our questions into Redis: how many were written (0 = they were there already)."""

    import redis

    client = redis.Redis.from_url(url, socket_timeout=10)
    name = index_name()
    pairs = [(question, key) for key, entry in help_answers.ENTRIES.items() for question in entry.questions]
    indexes = [one.decode() for one in client.execute_command("FT._LIST")]
    written = 0

    if name not in indexes or sum(1 for _ in client.scan_iter(f"{name}:*", count=500)) != len(pairs):
        vectors = _vectors([question for question, _ in pairs])  # first: without them nothing is changed
        cache = _cache(url, timeout=10, overwrite=True)

        for (question, key), vector in zip(pairs, vectors):
            cache.store(prompt=question, response=key, vector=vector)
            written += 1

    # The older ones last, so the running chat service never finds nothing
    for old in indexes:
        if old.startswith(PREFIX) and old != name:
            client.execute_command("FT.DROPINDEX", old, "DD")

    return written


def _loader_url() -> str:
    """HELP_CACHE_LOAD_URL, or the local Redis with REDIS_PASSWORD from the .env of the project root."""

    from dotenv import dotenv_values

    root = Path(__file__).resolve().parents[2] / ".env"
    password = os.getenv("REDIS_PASSWORD") or dotenv_values(root).get("REDIS_PASSWORD") or ""

    return os.getenv("HELP_CACHE_LOAD_URL", "").strip() or f"redis://default:{quote(password, safe='')}@127.0.0.1:6379/0"


def main() -> int:
    from dotenv import load_dotenv

    load_dotenv(Path(__file__).resolve().parent / ".env")  # the Gemini key; run by the chat service it is there already
    url = _loader_url()

    if problem := problem_with(url, reader=False):
        print(f"The help answers were not loaded: {problem}. Set REDIS_PASSWORD in the .env of the project root, or HELP_CACHE_LOAD_URL.")
        return 1

    try:
        written = load(url)
    except embeddings.EmbeddingError as error:
        print(f"The help answers were not loaded: {error}")
        return 1
    except Exception as error:  # its text can hold the address
        print(f"The help answers were not loaded ({type(error).__name__}). Is Redis running, from the image in docker-compose.yml?")
        return 1

    print(f"Help answers: {written} questions loaded." if written else "Help answers: already up to date.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
