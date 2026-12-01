"""Answering the same question twice: the saved answer is sent again."""

import asyncio
import uuid

import repository
from turn import shared
from turn.shared import DOC_FIELDS, Context, Done, Token, TurnState, _logged

def answer_id_for(user_message_id: str) -> str:
    """The same question always gets the same answer id, so saving an
    answer twice can never leave two answers."""

    return str(uuid.uuid5(uuid.NAMESPACE_OID, f"{user_message_id}:assistant"))


def _results_from_saved(items: list[dict]) -> list[dict]:
    """Saved related messages and excerpts, back in the shape a Context event carries."""

    results = []

    for item in items:
        if not isinstance(item, dict):
            continue

        payload = {
            "role": item.get("role"),
            "content": item.get("content", ""),
            "timestamp": item.get("timestamp"),
        }

        if item.get("document_id"):
            for key in DOC_FIELDS:
                payload[key] = item.get(key)

        results.append({
            "id": item.get("id", ""),
            "score": item.get("score", 0.0),
            "payload": payload,
        })

    return results


def _replay(user_message_id: str, answer: dict) -> list:
    """The events of a turn that already happened, with no model call."""

    return [
        Context(_results_from_saved(answer["context"])),
        Token(answer["content"]),
        Done(
            user_message_id=user_message_id,
            assistant_message_id=answer["id"],
            answer=answer["content"],
        ),
    ]


@_logged("check_replay")
async def node_check_replay(state: TurnState) -> dict:
    """Look up what is already saved for this question id (the idempotency check).

    Skipped (saved = None) when the browser sent no id or asked to regenerate.
    """

    user_message_id = state.get("user_message_id")

    if not user_message_id or state.get("regenerate"):
        return {"saved": None}

    saved = await asyncio.to_thread(
        repository.get_turn_state,
        state["user_id"],
        state["conversation_id"],
        user_message_id,
    )

    return {"saved": saved}


def route_after_check(state: TurnState) -> str:
    """"replay" when the same question (same id, same text) was already answered."""

    saved = state.get("saved")

    if saved and saved["answer"] and saved["query"] == state["query"]:
        return "replay"

    return "fresh"


@_logged("replay")
async def node_replay(state: TurnState) -> dict:
    """Send the saved answer again: no model call, nothing new saved."""

    write = shared._writer()

    for event in _replay(state["user_message_id"], state["saved"]["answer"]):
        write(event)

    return {}
