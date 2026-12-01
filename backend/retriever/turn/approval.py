"""Facts about the user, saved only after the user approves them."""

import asyncio

import facts
import facts_repo
from turn import shared
from turn.shared import FactsProposed, TurnState, _logged

# ---------- Facts about the user, approved by the user ----------
#
# generate -> propose_facts --none--> END
#                  |some
#                  v
#            approve_facts (interrupt: the graph pauses here)
#                  |  resumed by resolve_facts with the user's decision
#                  v
#             save_facts -> END

# Big working data the paused graph does not need. Cleared before the pause,
# so the saved state holds as little text as possible.
_CLEARED_BEFORE_PAUSE = {
    "history": [],
    "summary": "",
    "chat_results": [],
    "doc_results": [],
    "results": [],
    "facts": [],
    "library": [],
    "vectors": None,
    "answer": "",
    "saved": None,
}


@_logged("propose_facts")
async def node_propose_facts(state: TurnState) -> dict:
    """Ask which facts this question suggests (nothing is saved here). If
    there are some, tell the browser and clear the working data."""

    # No saved answer (the model failed): nothing to remember from it
    if not state.get("assistant_message_id"):
        return {"fact_changes": []}

    history = state.get("history") or []
    previous_answer = (
        history[-1]["content"] if history and history[-1]["role"] == "assistant" else ""
    )

    changes = await facts.propose_facts(
        state["user_id"],
        state["query"],
        previous_answer,
        state.get("care_level") or "normal",
    )

    if not changes:
        return {"fact_changes": []}

    items = [
        {
            "index": index,
            "op": change["op"],
            "text": change.get("text", ""),
            "previous": change.get("previous", ""),
        }
        for index, change in enumerate(changes)
    ]

    await asyncio.to_thread(
        facts_repo.save_proposal,
        state["thread_id"],
        state["user_id"],
        state["conversation_id"],
        state["user_message_id"],
        items,
    )

    shared._writer()(
        FactsProposed(
            thread_id=state["thread_id"],
            user_message_id=state["user_message_id"],
            assistant_message_id=state["assistant_message_id"],
            items=items,
        )
    )

    return {**_CLEARED_BEFORE_PAUSE, "fact_changes": changes}


def route_after_propose(state: TurnState) -> str:
    return "approve" if state.get("fact_changes") else "end"


@_logged("approve_facts")
async def node_approve_facts(state: TurnState) -> dict:
    """Pause until the user decides. Resumed with a list of
    {"index", "approve", "text"?} (resolve_facts)."""

    from langgraph.types import interrupt

    decisions = interrupt({"thread_id": state["thread_id"]})

    return {"fact_decisions": decisions if isinstance(decisions, list) else []}


@_logged("save_facts")
async def node_save_facts(state: TurnState) -> dict:
    """Save only what the user approved, with their wording."""

    changes = state.get("fact_changes") or []
    approved = []

    for decision in state.get("fact_decisions") or []:
        index = decision.get("index")

        if not decision.get("approve") or not isinstance(index, int):
            continue

        if not 0 <= index < len(changes):
            continue

        change = dict(changes[index])
        text = " ".join(str(decision.get("text") or "").split())

        if text and change["op"] != "confirm":
            change["text"] = text[: facts_repo.MAX_FACT_CHARS]

        approved.append(change)

    remembered = await facts.save_approved_facts(
        state["user_id"],
        state["conversation_id"],
        state["user_message_id"],
        approved,
    )

    return {"remembered": remembered, "fact_changes": [], "fact_decisions": []}
