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
import json
import logging
import re
from datetime import date
from decimal import Decimal

import chat_actions
import chat_title
import memory_chat
import facts
import facts_repo
import help_cache
import journal_dates
import journal_update
import llm
import records_client
import repository
import reminder_chat
import tracker_browse
import tracker_kinds
import tracker_lists
import tracker_budget
import tracker_budget_chat
import tracker_newlist
import tracker_parse
import tracker_rename
import tracker_repo
import tracker_table
import tracker_tick
import tracker_view
import understand
from turn import answer as answering
from turn import approval, care, shared
from turn.jobs import _spawn
from turn.replay import answer_id_for
from turn.shared import BudgetShown, Context, Done, FactsProposed, Token, TurnState, _logged

logger = logging.getLogger("turn")

FOLLOW_UP_MAX_CHARS = 60  # an answer to one of our questions is short
MAX_CHAIN = 12  # at most this many questions in a row belong to one message (a list can need several)


def _plain(values: dict) -> dict:
    """The same values as text, so they can be saved with the paused graph."""

    return {
        key: (str(value) if isinstance(value, Decimal) else value.isoformat() if isinstance(value, date) else value)
        for key, value in values.items()
    }


def _typed(values: dict) -> dict:
    return {**values, "amount": Decimal(values["amount"]), "date": date.fromisoformat(values["date"])}


async def _followed(state: TurnState, message: str) -> dict | None:
    """When this message answers one of our own questions ("What was the 450
    for?"): the user's messages that make up the record, oldest first, with
    this answer last (worded to say which item it is about), whether they chose
    "no unit", and the unit they gave for all the items that had none.
    Otherwise None."""

    answer = " ".join(message.split())

    if not answer or len(answer) > tracker_parse.MAX_MESSAGE_CHARS or tracker_parse.is_question(answer):
        return None

    history = await asyncio.to_thread(repository.recent_messages, state["conversation_id"], 2 * MAX_CHAIN + 2)
    history = _meant(history)
    chain: list[tuple[str, str, str]] = []  # (kind of our question, its text, the user message before it), newest first
    index = len(history) - 1

    while index >= 1 and len(chain) < MAX_CHAIN:
        reply, before = history[index], history[index - 1]
        kind = tracker_parse.question_kind(reply["content"]) if reply["role"] == "assistant" else None

        if kind is None or before["role"] != "user":
            break

        chain.append((kind, reply["content"], before["content"]))
        index -= 2

    if not chain:
        return None

    ordered = chain[::-1]  # oldest first
    offered = next((tracker_parse.offered_list(question) for kind, question, _ in ordered if kind == "offer"), "")

    # A workout described after our offer can be longer than other answers
    if len(answer) > FOLLOW_UP_MAX_CHARS and ordered[-1][0] != "offer":
        return None

    if ordered[-1][0] == "offer" and tracker_parse.declines(answer):
        return None

    # A number in the answer to "what unit?" or "what for?" is a new message, not an answer
    if ordered[-1][0] in ("unit", "unit_all", "category") and tracker_parse.looks_like_log(answer):
        return None

    # Each answer goes with the question before it: message 2 answers question 1, this message question 2
    answers = [(ordered[k][0], ordered[k][1], ordered[k + 1][2]) for k in range(len(ordered) - 1)]
    answers.append((ordered[-1][0], ordered[-1][1], answer))

    texts = [tracker_parse.split_journal(ordered[0][2])[0]]  # a journal part is not a record
    unit_skipped = False
    default_unit = ""
    category = ""  # the latest answer to "what was it for?"

    for kind, question, reply in answers:
        if kind in ("unit", "unit_all") and tracker_parse.says_no_unit(reply):
            unit_skipped = True
            continue

        texts.append(tracker_parse.answer_phrase(kind, question, reply))

        if kind == "category":
            category = tracker_parse.clean_category(reply)

        if kind == "unit_all":
            default_unit = tracker_parse.clean_unit(reply)

    return {"journal": tracker_parse.split_journal(ordered[0][2])[1], "texts": texts, "unit_skipped": unit_skipped, "default_unit": default_unit, "offered": offered, "category": category}


def _names(text: str, categories: list[str]) -> bool:
    """Does the text say one of the user's own categories?"""

    words = " ".join(text.lower().split())

    return any(re.search(r"(?<!\w)" + re.escape(c) + r"(?!\w)", words) for c in categories)


