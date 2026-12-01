"""Searching past messages and documents: plan_search, retrieve_chat,
retrieve_docs, review_search and the one retry_search."""

import asyncio
import logging
import os

import doc_retrieval
import doc_summary
import facts
import repository
from embeddings import embed_query
from turn import memory
from turn.jobs import _jobs
from turn.shared import DocumentNotFound, DocumentNotReady, TurnState, _logged

logger = logging.getLogger("turn")

# How many related older messages (from any of the user's chats) to add on top
# of this chat's history
RETRIEVAL_LIMIT = 5

# How many document excerpts one question may use. The chunks next to the best
# ones come on top of this (see doc_retrieval.NEIGHBOR_HITS); the prompt
# budget in llm.py decides how many of them the model actually sees.
DOCUMENT_CONTEXT_LIMIT = 6


def drop_messages_already_in_history(
    results: list[dict],
    history: list[dict],
) -> list[dict]:
    """Remove retrieved messages the model already gets as chat history.

    Retrieval also searches the chat the history comes from, so the most
    similar messages are often the recent ones. Sending them twice wastes context.
    """
    seen = {(turn["role"], turn["content"]) for turn in history}

    return [
        item
        for item in results
        if (
            item.get("payload", {}).get("role"),
            item.get("payload", {}).get("content"),
        ) not in seen
    ]


async def _embed(query: str) -> dict | None:
    """Embed the question once, for the chat search AND the document search.

    If the embedding fails the searches simply find nothing: the chat still
    answers from its history.
    """

    try:
        async with _jobs:
            return await asyncio.to_thread(embed_query, query)
    except Exception:
        logger.exception("Could not embed the question; answering without search")
        return None


async def _check_documents(user_id: str, document_ids: list[str]) -> None:
    """Every document must exist, belong to this user and be ready.

    Runs before anything is saved, so the same message can be sent again later.
    A missing document is reported first: it must not reveal whether someone
    else's document exists (the user id is part of every lookup).
    """

    states = await asyncio.to_thread(
        doc_retrieval.document_states, user_id, document_ids
    )

    if any(states.get(document_id, "missing") == "missing" for document_id in document_ids):
        raise DocumentNotFound()

    if any(states.get(document_id) == "processing" for document_id in document_ids):
        raise DocumentNotReady()


async def _list_library(user_id: str) -> list[dict]:
    """The user's finished documents: [{"document_id", "filename"}].

    Used when the user chose no document. A failure is logged and means "no
    documents": the chat still answers, as it did before documents existed.
    """

    try:
        async with _jobs:
            return await asyncio.to_thread(doc_retrieval.list_documents, user_id)
    except Exception:
        logger.exception("Could not list the documents; answering without them")
        return []


async def _retrieve_documents(
    vectors: dict | None,
    user_id: str,
    document_ids: list[str] | None,
    limit: int,
    query: str | None = None,
    min_similarity: float | None = None,
) -> list[dict]:
    """The best excerpts of the chosen documents, or of ALL the user's documents
    when `document_ids` is None. `min_similarity` overrides the cutoff (only
    the retry of a whole-library search uses it). A failing search must not stop the chat, so it
    is logged and the answer is written without it."""

    if vectors is None:
        return []

    try:
        async with _jobs:
            return await asyncio.to_thread(
                doc_retrieval.retrieve_document_chunks,
                query_vectors=vectors,
                user_id=user_id,
                document_ids=document_ids,
                limit=limit,
                query=query,
                **({"min_similarity": min_similarity} if min_similarity is not None else {}),
            )
    except Exception:
        logger.exception("Document search failed; answering without it")
        return []


@_logged("plan_search")
async def node_plan_search(state: TurnState) -> dict:
    """List the user's documents (only if none were chosen, and not already listed
    by rewrite_question) and embed the search query once.

    With no documents chosen and none in the library there is nothing to embed
    for a document search, so `vectors` stays None, exactly as before.
    """

    document_ids = state.get("document_ids") or []
    library: list[dict] = []

    if not document_ids:
        library = (
            state["library"] if "library" in state
            else await _list_library(state["user_id"])
        )

    query = state.get("search_query") or state["query"]
    vectors = await _embed(query) if (document_ids or library) else None

    return {"library": library, "vectors": vectors}


