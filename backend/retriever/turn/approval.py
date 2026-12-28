"""Facts about the user, saved only after the user approves them."""

import asyncio
import uuid
from datetime import date, datetime, timedelta, timezone

import facts
import facts_repo
import journal_repo
import records_client
import records_pb2
import reminder_chat
import tracker_lists
import tracker_parse
import tracker_workout
import tracker_repo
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

    # Passed only when known: test fakes take the four arguments
    zone = {"time_zone": state["time_zone"]} if state.get("time_zone") else {}

    changes = await facts.propose_facts(
        state["user_id"],
        state["query"],
        previous_answer,
        state.get("care_level") or "normal",
        **zone,
    )

    if not changes:
        return {"fact_changes": []}

    items = [_card_item(index, change) for index, change in enumerate(changes)]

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


def _card_item(index: int, change: dict) -> dict:
    """What the approval card shows for one proposed fact or entry."""

    item = {
        "index": index,
        "kind": change.get("kind") or "fact",  # proposals saved before journals had none
        "op": change["op"],
        "text": change.get("text", ""),
        "previous": change.get("previous", ""),
    }

    if item["kind"] == "journal":
        item.update(title=change.get("title", ""), date=change.get("date", ""),
                    date_unsure=bool(change.get("date_unsure")))

    if item["kind"] == "record":
        item.update(amount=change.get("amount", ""), unit=change.get("unit", ""),
                    category=change.get("category", ""), date=change.get("date", ""),
                    date_assumed=bool(change.get("date_assumed")),
                    list_id=change.get("list_id", ""), list_name=change.get("list_name", ""))
        detail = change.get("detail") or {}
        item.update(
            sets=detail.get("sets", 0), reps=detail.get("reps", 0), weight=detail.get("weight", ""),
            weight_unit=detail.get("weight_unit", ""), minutes=detail.get("minutes", 0),
            detail_text=tracker_workout.describe(detail),
        )

    if item["kind"] == "reminder":
        item.update(date=change["date"], time=change["time"], repeat=change["repeat"])

    return item


async def _save_reminders(state: TurnState, approved: list[dict]) -> tuple[int, str]:
    """Set the approved reminders, with the day and time on the card. Returns how many were set, and why one was
    not: the user may have waited with the card until its time had passed."""

    saved, problem = 0, ""

    for entry in approved:
        change, decision = entry["change"], entry["decision"]
        text = " ".join(str(decision.get("text") or "").split())[: reminder_chat.MAX_TEXT_CHARS]
        request = records_pb2.SaveReminderRequest(
            user_id=state["user_id"],
            # One id per message and item: approving again cannot add a second
            id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"reminder:{state['user_message_id']}:{entry['index']}")),
            text=text or change["text"], day=decision.get("date") or change["date"],
            time=decision.get("time") or change["time"], zone=change["zone"], repeat=change["repeat"],
        )

        try:
            await asyncio.to_thread(records_client.call, "SaveReminder", request)
            saved += 1
        except records_client.RecordsError as error:
            problem = str(error)  # the records service's own fixed text

    return saved, problem


def _edited_day(value, proposed: str) -> date:
    """The day the user picked, if it is a real day and not in the future;
    otherwise the proposed one."""

    try:
        day = date.fromisoformat(str(value or ""))
    except ValueError:
        return date.fromisoformat(proposed)

    latest = datetime.now(timezone.utc).date() + timedelta(days=1)  # east of UTC

    return day if journal_repo.EARLIEST_DATE <= day <= latest else date.fromisoformat(proposed)


def _change_entry(user_id: str, entry: dict) -> int:
    """Rewrite an existing entry, keeping its mood and tags. 0 when it was
    deleted since the card was shown: it is not brought back."""

    try:
        old = journal_repo.get_entry(user_id, entry["entry_id"])
        journal_repo.save_entry(
            user_id, entry["entry_id"], entry["title"], entry["text"], entry["day"],
            old.get("mood", 0), old.get("tags"),
        )
    except (journal_repo.EntryNotFound, journal_repo.InvalidEntry):
        return 0

    return 1


async def _save_journal(state: TurnState, approved: list[dict]) -> int:
    """Save the approved journal entries. Returns how many were saved."""

    saved = 0

    for entry in approved:
        if entry.get("entry_id"):
            saved += await asyncio.to_thread(_change_entry, state["user_id"], entry)
            continue

        # One id per message and item: approving again cannot add a second
        entry_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f"journal:{state['user_message_id']}:{entry['index']}"))

        if await asyncio.to_thread(
            journal_repo.save_from_chat, state["user_id"], entry_id, entry["title"],
            entry["text"], entry["day"], state["user_message_id"], state["conversation_id"],
        ):
            saved += 1

    return saved


def _edited_detail(proposed: dict, decision: dict) -> dict:
    """The workout values after the card's edits. An empty box keeps the
    proposed value, "-" clears it, an invalid value keeps the proposed one."""

    detail = dict(proposed)

    for field in ("sets", "reps", "weight", "weight_unit", "minutes"):
        typed = str(decision.get(field) or "").strip()

        if typed == tracker_parse.NO_UNIT:
            detail.pop(field, None)
        elif typed and field in tracker_workout.clean({"weight": "1", field: typed}):
            detail[field] = typed

    return tracker_workout.clean(detail)