async def _find_target(user_id: str, item: dict, text: str, today: date) -> dict:
    """"change my lunch to 500": which record, and what it becomes. One record
    gives a checked update; several, none or nothing stated gives a question."""

    target = tracker_parse.ground_target(item, text, today)
    category = target["category"]

    if category is None:
        return {"tracker": {"kind": "say", "text": tracker_parse.change_which_text()}}

    found = await asyncio.to_thread(
        tracker_repo.list_records, user_id, target["day"], target["day"], category, 5
    )

    if found["matched"] == 0:
        return {"tracker": {"kind": "say", "text": tracker_parse.no_record_to_change(category, target["day"])}}

    if found["matched"] > 1:
        return {"tracker": {"kind": "say", "text": tracker_parse.which_record_text(found["items"], category, found["matched"])}}

    changes = tracker_parse.ground_correction(item, text, today)

    if not changes:
        return {"tracker": {"kind": "say", "text": tracker_parse.change_what_text(category)}}

    return {"tracker": {"kind": "correct", "target": _plain(found["items"][0]), "changes": _plain(changes)}}


def _meant(history: list[dict]) -> list[dict]:
    """The history with a "yes" or "no" to a deletion replaced by the rest of
    the message that asked for it: a follow-up question is about that."""

    meant = list(history)

    for i in range(2, len(meant)):
        asked, question = meant[i - 2], meant[i - 1]

        if meant[i]["role"] == "user" and question["content"].endswith(chat_actions.CONFIRM):
            rest, command = tracker_parse.split_delete(asked["content"])

            if command:
                meant[i] = {**meant[i], "content": rest}

    return meant


async def _delete_and_more(state: TurnState) -> dict | None:
    """A deletion and something else in one message. The deletion is confirmed
    first, so "my last expense" cannot mean the one being added; the rest is
    read once the user has said yes or no. None for any other message."""

    if state.get("document_ids") or care.looks_at_risk(state["query"]):
        return None

    user_id, message = state["user_id"], state["query"]
    today = journal_dates.local_today(state.get("time_zone") or "")
    rest, command = tracker_parse.split_delete(message)

    if command:
        said = await asyncio.to_thread(chat_actions.reply, user_id, command, [], today)

        if said is None:
            return None

        if said.endswith(chat_actions.CONFIRM):
            return {"tracker": {"kind": "say", "text": said}}
    else:
        history = await asyncio.to_thread(repository.recent_messages, state["conversation_id"], 2)

        if len(history) < 2 or not history[-1]["content"].endswith(chat_actions.CONFIRM):
            return None

        rest, command = tracker_parse.split_delete(history[-2]["content"])

        if not command:
            return None

        asked = [{"role": "user", "content": command}, history[-1]]
        said = await asyncio.to_thread(chat_actions.reply, user_id, message, asked, today)

        if said is None:
            return None

    found = (await _read_with_side({**state, "query": rest}, answering=False)).get("tracker")

    if not found:
        return {"tracker": {"kind": "say", "text": said}}

    if found.get("kind") == "say":
        return {"tracker": {**found, "text": f"{found['text']}\n\n{said}"}}

    return {"tracker": {**found, "after": "\n\n".join(filter(None, (found.get("after"), said)))}}


async def _read_with_side(state: TurnState, answering: bool = True) -> dict:
    """A total, a list or a tick asked for along with something to save: it is
    answered at once and shown under the card."""

    rest, side = tracker_parse.split_side(state["query"])

    if side and not state.get("document_ids") and not care.looks_at_risk(state["query"]):
        found = (await _read_message({**state, "query": rest}, answering)).get("tracker")

        if found and found.get("kind") in ("log", "journal_add", "say"):
            other = (await _read_by_rules({**state, "query": side})).get("tracker")

            if other and other.get("kind") in ("query", "say"):
                said = other.get("text") or await _totals_reply(state["user_id"], other)

                if other["kind"] == "query" and found["kind"] == "log":
                    said += "\nThe new entry is not counted until you approve it."

                if found["kind"] == "say":
                    return {"tracker": {**found, "text": f"{found['text']}\n\n{said}"}}

                return {"tracker": {**found, "after": said}}

    return await _read_message(state, answering)


async def _reminder(state: TurnState) -> dict | None:
    """"Remind me to pay rent tomorrow at 5 pm" and the answers to what it left out. Read before anything else: the
    text of a reminder may name a budget, a list or an amount."""

    message = state["query"]

    if care.looks_at_risk(message):
        return None

    history = await asyncio.to_thread(repository.recent_messages, state["conversation_id"], REMINDER_TURNS)
    found = reminder_chat.read(message, history, state.get("time_zone") or "")

    if found is None:
        return None

    if "say" in found:
        return {"tracker": {"kind": "say", "text": found["say"]}}

    return {"tracker": {"kind": "reminder", "change": found["change"]}}