@_logged("retrieve_chat")
async def node_retrieve_chat(state: TurnState) -> dict:
    """Related older messages of any chat, without the ones already in the history."""

    history = state.get("history") or []
    query = state.get("search_query") or state["query"]

    found, known = await asyncio.gather(
        memory._retrieve(query, state["user_id"], RETRIEVAL_LIMIT + len(history), state.get("vectors")),
        facts.relevant_facts(state["user_id"], query, state.get("vectors")),
    )

    if found:
        # The index should hold neither forgotten nor deleted messages, but
        # only SQL knows for sure
        usable = await asyncio.to_thread(
            repository.usable_ids, [item["id"] for item in found]
        )
        found = [item for item in found if item["id"] in usable]

    return {
        "chat_results": drop_messages_already_in_history(found, history)[:RETRIEVAL_LIMIT],
        "facts": known,
    }


@_logged("retrieve_docs")
async def node_retrieve_docs(state: TurnState) -> dict:
    """Excerpts of the chosen documents, or of the whole library when none were chosen."""

    document_ids = state.get("document_ids") or []
    doc_results: list[dict] = []

    # "Summarize this" about chosen documents: all of them, not the best
    # matches (doc_summary.py). None means it failed: search as usual.
    if document_ids and doc_summary.wants_whole_document(state["query"]):
        whole = await doc_summary.whole_document_context(state["user_id"], list(document_ids))

        if whole:
            return {"doc_results": whole}

    if document_ids:
        doc_results = await _retrieve_documents(
            state.get("vectors"), state["user_id"], list(document_ids), DOCUMENT_CONTEXT_LIMIT,
            state.get("search_query") or state["query"],
        )
    elif state.get("library"):
        doc_results = await _retrieve_documents(
            state.get("vectors"), state["user_id"], None, DOCUMENT_CONTEXT_LIMIT,
            state.get("search_query") or state["query"],
        )

    return {"doc_results": doc_results}


# ---------- A second search when the first found nothing ----------
#
# [retrieve_chat | retrieve_docs | assess_care] -> review_search
#     --found something, or no documents to search--> emit_context
#     --documents but no excerpt--> retry_search -> emit_context

# The looser cutoff of the retry of a whole-library search (the first search
# uses doc_retrieval.MIN_SIMILARITY). Chosen documents have no cutoff anyway.
RETRY_MIN_SIMILARITY = float(os.getenv("RETRY_MIN_SIMILARITY", "0.35"))


@_logged("review_search")
async def node_review_search(state: TurnState) -> dict:
    """Waits for the three parallel steps; route_after_search decides."""

    return {}


def route_after_search(state: TurnState) -> str:
    wanted = bool(state.get("document_ids") or state.get("library"))

    if wanted and not state.get("doc_results") and not state.get("search_retried"):
        return "retry"

    return "ok"


@_logged("retry_search")
async def node_retry_search(state: TurnState) -> dict:
    """Search the documents once more, with the other wording of the
    question (the original if the rewrite was used, else the rewrite) and,
    for the whole library, a looser cutoff. If this finds nothing too, the
    model is told so (no_document_match) and says it instead of guessing."""

    query = state["query"]
    first = state.get("search_query") or query
    again = query if first != query else first

    vectors = state.get("vectors") if again == first else await _embed(again)
    document_ids = state.get("document_ids") or []

    if document_ids:
        found = await _retrieve_documents(
            vectors, state["user_id"], list(document_ids), DOCUMENT_CONTEXT_LIMIT, again
        )
    else:
        found = await _retrieve_documents(
            vectors, state["user_id"], None, DOCUMENT_CONTEXT_LIMIT, again,
            min_similarity=RETRY_MIN_SIMILARITY,
        )

    logger.info("Search retry: %d excerpt(s)", len(found))  # a count, never the text

    return {
        "doc_results": found,
        "search_retried": True,
        "no_document_match": not found,
    }
