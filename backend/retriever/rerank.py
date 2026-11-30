"""Second-stage ranking with a cross-encoder.

The first stage is a bi-encoder search: the question and every stored text are
embedded on their own (Gemini dense + BM25 sparse, fused with RRF in Qdrant).
That is fast, but it never looks at the question and a text together.

A cross-encoder reads (question, text) as one pair and scores how well the text
answers the question, which ranks much more precisely. It is too slow for a
whole collection, so it only re-orders the few dozen candidates the first
stage found. The model runs locally (fastembed / ONNX): no text leaves the
server and no API key is needed.

A failure (model download, memory, ...) is logged and the first-stage order is
kept: reranking can only make results better, never break the chat.
"""

import logging
import os
import threading
from typing import Callable, Sequence, TypeVar

logger = logging.getLogger(__name__)

RERANK_ENABLED = os.getenv("RERANK_ENABLED", "true").lower() not in ("0", "false", "no")

# Small and fast English model (about 80 MB). For other languages try
# "jinaai/jina-reranker-v2-base-multilingual" or "BAAI/bge-reranker-v2-m3-int8"
# (bigger and slower).
RERANK_MODEL = os.getenv("RERANK_MODEL", "Xenova/ms-marco-MiniLM-L-6-v2")

# The model reads about 512 tokens per pair; longer texts are cut first
RERANK_MAX_CHARS = int(os.getenv("RERANK_MAX_CHARS", "2000"))

T = TypeVar("T")

_model = None
_lock = threading.Lock()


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

    try:
        get_model()
    except Exception as error:
        logger.warning("Reranker could not be loaded (%s); search order is kept", type(error).__name__)


def scores(query: str, texts: Sequence[str]) -> list[float] | None:
    """One relevance score per text (higher = better), or None when
    reranking is off or fails."""

    if not RERANK_ENABLED or not query or len(texts) < 2:
        return None

    try:
        model = get_model()
        return [
            float(score)
            for score in model.rerank(query, [text[:RERANK_MAX_CHARS] for text in texts])
        ]
    except Exception as error:
        logger.warning("Rerank failed (%s); keeping the search order", type(error).__name__)
        return None


def reorder(query: str, items: Sequence[T], text_of: Callable[[T], str]) -> list[T]:
    """`items` best first by the cross-encoder. Ties and failures keep the
    order they came in (the first-stage ranking)."""

    found = scores(query, [text_of(item) for item in items])

    if found is None or len(found) != len(items):
        return list(items)

    order = sorted(range(len(items)), key=lambda position: (-found[position], position))

    logger.info(
        "Rerank: %d candidate(s), top moved from position %d",
        len(items),
        order[0] + 1,
    )

    return [items[position] for position in order]