async def _budget_first(state: TurnState) -> dict | None:
    """A budget said in chat is read by code before anything else, so "my
    groceries budget is 5000" is never taken for a 5000 expense and "remove the
    groceries budget" is never taken for a deletion of records."""

    message = state["query"]

    if care.looks_at_risk(message):
        return None

    documents = bool(state.get("document_ids"))
    history = await asyncio.to_thread(repository.recent_messages, state["conversation_id"], 2)
    said = None

    # The answer to "How much was the milk?" is a price, whatever else it looks like
    if not documents and history and history[-1]["role"] == "assistant" and tracker_tick.PRICE_ASKED.search(history[-1]["content"]):
        said = await asyncio.to_thread(chat_actions.tick_reply, state["user_id"], message, history)

    # With documents chosen, only an order about a budget is read here; the rest is a question about the documents
    if said is None and tracker_budget_chat.concerns(message, history) and (
        not documents or await asyncio.to_thread(tracker_budget_chat.is_command, state["user_id"], message, history)
    ):
        said = await asyncio.to_thread(tracker_budget_chat.reply, state["user_id"], message, history)

    if documents:
        # "tick jam" still ticks the item when documents are chosen, if jam is on a checklist
        said = said or await asyncio.to_thread(chat_actions.documents_tick_reply, state["user_id"], message, history)

        return {"tracker": {"kind": "say", "text": said["text"], "card_list_ids": said["list_ids"]}} if said else None

    # "tick milk", "I bought milk" and the answer to "How much was the milk?"
    if said is None and chat_actions.concerns_ticking(message, history):
        said = await asyncio.to_thread(chat_actions.tick_reply, state["user_id"], message, history)

    # "delete my memory about tea", "change my memory about tea to ..." and the "yes" after it
    if said is None and memory_chat.concerns(message, history):
        today = journal_dates.local_today(state.get("time_zone") or "")
        text = await asyncio.to_thread(memory_chat.edit, state["user_id"], message) or await asyncio.to_thread(
            chat_actions.reply, state["user_id"], message, history, today
        )
        said = {"text": text, "list_ids": []} if text else None

    # "rename my groceries list to Shopping"
    if said is None:
        text = await asyncio.to_thread(tracker_rename.reply, state["user_id"], message)
        said = {"text": text, "list_ids": []} if text else None

    if said is None:
        # "my budget is too high, I spent 300 on lunch" is talk, not an expense
        return {"tracker": None} if tracker_budget_chat.only_talks(message) else None

    return {"tracker": {"kind": "say", "text": said["text"], "card_list_ids": said["list_ids"]}}


async def _help(state: TurnState) -> dict | None:
    """A question about using the app gets our own text (help_cache), with no model call. Not when documents are
    chosen or the web was asked for, and not for a new answer: whoever regenerates wants the model's."""

    if state.get("document_ids") or state.get("regenerate") or state.get("web_mode") or care.looks_at_risk(state["query"]):
        return None

    text = await asyncio.to_thread(help_cache.answer, state["query"])

    return {"tracker": {"kind": "say", "text": text}} if text else None


REMINDER_TURNS = 8  # a question and its answer, for each thing a reminder can leave out

# Words that say a message is about the user's records, so it must not be answered by the model alone
_ABOUT_RECORDS = re.compile(
    r"\b(?:journal|tracker|budget|expenses?|checklist|list|spend|spending|spent|paid|bought|tick|untick|workout|diary)\b", re.IGNORECASE,
)
RECORDS_DOWN_TEXT = (
    "I can't reach your records (journal, trackers and budgets) just now, so nothing was saved or changed. "
    "Please try again in a moment."
)


@_logged("read_tracker")
async def node_read_tracker(state: TurnState) -> dict:
    """What the message is for. If the records service cannot be reached, chat goes on:
    a message that is about records gets this fixed text (nothing saved), every other one is ordinary chat."""

    try:
        return await _reminder(state) or await _budget_first(state) or await _delete_and_more(state) or await _help(state) or await _read_with_side(state)
    except records_client.RecordsUnavailable:
        message = state["query"]

        if tracker_parse.numbers_in(message) or _ABOUT_RECORDS.search(message):
            return {"tracker": {"kind": "say", "text": RECORDS_DOWN_TEXT}}

        return {"tracker": None}


async def _read_message(state: TurnState, answering: bool = True) -> dict:
    """The model decides what the message is for (understand); code checks what
    it says. With no usable reading, the rules decide alone."""

    message = state["query"]

    # A total asked listwise or itemwise is read by words that are sure (tracker_view): the rules decide, so a model
    # that takes it for chat cannot leave the question to a model that would write a number of its own
    if (
        not understand.ENABLED or state.get("document_ids") or care.looks_at_risk(message)
        or not message.strip() or len(message) > understand.MAX_CHARS or tracker_view.asks(message)
    ):
        return await _read_by_rules(state)

    history = await asyncio.to_thread(repository.recent_messages, state["conversation_id"], 2 * MAX_CHAIN)

    # "yes" to a deletion and the new-list questions have exact answers: code reads those
    if answering and history and history[-1]["role"] == "assistant" and (
        history[-1]["content"].endswith(chat_actions.CONFIRM)
        or history[-1]["content"] == tracker_newlist.NAME_QUESTION
        or history[-1]["content"].startswith('Should "')
    ):
        found = await _read_by_rules(state)

        if found.get("tracker"):
            return found

    found = await _read_by_model(state, _meant(history))

    return await _read_by_rules(state) if found is None else found


