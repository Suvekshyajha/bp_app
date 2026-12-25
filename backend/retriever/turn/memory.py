"""The user's past messages: indexing, searching, cutting and forgetting,
plus the cut_old and load_history nodes.

Search index calls (store_message, delete_message_points, ...) are imported
here and only here, so tests replace them on this module.
"""

import asyncio
import logging
from datetime import timezone

import chat_spaces
import facts_repo
import repository
import summary
from facts_store import delete_fact_points
from qdrant_store import delete_message_points, store_message
from retrieval import retrieve_messages
from turn.jobs import _jobs, _spawn
from turn.shared import MessageNotFound, TurnState, _logged

logger = logging.getLogger("turn")

def _store(user_id: str, conversation_id: str, **message) -> None:
    """Put a message in the index with the space its chat is in. The chat may be moved while the text is
    embedded, before this message is there to be tagged: then its space is written again."""

    space_id = repository.conversation_space(user_id, conversation_id)
    store_message(
        user_id=user_id, conversation_id=conversation_id, **message,
        **({"space_id": space_id} if space_id else {}),
    )

    if repository.conversation_space(user_id, conversation_id) != space_id:
        chat_spaces.sync(user_id, conversation_id)


async def _index(
    user_id: str,
    conversation_id: str,
    role: str,
    content: str,
    message_id: str,
) -> None:
    """Add a message to Qdrant. SQLite is the source of truth, so a failure
    here is logged and never shown as a chat error."""

    try:
        async with _jobs:
            # The chat may have been deleted while this waited for its turn:
            # do not bring its text back into the index.
            if not await asyncio.to_thread(
                repository.conversation_exists, conversation_id
            ):
                return

            if await asyncio.to_thread(repository.forgotten_ids, [message_id]):
                return

            await asyncio.to_thread(
                _store,
                user_id=user_id,
                conversation_id=conversation_id,
                role=role,
                content=content,
                message_id=message_id,
            )

            # Deleted or forgotten while it was being embedded: take it out
            if not await asyncio.to_thread(repository.usable_ids, [message_id]):
                await asyncio.to_thread(delete_message_points, [message_id])
    except Exception:
        logger.exception("Could not index the %s message in Qdrant", role)


async def _retrieve(
    query: str,
    user_id: str,
    limit: int,
    vectors: dict | None = None,
    space_id: str = "",
) -> list[dict]:
    """Related older messages from all of the user's chats, or those of one space. If the search is
    down the chat still works from its history, just without the extra
    context."""

    # Only passed when the question was already embedded for the document search
    shared = {"vectors": vectors} if vectors is not None else {}

    if space_id:
        shared["space_id"] = space_id

    try:
        async with _jobs:
            return await asyncio.to_thread(
                retrieve_messages,
                query=query,
                user_id=user_id,
                limit=limit,
                **shared,
            )
    except Exception:
        logger.exception("Retrieval failed; answering without it")
        return []


async def _cut_from(user_id: str, conversation_id: str, message_id: str) -> None:
    """Delete one message and everything after it (SQLite and the search index).

    Used by edit, regenerate and retry. If the message is not in this chat
    (a brand-new question) there is nothing to delete.
    """

    ids = await asyncio.to_thread(
        repository.message_ids_from, user_id, conversation_id, message_id
    )

    if not ids:
        return

    # Search index first, like delete_conversation: if it fails nothing is
    # deleted and the same request can simply be sent again. Facts taken
    # only from these messages go too.
    await asyncio.to_thread(delete_message_points, ids)
    await asyncio.to_thread(
        delete_fact_points, await asyncio.to_thread(facts_repo.orphaned_by, ids)
    )
    await asyncio.to_thread(repository.delete_messages, conversation_id, ids)
    # A chat that continues this one carried these messages in its summary
    _spawn(summary.refresh_carried(conversation_id))


async def set_message_forgotten(
    user_id: str,
    conversation_id: str,
    message_id: str,
    forgotten: bool,
) -> list[str]:
    """Forget a question and its answer, or remember them again. Returns the ids.

    Forgotten messages leave the search index and are no longer used as history
    or sources. They stay in the chat. Safe to run twice. If the search index
    fails, nothing changes and the same request can be sent again.
    """

    messages = await asyncio.to_thread(
        repository.exchange_of, user_id, conversation_id, message_id
    )

    if not messages:
        raise MessageNotFound(message_id)

    ids = [message["id"] for message in messages]

    if forgotten:
        await asyncio.to_thread(delete_message_points, ids)
        await asyncio.to_thread(
            delete_fact_points, await asyncio.to_thread(facts_repo.orphaned_by, ids)
        )
        await asyncio.to_thread(repository.set_forgotten, conversation_id, ids, True)
        # Again: a message still being indexed may have arrived in between
        await asyncio.to_thread(delete_message_points, ids)
        _spawn(summary.refresh_carried(conversation_id))
        return ids

    # Index first: until the flag is cleared these results are filtered out
    for message in messages:
        written = message["created_at"]

        async with _jobs:
            await asyncio.to_thread(
                _store,
                user_id=user_id,
                conversation_id=conversation_id,
                role=message["role"],
                content=message["content"],
                message_id=message["id"],
                timestamp=(
                    written if written.tzinfo else written.replace(tzinfo=timezone.utc)
                ),
            )

    await asyncio.to_thread(repository.set_forgotten, conversation_id, ids, False)
    _spawn(summary.refresh_carried(conversation_id))

    return ids


# Most search hits looked at when the user searches their memories
MEMORY_SEARCH_LIMIT = 20


async def search_memories(user_id: str, text: str) -> list[dict]:
    """The remembered exchanges related to `text`, best match first. A failing
    search raises: an empty list would wrongly say nothing is remembered."""

    async with _jobs:
        hits = await asyncio.to_thread(
            retrieve_messages,
            query=text,
            user_id=user_id,
            limit=MEMORY_SEARCH_LIMIT,
        )

    memories = await asyncio.to_thread(
        repository.memories_for, user_id, [hit["id"] for hit in hits]
    )

    return [memory for memory in memories if not memory["forgotten"]]


@_logged("cut_old")
async def node_cut_old(state: TurnState) -> dict:
    """Edit / regenerate / retry: remove the old question and everything after it."""

    user_message_id = state.get("user_message_id")

    if user_message_id:
        await _cut_from(state["user_id"], state["conversation_id"], user_message_id)

    return {}


@_logged("load_history")
async def node_load_history(state: TurnState) -> dict:
    """What was said earlier in THIS chat (before the new question is saved):
    the summary of its oldest part, and the messages after it."""

    rolling, history = await asyncio.to_thread(
        repository.load_history_with_summary, state["conversation_id"]
    )
    carried = await asyncio.to_thread(
        repository.load_carried_summary, state["conversation_id"]
    )

    return {"history": history, "summary": rolling, "carried_summary": carried}