async def _save_records(state: TurnState, approved: list[dict], touched: list[str] | None = None) -> int:
    """Save the approved number records, with the values the user saw (and
    edited) on the card. An edit that is not valid keeps the proposed value.
    Returns how many were saved or changed. The ids of the lists they went
    into are added to `touched` (the budget cards to show)."""

    ready = []

    for entry in approved:
        change, decision = entry["change"], entry["decision"]

        if change.get("detail"):
            change = {**change, "detail": _edited_detail(change["detail"], decision)}

        # The card can move a new record to another of the user's lists
        picked = str(decision.get("list_id") or "") if change["op"] != "update" else ""
        list_id = picked or change.get("list_id") or ""
        target = await asyncio.to_thread(tracker_lists.get_list, state["user_id"], list_id) if list_id else None
        # a workout, and an item on a checklist, may have no amount
        zero = bool(change.get("detail")) or bool(target and target.get("checklist"))
        amount = (
            tracker_parse.check_amount(decision.get("amount"), allow_zero=zero)
            or tracker_parse.check_amount(change["amount"], allow_zero=zero)
        )

        if amount is None:
            continue

        typed = str(decision.get("unit") or "").strip()

        ready.append({
            "index": entry["index"], "change": change, "amount": amount, "list_id": list_id,
            "category": tracker_parse.clean_category(decision.get("category")) or change["category"],
            "unit": "" if typed == tracker_parse.NO_UNIT else tracker_parse.clean_unit(typed) or change.get("unit", ""),
            "day": _edited_day(decision.get("date"), change["date"]),
        })

    # Repeats are looked for before anything from this card is saved: the same
    # message sent twice (two cards) saves nothing new, while two equal items
    # in one message are both kept
    repeats = [
        None if r["change"]["op"] == "update" or r["change"].get("detail") else await asyncio.to_thread(
            tracker_repo.find_repeat, state["user_id"], state["conversation_id"], r["amount"], r["unit"],
            r["category"], r["day"],
        )
        for r in ready
    ]

    saved = 0

    for r, again in zip(ready, repeats):
        if again:
            continue

        if r["change"]["op"] == "update":
            done = await asyncio.to_thread(
                tracker_repo.update_record, state["user_id"], r["change"]["record_id"],
                amount=r["amount"], unit=r["unit"], category=r["category"], day=r["day"],
            )
            saved += 1 if done else 0
            _note(touched, (done or {}).get("list_id"))
            continue

        # One id per message and item: approving again cannot add a second
        record_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f"record:{state['user_message_id']}:{r['index']}"))

        if await asyncio.to_thread(
            tracker_repo.save_record, state["user_id"], record_id, r["amount"], r["unit"], r["category"],
            r["day"], state["user_message_id"], state["conversation_id"],
            list_id=r["list_id"] or None,  # a list deleted since the card saves nothing
            detail=r["change"].get("detail") or None,
        ):
            saved += 1

            if touched is not None:
                # no list on the card means the default list
                _note(touched, r["list_id"] or (await asyncio.to_thread(tracker_lists.default_list, state["user_id"]))["id"])

    return saved


def _note(touched: list[str] | None, list_id: str | None) -> None:
    if touched is not None and list_id and list_id not in touched:
        touched.append(list_id)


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
    """Save only what the user approved, with their wording: facts to the
    facts list, journal entries to the journal. Never one as the other."""

    changes = state.get("fact_changes") or []
    approved_facts = []
    approved_entries = []
    approved_records = []
    approved_reminders = []

    for decision in state.get("fact_decisions") or []:
        index = decision.get("index")

        if not decision.get("approve") or not isinstance(index, int):
            continue

        if not 0 <= index < len(changes):
            continue

        change = dict(changes[index])
        text = " ".join(str(decision.get("text") or "").split())

        if change.get("kind") == "record":
            approved_records.append({"index": index, "change": change, "decision": decision})
            continue

        if change.get("kind") == "reminder":
            approved_reminders.append({"index": index, "change": change, "decision": decision})
            continue

        if (change.get("kind") or "fact") == "journal":
            title = " ".join(str(decision.get("title") or "").split())
            approved_entries.append({
                "index": index,
                "title": title[: journal_repo.MAX_TITLE_CHARS] or change.get("title", ""),
                "text": text if 0 < len(text) <= journal_repo.MAX_CHAT_ENTRY_CHARS else change["text"],
                "day": _edited_day(decision.get("date"), change["date"]),
                "entry_id": change.get("entry_id", "") if change["op"] == "update" else "",
            })
            continue

        change.pop("kind", None)

        if text and change["op"] != "confirm":
            change["text"] = text[: facts_repo.MAX_FACT_CHARS]

        approved_facts.append(change)

    # The journal first: it needs no outside service, and a proposal can be
    # decided only once, so a failure saving facts must not lose the entries
    lists_touched: list[str] = []
    recorded = await _save_records(state, approved_records, lists_touched) if approved_records else 0
    journaled = await _save_journal(state, approved_entries) if approved_entries else 0
    reminded, problem = await _save_reminders(state, approved_reminders) if approved_reminders else (0, "")
    remembered = await facts.save_approved_facts(
        state["user_id"],
        state["conversation_id"],
        state["user_message_id"],
        approved_facts,
    )

    return {
        "remembered": remembered, "journaled": journaled, "recorded": recorded, "recorded_lists": lists_touched,
        "reminded": reminded, "reminder_problem": problem, "fact_changes": [], "fact_decisions": [],
    }