async def _read_by_model(state: TurnState, history: list[dict]) -> dict | None:
    """What read_tracker returns, from the model's reading; None without one."""

    user_id, message = state["user_id"], state["query"]
    today = journal_dates.local_today(state.get("time_zone") or "")
    earlier = understand.follow_up(history)
    # Reading only: an ordinary chat message must not create the default list
    lists = await asyncio.to_thread(tracker_lists.existing, user_id)
    past = (await asyncio.to_thread(tracker_repo.list_records, user_id, None, None, None, 500))["items"]
    data = await understand.read(message, earlier, lists, past, today)

    if data is None:
        return None

    intent = data["intent"]
    text = ", ".join([turn["user"] for turn in earlier] + [message])
    nothing = {"tracker": None}

    # Both can be asked in one message, under either name
    journal = data.get("journal") or data.get("journal_add")
    entries = facts.parse_journal(json.dumps({"journal": [journal]}), True, today) if journal else []

    # The model copied the whole message as the entry: nothing in it asked to keep it
    if intent == "journal_add" and understand.echoes(message, (journal or {}).get("text") if isinstance(journal, dict) else ""):
        entries = []
        intent = "add" if data.get("records") else "chat"

    if intent == "add" or (intent == "journal_add" and data.get("records")):
        lists = await asyncio.to_thread(tracker_lists.all_lists, user_id)
        skipped = bool(earlier) and tracker_parse.says_no_unit(message)
        found = understand.records_from(data.get("records"), text, lists, past, today, skipped)

        if found.get("kind") == "log":
            found["journal"] = entries
        elif not found and entries:
            found = {"kind": "journal_add", "changes": entries}

        return {"tracker": found or None}

    if intent == "journal_add":
        if not entries:
            return {"tracker": {"kind": "say", "text": understand.JOURNAL_WHAT}}

        return {"tracker": {"kind": "journal_add", "changes": entries}}

    if intent == "journal_change":
        return {"tracker": await journal_update.propose(user_id, state["conversation_id"], message, today)}

    if intent == "journal_question":
        return {"tracker": None, "journal_asked": {
            key: str(data.get(key) or "")[:100] for key in ("from", "to", "topic")
        }}

    if intent == "ask_where":
        return {"tracker": {"kind": "say", "text": understand.WHERE}}

    if intent == "upload":
        return {"tracker": {"kind": "say", "text": understand.UPLOAD}}

    if intent not in understand.COMMANDS:
        return nothing

    # The user's own wording first; the model's command only if the rules cannot read it
    found = await _read_by_rules(state)

    if found.get("tracker"):
        return found

    command = " ".join(str(data.get("command") or "").split()).strip('."')

    if not command or not understand.command_is_grounded(command, text):
        return nothing

    # "yes" re-reads the user's own message, so the user has to send a deletion themselves
    if command.casefold().startswith("delete "):
        return {"tracker": {"kind": "say", "text": f'To do that, send: "{command}"'}}

    return await _read_by_rules({**state, "query": command})


async def _read_by_rules(state: TurnState) -> dict:
    """The rules' reading. A journal entry asked for in the same message goes
    on the same card as the records."""

    message, entry = tracker_parse.split_journal(state["query"])

    if not entry:
        followed = await _followed(state, state["query"])
        entry = followed["journal"] if followed else ""

    found = await _rules_for({**state, "query": message})

    if entry and (found.get("tracker") or {}).get("kind") == "log":
        today = journal_dates.local_today(state.get("time_zone") or "")
        found["tracker"]["journal"] = facts.parse_journal(json.dumps({"journal": [{"text": entry}]}), True, today)

    return found


