"""Finding journal entries by topic: by meaning, not by the exact words.

Each entry's vector is kept encrypted in its own row, so deleting or
forgetting an entry removes it too and nothing about the journal goes into
the search service. A user has a capped number of entries, so comparing them
here is quick. Entries are embedded when first searched (and after a save, in
the background), never while the user waits for a save.
"""

import asyncio
import json
import logging
import math
import os
import re
import threading
from collections import OrderedDict

import embeddings  # looked up at call time (tests replace the module)
import journal_repo

logger = logging.getLogger(__name__)

# A topic match must be this similar, and close to the best one. Measured with
# the Gemini embeddings on short entries: unrelated topics score 0.55-0.61,
# the matching entry 0.70-0.78.
MIN_SIMILARITY = float(os.getenv("JOURNAL_MIN_SIMILARITY", "0.64"))
NEAR_BEST = float(os.getenv("JOURNAL_NEAR_BEST", "0.03"))
# "show me my entries about work" is a search for "work"
_FILLER = re.compile(
    r"^(?:(?:show|find)\s+(?:me\s+)?)?(?:(?:my|all)\s+)*(?:entries|notes)\s+(?:about|on)\s+",
    re.IGNORECASE,
)
EMBED_BATCH = 100
TIMEOUT_SECONDS = float(os.getenv("JOURNAL_SEARCH_TIMEOUT_SECONDS", "20"))

_tasks: set = set()

# Kept in memory only, never on disk: asking the model again for the same
# words, and decrypting every vector on every search, is what makes search slow
MAX_CACHED_QUERIES = 200
MAX_CACHED_VECTORS = 5000
_queries: OrderedDict = OrderedDict()  # words -> vector
_vectors: OrderedDict = OrderedDict()  # (user, entry) -> (updated_at, vector)
_lock = threading.Lock()


def clear_caches() -> None:
    with _lock:
        _queries.clear()
        _vectors.clear()


def _remember(cache: OrderedDict, key, value, most: int) -> None:
    with _lock:
        cache[key] = value
        cache.move_to_end(key)

        while len(cache) > most:
            cache.popitem(last=False)


def _query_vector(query: str) -> list[float]:
    key = query.casefold()
    found = _queries.get(key)

    if found is None:
        found = embeddings.embed_query(query)["dense"]
        _remember(_queries, key, found, MAX_CACHED_QUERIES)

    return found


def _entry_vectors(user_id: str, date_from, date_to, space_id: str = "") -> list[tuple[str, list[float]]]:
    """This user's vectors. Which entries exist is always asked of the
    database; only unchanged ones come from memory."""

    versions = journal_repo.vector_versions(user_id, date_from, date_to, space_id)
    known = {}

    for entry_id, updated_at in versions:
        cached = _vectors.get((user_id, entry_id))

        if cached and cached[0] == updated_at:
            known[entry_id] = cached[1]

    missing = [entry_id for entry_id, _ in versions if entry_id not in known]

    if missing:
        when = dict(versions)

        for entry_id, stored in journal_repo.read_vectors(user_id, missing):
            known[entry_id] = json.loads(stored)
            _remember(_vectors, (user_id, entry_id), (when[entry_id], known[entry_id]), MAX_CACHED_VECTORS)

    return list(known.items())


class SearchUnavailable(Exception):
    """The meaning of the text could not be worked out. Not "nothing found"."""


def index_missing(user_id: str) -> None:
    """Embed this user's entries that have no vector yet."""

    while waiting := journal_repo.without_vector(user_id, EMBED_BATCH):
        vectors = embeddings.embed_messages([entry["text"] for entry in waiting])

        stored = 0
        for entry, found in zip(waiting, vectors):
            stored += journal_repo.set_vector(
                user_id, entry["id"], json.dumps(found["dense"]), entry["updated_at"]
            )

        # Every entry changed meanwhile: stop rather than spin
        if len(waiting) < EMBED_BATCH or not stored:
            return


def index_later(user_id: str) -> None:
    """After a save: get the new entry ready without making the user wait."""

    async def run():
        try:
            await asyncio.to_thread(index_missing, user_id)
        except Exception as error:  # the next topic search tries again
            logger.warning("Journal indexing failed (%s)", type(error).__name__)

    task = asyncio.get_running_loop().create_task(run())
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)


def _similarity(a: list[float], b: list[float]) -> float:
    size = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(x * x for x in b))
    return sum(x * y for x, y in zip(a, b)) / size if size else 0.0


def _ranked(user_id: str, query: str, date_from, date_to, space_id: str = "") -> list[str]:
    index_missing(user_id)
    wanted = _query_vector(query)

    scored = sorted(
        (
            (_similarity(wanted, vector), entry_id)
            for entry_id, vector in _entry_vectors(user_id, date_from, date_to, space_id)
        ),
        reverse=True,
    )

    if not scored:
        return []

    floor = max(MIN_SIMILARITY, scored[0][0] - NEAR_BEST)
    return [entry_id for score, entry_id in scored if score >= floor]


async def search(
    user_id: str, query: str, date_from=None, date_to=None, limit: int = 5, space_id: str = "",
) -> dict:
    """The same shape as journal_repo.list_entries, best match first. Entries
    holding the words themselves always count."""

    query = " ".join((query or "").split())
    query = _FILLER.sub("", query) or query

    if not query:
        return await asyncio.to_thread(
            journal_repo.list_entries, user_id, "", date_from, date_to, limit, space_id=space_id
        )

    try:
        ids = await asyncio.wait_for(
            asyncio.to_thread(_ranked, user_id, query, date_from, date_to, space_id), TIMEOUT_SECONDS
        )
    except Exception as error:
        logger.warning("Journal topic search failed (%s)", type(error).__name__)
        raise SearchUnavailable() from None

    worded = await asyncio.to_thread(
        journal_repo.list_entries, user_id, query, date_from, date_to, journal_repo.MAX_ENTRIES_PER_USER,
        space_id=space_id,
    )
    ids = list(dict.fromkeys([item["id"] for item in worded["items"]] + ids))
    items = await asyncio.to_thread(journal_repo.items_by_ids, user_id, ids[:limit], limit)

    return {"items": items, "total": worded["total"], "matched": len(ids)}
