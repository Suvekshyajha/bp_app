"""The budget card: sent after the reply, kept with the message, and shown again after a reload."""

import uuid
from datetime import date
from decimal import Decimal

import pytest

import chat_pb2
import repository
import tracker_budget
import tracker_lists
import tracker_repo
import turn
from main import to_budget_card
from test_fact_approval import CHAT, USER, ask, proposed  # noqa: F401
from test_tracker_service import call
from test_tracker_turn import done_of, tracker  # noqa: F401

DAY = date(2026, 12, 5)


@pytest.fixture(autouse=True)
def database(session_factory):
    return session_factory


def groceries(checklist=False):
    return tracker_lists.create_list(USER, "Groceries", "spending", checklist=checklist)


def names(events):
    return [type(event).__name__ for event in events]


def cards_of(events):
    return [event for event in events if isinstance(event, turn.BudgetShown)]


def saved_messages():
    items, _ = repository.list_messages(USER, CHAT, 50, None)

    return items


# ---------- The event ----------

def test_a_budget_reply_streams_done_and_then_the_card(tracker):  # noqa: F811
    made = groceries()

    events = ask("my groceries budget is 5000")

    assert names(events)[-2:] == ["Done", "BudgetShown"]
    shown = cards_of(events)[0]
    assert shown.assistant_message_id == done_of(events).assistant_message_id
    assert shown.card["list_id"] == made["id"]
    assert (shown.card["budget"], shown.card["spent"], shown.card["remaining"]) == ("5000", "0", "5000")
    assert shown.card["sentence"] == "Groceries: 5,000 left of 5,000."
    assert shown.card["as_of"]


def test_an_ordinary_reply_and_a_removed_budget_have_no_card(tracker):  # noqa: F811
    groceries()
    ask("my groceries budget is 5000")

    assert cards_of(ask("remove the groceries budget")) == []
    assert cards_of(ask("hello there")) == []


def test_the_card_shows_what_is_spent_when_it_is_asked_for(tracker):  # noqa: F811
    made = groceries()
    ask("my groceries budget is 5000")
    tracker_repo.save_record(USER, str(uuid.uuid4()), Decimal("300"), "", "rice", DAY, "m", "c", list_id=made["id"])

    shown = cards_of(ask("how much is left in my groceries budget?"))[0]

    assert (shown.card["spent"], shown.card["remaining"]) == ("300", "4700")
    assert shown.card["sentence"] == "Groceries: 4,700 left of 5,000."


def test_a_checklist_card_lists_its_items(tracker):  # noqa: F811
    made = groceries(checklist=True)
    ask("my groceries budget is 5000")
    milk = str(uuid.uuid4())
    tracker_repo.save_record(USER, milk, Decimal("60"), "", "milk", DAY, "m", "c", list_id=made["id"])
    tracker_repo.set_done(USER, milk, True)

    shown = cards_of(ask("how much is left in my groceries budget?"))[0]

    assert [(i["name"], i["amount"], i["done"]) for i in shown.card["items"]] == [("milk", "60", True)]


# ---------- Kept with the message ----------

def test_the_card_is_kept_with_the_answer_and_not_with_the_question(tracker):  # noqa: F811
    made = groceries()
    events = ask("my groceries budget is 5000")

    answer_id = done_of(events).assistant_message_id
    by_id = {item["id"]: item for item in saved_messages()}

    assert [c["list_id"] for c in by_id[answer_id]["cards"]] == [made["id"]]
    assert by_id[answer_id]["cards"][0]["budget"] == "5000"
    assert by_id[done_of(events).user_message_id]["cards"] == []


def cards_on(message_id):
    return next(item for item in saved_messages() if item["id"] == message_id)["cards"]


def test_a_new_card_for_the_same_list_replaces_the_old_one_and_other_lists_stay(tracker):  # noqa: F811
    made = groceries()
    answer_id = done_of(ask("my groceries budget is 5000")).assistant_message_id

    repository.add_card(answer_id, {"list_id": made["id"], "budget": "6000"})
    repository.add_card(answer_id, {"list_id": "another-list", "budget": "1"})

    found = cards_on(answer_id)

    assert sorted((c["list_id"], c["budget"]) for c in found) == sorted([(made["id"], "6000"), ("another-list", "1")])


def test_a_message_keeps_at_most_five_cards_the_newest(tracker):  # noqa: F811
    answer_id = done_of(ask("hello there")).assistant_message_id

    for number in range(7):
        repository.add_card(answer_id, {"list_id": f"list-{number}"})

    assert [c["list_id"] for c in cards_on(answer_id)] == [f"list-{n}" for n in range(2, 7)]


def test_a_question_and_an_unknown_message_get_no_card(tracker):  # noqa: F811
    events = ask("hello there")

    repository.add_card(done_of(events).user_message_id, {"list_id": "x"})
    repository.add_card("no-such-message", {"list_id": "x"})

    assert cards_on(done_of(events).user_message_id) == []


def test_saved_cards_that_cannot_be_read_are_skipped(tracker):  # noqa: F811
    from database import SessionLocal
    from models import Message

    answer_id = done_of(ask("hello there")).assistant_message_id

    with SessionLocal() as db:
        db.get(Message, answer_id).cards = "this is not json"
        db.commit()

    assert cards_on(answer_id) == []


# ---------- Over gRPC ----------

def test_a_reload_returns_the_card_through_list_messages(tracker):  # noqa: F811
    made = groceries()
    ask("my groceries budget is 5000")

    async def work(stub):
        return await stub.ListMessages(chat_pb2.ListMessagesRequest(user_id=USER, conversation_id=CHAT, page_size=50))

    response = call(work)
    with_cards = [m for m in response.messages if m.cards]

    assert len(with_cards) == 1
    card = with_cards[0].cards[0]
    assert (card.list_id, card.list_name, card.budget, card.spent, card.remaining) == (
        made["id"], "Groceries", "5000", "0", "5000",
    )
    assert card.sentence == "Groceries: 5,000 left of 5,000." and card.as_of.seconds > 0
    assert with_cards[0].role == chat_pb2.ROLE_ASSISTANT


def test_a_card_with_items_and_a_missing_rate_goes_into_the_message_whole():
    made = tracker_lists.create_list(USER, "Groceries", "spending", checklist=True)
    tracker_lists.write_budget(USER, made["id"], "5000", "INR")
    tracker_repo.save_record(USER, str(uuid.uuid4()), Decimal("160"), "Rs", "milk", DAY, "m", "c", list_id=made["id"])

    card = to_budget_card(tracker_budget.snapshot(USER, made["id"]))

    assert (card.unit, list(card.missing), list(card.converted), card.checklist) == ("INR", ["Rs"], [], True)
    assert [(i.name, i.amount, i.unit, i.done) for i in card.items] == [("milk", "160", "Rs", False)]
    assert card.sentence.startswith("Groceries: 5,000 INR left of 5,000 INR. Not counted yet (no rate): Rs.")


def test_snapshot_is_none_without_a_budget_and_for_another_users_list():
    made = groceries()

    assert tracker_budget.snapshot(USER, made["id"]) is None

    tracker_lists.write_budget(USER, made["id"], "100", "")

    assert tracker_budget.snapshot("u2", made["id"]) is None
    assert tracker_budget.snapshot(USER, made["id"])["sentence"] == "Groceries: 100 left of 100."