async def _rules_for(state: TurnState) -> dict:
    """Decide, by code, whether this message is for the trackers. Most are not."""

    message = state["query"]

    if state.get("document_ids") or care.looks_at_risk(message):
        return {"tracker": None}

    if journal_update.asks_to_change(message):
        today = journal_dates.local_today(state.get("time_zone") or "")

        return {"tracker": await journal_update.propose(state["user_id"], state["conversation_id"], message, today)}

    # "add a new list" and the answers to the questions that follow it. Not for a total asked listwise or
    # itemwise ("show me the total listwise for groceries and lunch"): browsing a list would answer that wrongly
    if len(message) <= 2 * tracker_newlist.MAX_ANSWER_CHARS and not tracker_view.asks(message):
        history = await asyncio.to_thread(repository.recent_messages, state["conversation_id"], 2)
        today = journal_dates.local_today(state.get("time_zone") or "")
        wanted = tracker_newlist.read_request(message)

        if wanted and wanted["name"] and wanted["items"]:
            problem = await asyncio.to_thread(tracker_newlist.create_with_items, state["user_id"], wanted)

            if problem:
                return {"tracker": {"kind": "say", "text": problem}}

            return await _add_to_list(state, wanted["items"], wanted["name"])

        said = (
            await asyncio.to_thread(chat_actions.reply, state["user_id"], message, history, today)
            or await asyncio.to_thread(tracker_browse.reply, state["user_id"], message, history)
            or await asyncio.to_thread(tracker_newlist.reply, state["user_id"], message, history)
        )

        if said:
            return {"tracker": {"kind": "say", "text": said}}

    adding = tracker_newlist.read_add(message)

    if adding:
        found = await _add_to_list(state, *adding)

        if found:
            return found

    kinds = await _kinds_first(state, message)

    if kinds:
        return kinds

    followed = await _followed(state, message)

    # "milk and eggs" after "what would you like to add?": no price, so no model call
    if followed and followed["offered"] and not tracker_parse.declines(message):
        found = await _add_to_list(state, " ".join(message.split()), followed["offered"])

        if found:
            return found

    text = ", ".join(followed["texts"]) if followed else message
    first = followed["texts"][0] if followed else message
    correcting = tracker_parse.is_correction(first)
    changing = not correcting and tracker_parse.is_change_request(first)
    asks = followed is None and tracker_parse.asks_for_total(message)

    # Spending and exercises said together are read apart: each has its own list
    exercises, rest = tracker_parse.split_exercises(text)

    if exercises and (correcting or changing or (followed and followed["offered"])):
        exercises = []

    if exercises:
        if not any(char.isdigit() for char in rest):
            return await _with_exercises(state, None, exercises)

        text = rest  # the model sees only the rest, so a count is never read as money

    exercise = None if followed and not followed["offered"] else tracker_parse.exercise_item(message)
    shaped = bool(exercise) or tracker_parse.looks_like_log(message) or tracker_parse.looks_like_list(message)

    # "did bench press in gym" has no number, but it names a workout list
    # "I went to the gym" is answered as chat, with the offer after it (turn.answer)
    visit = tracker_parse.is_workout_visit(message)

    if not shaped and followed is None and not changing and not asks and not visit and tracker_parse.could_be_short_log(message):
        shaped = _names(message, [name.casefold() for name in await asyncio.to_thread(tracker_lists.workout_names, state["user_id"])])

    # "drank 500 ml in Water": a number said for a measure list is a record, whatever the unit word is
    if (
        not shaped and followed is None and not changing and not asks and tracker_parse.could_be_short_log(message)
        and any(char.isdigit() for char in message)
    ):
        shaped = _names(message, [name.casefold() for name in await asyncio.to_thread(tracker_lists.measure_names, state["user_id"])])

    if followed is None and not asks and not changing and not shaped:
        return {"tracker": None}

    user_id = state["user_id"]
    today = journal_dates.local_today(state.get("time_zone") or "")
    categories = await asyncio.to_thread(tracker_repo.categories, user_id)

    # "change my password to 12345" is not about a record: only the user's own categories count
    if changing and not _names(text, categories):
        return {"tracker": None}

    if asks:
        units = await asyncio.to_thread(tracker_repo.units, user_id)
        asked = tracker_parse.read_query(message, today, categories, units)

        if not asked:
            return {"tracker": None}

        # "total the items in groceries and lunch": only the lists named; "give total for them" means the ones just named
        named = await _lists_asked(state, message)
        category = asked["category"]

        # The words after "on" or "for" may be lists ("on groceries and lunch") or "them": not a category
        if category and (category.casefold() in _REFERENCE_WORDS or (
            named and category.casefold() not in {known.casefold() for known in categories}
        )):
            category = None

        extra = {"list_ids": [entry["id"] for entry in named], "list_names": [entry["name"] for entry in named]} if named else {}

        # "show my total listwise / itemwise", "in which list how much": a table, not a sentence
        if view := tracker_view.read(message):
            extra["view"] = view

            if how := tracker_view.order(message):
                extra["order"] = how

        return {"tracker": {"kind": "query", **_plain({k: asked[k] for k in ("from", "to")}),
                            "category": category, "unit": asked["unit"], "label": asked["label"], **extra}}

    last = None

    if correcting:
        last = await asyncio.to_thread(tracker_repo.latest_in_conversation, user_id, state["conversation_id"])

        if last is None:
            return {"tracker": {"kind": "correct", "target": None}}

    named = await asyncio.to_thread(tracker_lists.find_in_text, user_id, text)

    if named is None and followed and followed["offered"]:
        named = await asyncio.to_thread(tracker_lists.find_in_text, user_id, followed["offered"])
    options = await asyncio.to_thread(tracker_lists.all_lists, user_id)
    extra = {"lists": [entry["name"] for entry in options]} if len(options) > 1 else {}  # only when it matters
    destination = named or next(entry for entry in options if entry["is_default"])

    # An exercise belongs in a workout list, never among the expenses
    if exercise and named is None:
        destination = next((entry for entry in options if entry["kind"] == "workout"), None)

        if destination is None:
            return {"tracker": {"kind": "say", "text": "To log exercises, create a workout list on the Tracker page first."}}

    # A number said for a habit or reading list is not a record of the kind it holds: say how to log there
    if destination["kind"] in tracker_kinds.KINDS:
        return {"tracker": {"kind": "say", "text": tracker_kinds.how_to_log(destination)}}

    workout = destination["kind"] == "workout"

    if workout:
        extra["workout"] = True  # the model also copies sets, reps, weight and minutes

    if exercise and workout:
        items = [exercise]  # read by code, so no model call
    else:
        try:
            items = await llm.extract_records(text, categories, last, **extra)
        except Exception as error:  # a failed extra call must not break the chat
            logger.warning("Record extraction failed (%s)", type(error).__name__)
            items = []

    if not items:
        return {"tracker": None}

    if changing:
        return await _find_target(user_id, items[0], text, today)

    if correcting:
        changes = tracker_parse.ground_correction(items[0], text, today)

        if not changes:
            return {"tracker": None}

        return {"tracker": {"kind": "correct", "target": _plain(last), "changes": _plain(changes)}}

    # "add 60 to groceries": the list's own name is not what the 60 was for
    for entry in items:
        if destination["kind"] not in ("total", "average") and destination["name"].casefold() == " ".join(
            str(entry.get("category") or "").casefold().split()
        ):
            entry["category"] = ""  # a measure list keeps it: "water" in the Water list is what was logged

    unit_skipped = bool(followed and followed["unit_skipped"])

    if destination["kind"] in ("total", "average"):
        unit_skipped = False  # these lists keep a unit with every amount: "no unit" is not an answer

    # The user's answer to "what was it for?" counts even if the model left it out or reworded it
    if followed and followed["category"] and len(items) == 1:
        copied = tracker_parse.clean_category(items[0].get("category"))

        if not copied or copied not in " ".join(text.lower().split()):
            items[0]["category"] = followed["category"]

    # "inr" answered for the whole list: the items that had no unit get it (it is in the user's own words)
    if followed and followed["default_unit"]:
        for entry in items:
            entry["unit"] = entry.get("unit") or followed["default_unit"]

    records, missing = tracker_parse.ground(items, text, today, need_unit=not unit_skipped, workout=workout)

    if not records and not missing:
        return {"tracker": None}

    # Talk after the offer that names no exercise ("it was crowded") is just chat
    if followed and followed["offered"] and not records and missing[0]["field"] == "category":
        return {"tracker": None}

    where = {"list_id": destination["id"], "list_name": destination["name"]}

    placed = [{**_plain(r), **where} for r in records]

    # No list said: where this category went before, else the model's pick. The card lets the user change it.
    if named is None and not exercise and not (followed and followed["offered"]) and len(options) > 1:
        for record in placed:
            better = await _better_list(user_id, record, items, options)

            if better:
                record.update(list_id=better["id"], list_name=better["name"])

    found = {"kind": "log", "records": placed, "missing": missing}

    if exercises and not missing:
        return await _with_exercises(state, found, exercises)

    return {"tracker": found}


