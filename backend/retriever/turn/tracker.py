"""Number records in a chat: logging, totals and corrections.

  cut_old -> read_tracker --nothing for us--> load_history ... (ordinary chat)
                  |
                  v
            answer_tracker --records to approve--> approve_facts -> save_facts
                  |
                  v (a total, a question, "nothing to correct", "already saved")
                 END

read_tracker is code first: a message that is not log-shaped or a total
question costs nothing. Only a log-shaped message makes one model call, and
what the model returns is used only if it is also in the user's own words
(tracker_parse). answer_tracker writes fixed text, never model text. A total
is added up from the saved records. A log or correction is only proposed:
nothing is saved until the user approves the card (the same pause as facts).

State and card items carry amounts as text and days as ISO text, because the
paused graph is saved and its serialiser takes no Decimal or date.
"""

import asyncio
import logging
from datetime import date
from decimal import Decimal

import facts_repo
import journal_dates
import llm
import repository
import tracker_parse
import tracker_repo
from turn import answer as answering
from turn import approval, care, shared
from turn.replay import answer_id_for
from turn.shared import Context, Done, FactsProposed, Token, TurnState, _logged

logger = logging.getLogger("turn")


def _plain(values: dict) -> dict:
    """The same values as text, so they can be saved with the paused graph."""

    return {
        key: (str(value) if isinstance(value, Decimal) else value.isoformat() if isinstance(value, date) else value)
        for key, value in values.items()
    }


def _typed(values: dict) -> dict:
    return {**values, "amount": Decimal(values["amount"]), "date": date.fromisoformat(values["date"])}


@_logged("read_tracker")
async def node_read_tracker(state: TurnState) -> dict:
    """Decide, by code, whether this message is for the trackers. Most are not."""

    message = state["query"]

    if state.get("document_ids") or care.looks_at_risk(message):
        return {"tracker": None}

    asks = tracker_parse.asks_for_total(message)

    if not asks and not tracker_parse.looks_like_log(message):
        return {"tracker": None}

    user_id = state["user_id"]
    today = journal_dates.local_today(state.get("time_zone") or "")
    categories = await asyncio.to_thread(tracker_repo.categories, user_id)

    if asks:
        units = await asyncio.to_thread(tracker_repo.units, user_id)
        asked = tracker_parse.read_query(message, today, categories, units)

        if not asked:
            return {"tracker": None}

        return {"tracker": {"kind": "query", **_plain({k: asked[k] for k in ("from", "to")}),
                            "category": asked["category"], "unit": asked["unit"], "label": asked["label"]}}

    correcting = tracker_parse.is_correction(message)
    last = None

    if correcting:
        last = await asyncio.to_thread(tracker_repo.latest_in_conversation, user_id, state["conversation_id"])

        if last is None:
            return {"tracker": {"kind": "correct", "target": None}}

    try:
        items = await llm.extract_records(message, categories, last)
    except Exception as error:  # a failed extra call must not break the chat
        logger.warning("Record extraction failed (%s)", type(error).__name__)
        items = []

    if not items:
        return {"tracker": None}

    if correcting:
        changes = tracker_parse.ground_correction(items[0], message, today)

        if not changes:
            return {"tracker": None}

        return {"tracker": {"kind": "correct", "target": _plain(last), "changes": _plain(changes)}}

    records, missing = tracker_parse.ground(items, message, today)

    if not records and not missing:
        return {"tracker": None}

    return {"tracker": {"kind": "log", "records": [_plain(r) for r in records], "missing": missing}}


def route_after_read(state: TurnState) -> str:
    return "tracker" if state.get("tracker") else "chat"


async def _totals_reply(user_id: str, found: dict) -> str:
    rows = await asyncio.to_thread(
        tracker_repo.totals, user_id, date.fromisoformat(found["from"]), date.fromisoformat(found["to"]),
        found.get("category"),
    )

    if found.get("unit"):
        rows = [row for row in rows if row["unit"] == found["unit"]]

    scope = " ".join(part for part in (found.get("category"), found["label"]) if part)

    return tracker_parse.total_sentence(rows, scope) if rows else tracker_parse.no_records(scope)


def _correction(found: dict) -> tuple[str, list[dict]]:
    """The checked update: the record as it is now, with only the stated fields changed."""

    last = _typed(found["target"])
    new = {**found["target"], **found["changes"]}

    change = {
        "kind": "record", "op": "update", "text": "", "previous": tracker_parse.describe(last),
        "record_id": last["id"], "amount": new["amount"], "unit": new["unit"],
        "category": new["category"], "date": new["date"], "date_assumed": False,
    }

    return tracker_parse.card_intro(1), [change]


async def _log(state: TurnState, found: dict) -> tuple[str, list[dict]]:
    if found["missing"]:
        return tracker_parse.question_for(found["missing"][0]), []

    fresh: list[dict] = []
    repeat = None

    for record in found["records"]:
        typed = _typed(record)
        again = await asyncio.to_thread(
            tracker_repo.find_repeat, state["user_id"], state["conversation_id"], typed["amount"],
            typed["unit"], typed["category"], typed["date"],
        )

        if again:
            repeat = repeat or again
        else:
            fresh.append({"kind": "record", "op": "add", "text": "", "previous": "", **record})

    if not fresh:
        return tracker_parse.already_saved(repeat), []

    return tracker_parse.card_intro(len(fresh)), fresh


@_logged("answer_tracker")
async def node_answer_tracker(state: TurnState) -> dict:
    """Save the question, reply in fixed text and, for a log or a correction,
    propose the records for approval. Nothing is saved to the records here."""

    write = shared._writer()
    found = state.get("tracker") or {}
    saved = await answering.node_save_question(state)
    question_id = saved["user_message_id"]
    write(Context([]))

    changes: list[dict] = []

    if found.get("kind") == "query":
        reply = await _totals_reply(state["user_id"], found)
    elif found.get("kind") == "correct" and found.get("target"):
        reply, changes = _correction(found)
    elif found.get("kind") == "correct":
        reply = tracker_parse.nothing_to_correct()
    else:
        reply, changes = await _log(state, found)

    write(Token(reply))
    answer_id = await asyncio.to_thread(
        repository.add_message, state["conversation_id"], "assistant", reply, [], answer_id_for(question_id)
    )
    write(Done(user_message_id=question_id, assistant_message_id=answer_id, answer=reply))
    logger.info("Number records: kind=%s items=%d", found.get("kind"), len(changes))

    result = {"user_message_id": question_id, "assistant_message_id": answer_id, "answer": reply, "tracker": None}

    if not changes:
        return {**result, "fact_changes": []}

    items = [approval._card_item(index, change) for index, change in enumerate(changes)]

    await asyncio.to_thread(
        facts_repo.save_proposal, state["thread_id"], state["user_id"], state["conversation_id"], question_id, items
    )
    write(FactsProposed(
        thread_id=state["thread_id"], user_message_id=question_id, assistant_message_id=answer_id, items=items,
    ))

    return {**approval._CLEARED_BEFORE_PAUSE, **result, "fact_changes": changes}
