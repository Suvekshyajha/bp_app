"""Second-stage ranking with a cross-encoder.

The first stage is a bi-encoder search: the question and every stored text are
embedded on their own (Gemini dense + BM25 sparse, fused with RRF in Qdrant).
That is fast, but it never looks at the question and a text together.

A cross-encoder reads (question, text) as one pair and scores how well the text
answers the question, which ranks much more precisely. It is too slow for a
whole collection, so it only re-orders the few dozen candidates the first
stage found.

Two providers (RERANK_PROVIDER):
  cohere: Cohere's Rerank API (COHERE_API_KEY). Uses no memory here, which
          matters on a small host. The question and candidate texts are sent
          to Cohere.
  local:  a small model run here with fastembed / ONNX (about 80 MB on disk,
          more in memory). No text leaves the server and no key is needed.
The default is cohere when COHERE_API_KEY is set, local otherwise.

A failure (no key, rate limit, timeout, model download, memory, ...) is
logged without any text and the first-stage order is kept: reranking can only
make results better, never break the chat.
"""

import logging
import os
import threading
import time
from typing import Callable, Sequence, TypeVar

from common import resilience

logger = logging.getLogger(__name__)

RERANK_ENABLED = os.getenv("RERANK_ENABLED", "true").lower() not in ("0", "false", "no")

COHERE_API_KEY = os.getenv("COHERE_API_KEY", "").strip()
COHERE_RERANK_URL = "https://api.cohere.com/v2/rerank"

RERANK_PROVIDER = (
    os.getenv("RERANK_PROVIDER", "").strip().lower()
    or ("cohere" if COHERE_API_KEY else "local")
)
if RERANK_PROVIDER not in ("cohere", "local"):
    raise ValueError("RERANK_PROVIDER must be cohere or local")

# cohere: a fast multilingual model, since it runs before every answer.
# local: small and fast English model (about 80 MB). For other languages try
# "jinaai/jina-reranker-v2-base-multilingual" or "BAAI/bge-reranker-v2-m3-int8"
# (bigger and slower).
RERANK_MODEL = os.getenv("RERANK_MODEL") or (
    "rerank-v4.0-fast" if RERANK_PROVIDER == "cohere" else "Xenova/ms-marco-MiniLM-L-6-v2"
)

# The API call happens while the user waits for the answer: give up quickly
RERANK_TIMEOUT_SECONDS = float(os.getenv("RERANK_TIMEOUT_SECONDS", "3"))

# The model reads about 512 tokens per pair; longer texts are cut first
RERANK_MAX_CHARS = int(os.getenv("RERANK_MAX_CHARS", "2000"))

T = TypeVar("T")

_model = None
_lock = threading.Lock()

# After a 429 (rate limit or the trial key's monthly limit) the API is not
# called again until this time.monotonic() value
_paused_until = 0.0


def get_model():
    """The cross-encoder, loaded once on first use."""

    global _model

    if _model is None:
        with _lock:
            if _model is None:
                from fastembed.rerank.cross_encoder import TextCrossEncoder

                _model = TextCrossEncoder(model_name=RERANK_MODEL)

    return _model


def warm_up() -> None:
    """Load the model at start up, so the first question is not slow. A
    failure here only means reranking is skipped."""

    if not RERANK_ENABLED:
        return

    if RERANK_PROVIDER == "cohere":
        # Nothing to load. No test call: it would use up the key's quota.
        if not COHERE_API_KEY:
            logger.warning("RERANK_PROVIDER=cohere without COHERE_API_KEY; search order is kept")
        else:
            logger.info("Reranking with Cohere (%s)", RERANK_MODEL)
        return

    try:
        get_model()
    except Exception as error:
        logger.warning("Reranker could not be loaded (%s); search order is kept", type(error).__name__)


def scores(query: str, texts: Sequence[str]) -> list[float] | None:
    """One relevance score per text (higher = better), or None when
    reranking is off or fails."""

    if not RERANK_ENABLED or not query or len(texts) < 2:
        return None

    texts = [text[:RERANK_MAX_CHARS] for text in texts]

    try:
        if RERANK_PROVIDER == "cohere":
            return _cohere_scores(query, texts)

        model = get_model()
        return [float(score) for score in model.rerank(query, texts)]
    except Exception as error:
        logger.warning("Rerank failed (%s); keeping the search order", type(error).__name__)
        return None


def _cohere_scores(query: str, texts: list[str]) -> list[float] | None:
    """Scores from Cohere's Rerank API, in the order of `texts`."""

    global _paused_until

    if not COHERE_API_KEY:
        return None

    if time.monotonic() < _paused_until:
        return None

    import httpx

    try:
        with resilience.provider("cohere").call_sync("rerank") as call:
            response = httpx.post(
                COHERE_RERANK_URL,
                headers={"Authorization": f"Bearer {COHERE_API_KEY}"},
                json={"model": RERANK_MODEL, "query": query, "documents": texts},
                timeout=RERANK_TIMEOUT_SECONDS,
            )
            call.status(response.status_code)
    except resilience.Unavailable:
        return None  # Cohere is failing or busy: keep the search order, no waiting

    if response.status_code == 429:
        try:
            wait = float(response.headers.get("retry-after", "60"))
        except ValueError:
            wait = 60.0
        _paused_until = time.monotonic() + max(wait, 1.0)
        logger.warning("Cohere rerank rate limit reached; pausing it for %d s", int(wait))
        return None

    if response.status_code != 200:
        # Status only: the body could echo the texts
        logger.warning("Cohere rerank failed: HTTP %d; keeping the search order", response.status_code)
        return None

    found = [0.0] * len(texts)
    seen = set()

    for result in response.json().get("results", []):
        position = result["index"]
        if not 0 <= position < len(texts):
            return None
        found[position] = float(result["relevance_score"])
        seen.add(position)

    # Every text must have a score, or the order would be made up
    return found if len(seen) == len(texts) else None


def reorder(
    query: str,
    items: Sequence[T],
    text_of: Callable[[T], str],
    source_of: Callable[[T], str] | None = None,
) -> list[T]:
    """`items` best first by the cross-encoder. Ties and failures keep the
    order they came in (the first-stage ranking).

    `source_of` says what a text is part of. A text like "the warranty is 2
    years" does not say of which product, so it is scored alone and with its
    source in front, and the mean counts: with the source only, passages of a
    document that opens like the question push better ones out."""

    texts = [text_of(item) for item in items]
    sources = [source_of(item) for item in items] if source_of else []

    if len(texts) > 1 and any(sources):  # in the same call, so Cohere counts one search
        both = scores(query, texts + [f"{source}\n{text}" if source else text for source, text in zip(sources, texts)])
        found = both and [(alone + placed) / 2 for alone, placed in zip(both, both[len(texts):])]
    else:
        found = scores(query, texts)

    if found is None or len(found) != len(items):
        return list(items)

    order = sorted(range(len(items)), key=lambda position: (-found[position], position))

    logger.info(
        "Rerank: %d candidate(s), top moved from position %d",
        len(items),
        order[0] + 1,
    )

    return [items[position] for position in order]