async def _kinds_first(state: TurnState, message: str) -> dict | None:
    """"meditated in Habits", "finished Dune in Books": a card to save one habit day or one finished book, read by code.
    None leaves the message to the ordinary reading."""

    if not tracker_parse.could_be_short_log(message):
        return None

    try:
        rows = await asyncio.to_thread(tracker_lists.existing, state["user_id"])  # only reads: never makes the default list
    except records_client.RecordsUnavailable:
        return None

    if not any(row["kind"] in tracker_kinds.KINDS for row in rows):
        return None

    found = tracker_kinds.read(message, rows, journal_dates.local_today(state.get("time_zone") or ""))

    if found is None:
        return None

    target, day = found["list"], found["day"]

    if target["kind"] == "habit":
        held = await asyncio.to_thread(
            lambda: tracker_repo.list_records(state["user_id"], day, day, None, tracker_repo.MAX_RECORDS_PER_USER, list_id=target["id"])["items"]
        )

        if any(item["category"] == found["category"] for item in held):
            when = "today" if day == journal_dates.local_today(state.get("time_zone") or "") else day.isoformat()

            return {"tracker": {"kind": "say", "text": f'{found["category"]} is already logged for {when} in {target["name"]}.'}}

    return {"tracker": {"kind": "log", "missing": [], "records": [{
        "amount": "1", "unit": "book" if target["kind"] == "reading" else "", "category": found["category"],
        "date": day.isoformat(), "date_assumed": found["assumed"], "list_id": target["id"], "list_name": target["name"],
    }]}}


