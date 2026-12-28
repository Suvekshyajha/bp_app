"""Running a turn through the graph, and resuming one paused for approval."""

import asyncio
import types
import uuid
from contextlib import aclosing

import facts_repo
import repository
from repository import ConversationNotFound
from turn import (
    answer, approval, care, guard, journal, memory, online, planning, replay, rewrite, search, shared, tracker,
)
from turn.jobs import _claim, _release
from turn.shared import ProposalNotFound

async def resolve_facts(user_id: str, thread_id: str, decisions: list[dict]) -> list[str]:
    """resolve_proposal, giving only the texts of the saved facts."""

    return (await resolve_proposal(user_id, thread_id, decisions))["remembered"]


async def resolve_proposal(user_id: str, thread_id: str, decisions: list[dict]) -> dict:
    """Resume a turn paused at approve_facts with the user's decision.
    Returns the texts of the facts that were saved.

    The proposal is claimed (deleted) first, so it can be decided only once.
    Raises ProposalNotFound if there is no such proposal for this user.
    """

    from langgraph.types import Command

    from graph_store import saver
    from turn_graph import get_graph

    proposal = await asyncio.to_thread(facts_repo.claim_proposal, user_id, thread_id)

    if proposal is None:
        raise ProposalNotFound(thread_id)

    if not await asyncio.to_thread(saver.restore, thread_id):
        raise ProposalNotFound(thread_id)  # its question was deleted meanwhile

    config = {"configurable": {"thread_id": thread_id}}

    try:
        result = await get_graph(_graph_nodes()).ainvoke(
            Command(resume=decisions), config, durability="exit"
        )
    except Exception:
        # Let the user try again: the thread goes back to SQL, the proposal too
        await asyncio.to_thread(saver.persist, thread_id)
        await asyncio.to_thread(facts_repo.put_back_proposal, proposal, user_id)
        raise

    await asyncio.to_thread(saver.forget, thread_id)

    return {
        "remembered": list((result or {}).get("remembered") or []),
        "journaled": int((result or {}).get("journaled") or 0),
        "recorded": int((result or {}).get("recorded") or 0),
        "reminded": int((result or {}).get("reminded") or 0),
        "reminder_problem": str((result or {}).get("reminder_problem") or ""),
        # where the budget cards of the saved records belong: the answer to the question they came from
        "recorded_lists": list((result or {}).get("recorded_lists") or []),
        "assistant_message_id": replay.answer_id_for(proposal["message_id"]),
    }


# The modules that hold graph nodes (functions named node_*)
_NODE_MODULES = (guard, replay, memory, rewrite, planning, search, care, online, answer, approval, journal, tracker)


def _graph_nodes() -> types.SimpleNamespace:
    """The graph pieces from every module of this package, handed to
    turn_graph.get_graph(). Read at call time, so a node a test replaced on
    its module is the one wired in."""

    nodes = {
        name: getattr(module, name)
        for module in _NODE_MODULES
        for name in dir(module)
        if name.startswith("node_")
    }

    return types.SimpleNamespace(
        TurnState=shared.TurnState,
        route_after_check=replay.route_after_check,
        route_after_input=guard.route_after_input,
        route_after_cut=journal.route_after_cut,
        route_after_read=tracker.route_after_read,
        route_after_propose=approval.route_after_propose,
        route_after_search=search.route_after_search,
        route_parts=planning.route_parts,
        **nodes,
    )


async def run_turn(
    user_id: str,
    conversation_id: str,
    query: str,
    user_message_id: str | None = None,
    regenerate: bool = False,
    document_ids=(),
    web_mode: str = "",
    time_zone: str = "",
    space_id: str = "",
):
    """Yield Context, then Token (many), then Done. Raise on failure.

    `document_ids` are the documents the user chose to search besides the
    chat. They are checked first: DocumentNotFound (missing or someone else's)
    or DocumentNotReady (still processing) is raised before anything is
    claimed, saved or sent to the model. When it is empty, ALL the user's
    finished documents are searched instead (nobody else's, ever).

    `space_id` is the space a new chat is made in; a chat that exists keeps
    its own.

    `user_message_id` is the idempotency key: the id the browser chose for
    this question. Sending the same question with the same id again is safe:

      - Already answered, same text:  the saved answer is replayed. No model
        call, nothing new saved.
      - Still being answered:         waits for that turn, then replays it
        (TurnInProgress if it takes longer than CLAIM_WAIT_SECONDS).
      - Saved but never answered (the model failed), or the text changed
        (edit), or `regenerate` is True:  that message and everything after
        it are deleted and the question is answered again.
    """

    # The chat must exist and belong to this user
    allowed = await asyncio.to_thread(
        repository.get_or_create_conversation,
        user_id,
        conversation_id,
        query,
        space_id,
    )

    if not allowed:
        raise ConversationNotFound(conversation_id)

    # The chat's own space, not the one in the request: a chat that exists keeps its own
    space_id = await asyncio.to_thread(repository.conversation_space, user_id, conversation_id) or ""

    document_ids = list(dict.fromkeys(document_ids or ()))

    if document_ids:
        await search._check_documents(user_id, document_ids)

    key = (conversation_id, user_message_id) if user_message_id else None

    if key:
        await _claim(key)

    try:
        # Imported here, not at the top: turn_graph imports this module
        from turn_graph import get_graph

        from graph_store import saver

        # A new thread for every run, so nothing carries over between runs
        thread_id = str(uuid.uuid4())
        config = {"configurable": {"thread_id": thread_id}}
        graph = get_graph(_graph_nodes())

        state = {
            "user_id": user_id,
            "conversation_id": conversation_id,
            "query": query,
            "user_message_id": user_message_id,
            "regenerate": regenerate,
            "document_ids": document_ids,
            "space_id": space_id,
            "web_mode": web_mode,
            "time_zone": time_zone,
            "thread_id": thread_id,
        }

        try:
            # durability="exit": the checkpointer is written once, when the
            # run ends or pauses, never per node or per token
            async with aclosing(
                graph.astream(state, config, stream_mode="custom", durability="exit")
            ) as events:
                async for event in events:
                    yield event

        finally:
            await asyncio.shield(_keep_if_paused(graph, saver, config, thread_id))

    finally:
        if key:
            _release(key)


async def _keep_if_paused(graph, saver, config: dict, thread_id: str) -> None:
    """After a run: keep its thread if it paused for approval, else delete it."""

    try:
        snapshot = await graph.aget_state(config)
        # Not `snapshot.next`: a run that was stopped half-way has a next step too, and nobody would ever resume it
        paused = bool(snapshot.interrupts)
    except Exception:
        paused = False

    if paused:
        await asyncio.to_thread(saver.persist, thread_id)
    else:
        await asyncio.to_thread(saver.forget, thread_id)