async def _better_list(user_id: str, record: dict, items: list[dict], options: list[dict]) -> dict | None:
    spending = {entry["id"]: entry for entry in options if entry["kind"] == "spending"}
    past = await asyncio.to_thread(tracker_repo.list_records, user_id, None, None, record["category"], 1)
    before = past["items"][0].get("list_id") if past["items"] else None

    if before in spending:
        return spending[before]

    guess = next((
        str(item.get("list") or "") for item in items
        if tracker_parse.clean_category(item.get("category")) == record["category"]
    ), "")

    return next((entry for entry in spending.values() if entry["name"].casefold() == guess.casefold()), None)


async def _add_to_list(state: TurnState, what: str, wanted: str, said_list: bool = True) -> dict | None:
    """Adding to a named list: ask what, or put priceless items on a checklist.
    None leaves the message to the ordinary reading (a price, another kind of list)."""

    lists = await asyncio.to_thread(tracker_lists.all_lists, state["user_id"])
    key = wanted.casefold()
    target = next((entry for entry in lists if entry["name"].casefold() in (key, key + " list")), None)

    if target is None:
        if what or not said_list:
            return None

        name = wanted[:1].upper() + wanted[1:]

        return {"tracker": {"kind": "say", "text": f'You have no list called "{name}". Say "make a list called {name}" and I will create it.'}}

    if not what:
        return {"tracker": {"kind": "say", "text": tracker_parse.item_question(target["name"])}}

    items = tracker_newlist.plain_items(what) if target.get("checklist") else []

    if not items:
        return None

    today = journal_dates.local_today(state.get("time_zone") or "").isoformat()

    # An item still waiting on the list, or said twice, is not added again
    waiting = {
        tracker_tick.key(r["category"])
        for r in await asyncio.to_thread(
            lambda: tracker_repo.list_records(state["user_id"], None, None, None, tracker_repo.MAX_RECORDS_PER_USER, list_id=target["id"])["items"]
        )
        if not r["done"]
    }
    fresh: list[str] = []
    skipped: list[str] = []

    for entry in items:
        same = tracker_tick.key(entry)

        if same in waiting:
            if entry not in skipped:
                skipped.append(entry)
            continue

        waiting.add(same)
        fresh.append(entry)

    if not fresh:
        many = len(skipped) > 1

        return {"tracker": {"kind": "say", "text": f"{', '.join(skipped)} {'are' if many else 'is'} already on {target['name']}, not ticked yet, so I did not add {'them' if many else 'it'} again."}}

    found = {"kind": "log", "missing": [], "records": [
        {"amount": "0", "unit": "", "category": tracker_parse.clean_category(entry), "date": today,
         "date_assumed": True, "list_id": target["id"], "list_name": target["name"]}
        for entry in fresh[: tracker_parse.MAX_RECORDS_PER_MESSAGE]
    ]}

    if skipped:
        found["note"] = f"Not added again, already on the list: {', '.join(skipped)}."

    return {"tracker": found}


async def _with_exercises(state: TurnState, found: dict | None, exercises: list[str]) -> dict:
    """The exercises of a message, added to the records read from the rest of it."""

    lists = await asyncio.to_thread(tracker_lists.all_lists, state["user_id"])
    gym = next((entry for entry in lists if entry["kind"] == "workout"), None)
    records = list(found["records"]) if found else []

    if gym is None:
        note = "To log the exercise too, create a workout list first."

        if not records:
            return {"tracker": {"kind": "say", "text": "To log exercises, create a workout list on the Tracker page first."}}

        return {"tracker": {**found, "note": note}}

    today = journal_dates.local_today(state.get("time_zone") or "")

    for part in exercises:
        done, _ = tracker_parse.ground([tracker_parse.exercise_item(part)], part, today, workout=True)
        records += [{**_plain(r), "list_id": gym["id"], "list_name": gym["name"]} for r in done]

    return {"tracker": {"kind": "log", "records": records, "missing": []}}


def route_after_read(state: TurnState) -> str:
    if state.get("journal_asked"):
        return "journal"

    return "tracker" if state.get("tracker") else "chat"


_REFERENCE_WORDS = frozenset({"them", "those", "these", "both", "it"})
_REFERS = re.compile(r"\b(?:them|those|these|both|same)\b", re.IGNORECASE)
# A message that names both splits ("listwise and itemwise"), so its "both" is about the splits
_BOTH_VIEWS = re.compile(r"\blists?\s*-?\s*wi[sz]e\b.*\bitems?\s*-?\s*wi[sz]e\b|\bitems?\s*-?\s*wi[sz]e\b.*\blists?\s*-?\s*wi[sz]e\b", re.IGNORECASE)


async def _lists_asked(state: TurnState, message: str) -> list[dict]:
    """The lists a total question names. With none named and "them", "those" or "both" said,
    the lists the user named last in this chat."""

    user_id = state["user_id"]
    named = await asyncio.to_thread(tracker_lists.find_all_in_text, user_id, message)

    # "listwise and itemwise both" says both views: "both" does not mean two lists named before
    said = message

    if tracker_view.read(message) == tracker_view.BOTH and _BOTH_VIEWS.search(message):
        said = re.sub(r"\bboth\b", " ", tracker_view.strip(message))

    if named or not _REFERS.search(said):
        return named

    history = await asyncio.to_thread(repository.recent_messages, state["conversation_id"], 6)

    for item in reversed(history):
        if item["role"] == "user":
            earlier = await asyncio.to_thread(tracker_lists.find_all_in_text, user_id, item["content"])

            if earlier:
                return earlier

    return []


async def _table_reply(user_id: str, found: dict, view: str) -> str:
    """A total as a table: a row per list or per item (with its list), over the lists named or all of them."""

    start, end = date.fromisoformat(found["from"]), date.fromisoformat(found["to"])
    lists = await asyncio.to_thread(tracker_lists.existing, user_id)

    if found.get("list_ids"):
        by_id = {entry["id"]: entry for entry in lists}
        lists = [by_id[list_id] for list_id in found["list_ids"] if list_id in by_id]  # in the order they were said
    else:
        # all lists: a habit's days, a book count or a sleep average are not totals to add to the rest
        lists = [entry for entry in lists if entry["kind"] not in ("habit", "reading", "average")]

    parts = []

    for entry in lists[:tracker_lists.MAX_LISTS_PER_USER]:
        rows = await asyncio.to_thread(tracker_repo.totals, user_id, start, end, found.get("category"), list_id=entry["id"])
        parts.append((entry, [row for row in rows if not found.get("unit") or row["unit"] == found["unit"]]))

    scope = ", ".join(part for part in (
        " and ".join(entry["name"] for entry in lists) if found.get("list_ids") else "",
        found.get("category") or "",
        found["label"],
    ) if part)

    return tracker_table.build(view, parts, scope, how=found.get("order"))


async def _totals_reply(user_id: str, found: dict) -> str:
    view = found.get("view")

    # Nothing narrowed the question ("how much did I spend this month") and there are several lists:
    # say which list each amount is in, so a plain sentence of categories is not all there is
    if not view and not found.get("list_ids") and not found.get("category"):
        if len(await asyncio.to_thread(tracker_lists.existing, user_id)) >= 2:
            view = tracker_view.BOTH

    if view:
        return await _table_reply(user_id, found, view)

    if found.get("list_ids"):
        parts = []

        for list_id, name in zip(found["list_ids"], found.get("list_names") or []):
            rows = await asyncio.to_thread(
                tracker_repo.totals, user_id, date.fromisoformat(found["from"]), date.fromisoformat(found["to"]),
                found.get("category"), list_id=list_id,
            )
            parts.append((name, [row for row in rows if not found.get("unit") or row["unit"] == found["unit"]]))

        return tracker_parse.lists_total_sentence(parts, " ".join(p for p in (found.get("category"), found["label"]) if p))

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
        if record.get("detail"):  # a workout: two sessions of the same exercise are not repeats
            fresh.append({"kind": "record", "op": "add", "text": "", "previous": "", **record})
            continue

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
    elif found.get("kind") == "say":
        reply = found["text"]
    elif found.get("kind") == "journal_add":
        changes = found["changes"]
        reply = tracker_parse.card_intro(len(changes))
    elif found.get("kind") == "reminder":
        reply, changes = reminder_chat.CARD, [found["change"]]
    elif found.get("kind") == "journal_update":
        reply, changes = journal_update.INTRO, [found["change"]]
    elif found.get("kind") == "correct" and found.get("target"):
        reply, changes = _correction(found)
    elif found.get("kind") == "correct":
        reply = tracker_parse.nothing_to_correct()
    else:
        reply, changes = await _log(state, found)

        if entries := found.get("journal"):
            changes = changes + entries

            if not found["missing"]:
                reply = tracker_parse.card_intro(len(changes))

        if found.get("note"):
            reply = f"{reply} {found['note']}"

    if found.get("after"):
        reply = f"{reply}\n\n{found['after']}"

    write(Token(reply))
    answer_id = await asyncio.to_thread(
        repository.add_message, state["conversation_id"], "assistant", reply, [], answer_id_for(question_id)
    )
    write(Done(user_message_id=question_id, assistant_message_id=answer_id, answer=reply))

    # A chat that starts with a typed command is named by what it is about too, not by its first message
    _spawn(chat_title.update(state["user_id"], state["conversation_id"]))

    # A reply about a budget carries a card with where it stands now; the same
    # card is kept with the message so a reload shows it again
    for list_id in found.get("card_list_ids") or []:
        card = await asyncio.to_thread(tracker_budget.snapshot, state["user_id"], list_id)

        if card is not None:
            await asyncio.to_thread(repository.add_card, answer_id, card)
            write(BudgetShown(assistant_message_id=answer_id, card=card))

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