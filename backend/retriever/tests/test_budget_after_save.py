"""A budget card after an approved save, and ticking an item from the card."""

import asyncio
import uuid
from datetime import date
from decimal import Decimal

import grpc
import pytest

import chat_pb2
import llm
import main
import repository
import tracker_budget
import tracker_lists
import tracker_repo
import turn
from test_fact_approval import CHAT, USER, ask, proposed  # noqa: F401
from test_tracker_service import call
from test_tracker_turn import card_of, done_of, item, tracker  # noqa: F401

OTHER = "u2"
DAY = date(2026, 12, 5)
PRICE = "How much was the {name}?"


@pytest.fixture(autouse=True)
def database(session_factory):
    return session_factory


@pytest.fixture
def logging_in(tracker, monkeypatch):  # noqa: F811
    """The model's reading of "spent 300 on rice", whatever lists the user has."""

    async def extract(message, categories, last, lists=None):
        return tracker[1]["items"]

    monkeypatch.setattr(llm, "extract_records", extract)

    return tracker[1]


def budgeted(name="Groceries", budget="5000", unit="", checklist=False, user=USER):
    made = tracker_lists.create_list(user, name, "spending", checklist=checklist)

    if budget:
        tracker_lists.write_budget(user, made["id"], budget, unit)

    return made


def add(list_id, category, amount="60", unit="", user=USER):
    record_id = str(uuid.uuid4())
    assert tracker_repo.save_record(user, record_id, Decimal(amount), unit, category, DAY, "m", "c", list_id=list_id)

    return record_id


def approve(card, **changes):
    return asyncio.run(turn.resolve_proposal(USER, card.thread_id, [{"index": 0, "approve": True, **changes}]))


def messages():
    return {m["id"]: m for m in repository.list_messages(USER, CHAT, 50, None)[0]}


def code_of(work):
    async def run(stub):
        try:
            await work(stub)
        except grpc.aio.AioRpcError as error:
            return error.code()

    return call(run)


# ---------- After an approved save ----------

def test_approving_a_record_into_a_budgeted_list_shows_its_budget(logging_in):
    made = budgeted()
    logging_in["items"] = [item("300", "inr", "rice")]
    events = ask("Spent 300 inr on rice")

    result = approve(card_of(events), list_id=made["id"])

    assert result["recorded"] == 1 and result["recorded_lists"] == [made["id"]]
    assert result["assistant_message_id"] == done_of(events).assistant_message_id
    assert len(asyncio.run(main._budget_cards_after_save(USER, result))) == 1
    kept = messages()[result["assistant_message_id"]]["cards"]
    assert [(c["list_id"], c["spent"], c["remaining"]) for c in kept] == [(made["id"], "300", "4700")]


def test_a_record_with_no_list_goes_to_the_default_list_and_its_budget_shows(logging_in):
    default = tracker_lists.default_list(USER)
    tracker_lists.write_budget(USER, default["id"], "1000", "")
    logging_in["items"] = [item("250", "inr", "lunch")]

    result = approve(card_of(ask("Spent 250 inr on lunch")))

    assert result["recorded_lists"] == [default["id"]]
    assert tracker_budget.snapshot(USER, default["id"])["remaining"] == "750"


def test_a_list_with_no_budget_gets_no_card(logging_in):
    made = budgeted(budget=None)
    logging_in["items"] = [item("300", "inr", "rice")]
    events = ask("Spent 300 inr on rice")

    result = approve(card_of(events), list_id=made["id"])

    assert result["recorded"] == 1
    assert messages()[result["assistant_message_id"]]["cards"] == []


def test_rejecting_the_card_shows_no_budget(logging_in):
    made = budgeted()
    logging_in["items"] = [item("300", "inr", "rice")]
    card = card_of(ask("Spent 300 inr on rice"))

    result = asyncio.run(turn.resolve_proposal(USER, card.thread_id, [{"index": 0, "approve": False}]))

    assert result["recorded"] == 0 and result["recorded_lists"] == []
    assert messages()[result["assistant_message_id"]]["cards"] == []
    assert tracker_budget.snapshot(USER, made["id"])["spent"] == "0"


def test_two_records_into_two_budgeted_lists_show_both(logging_in):
    one, two = budgeted("Groceries"), budgeted("Travel", "2000")
    logging_in["items"] = [item("300", "inr", "rice"), item("100", "inr", "bus")]
    card = card_of(ask("Spent 300 inr on rice and 100 inr on bus"))

    result = asyncio.run(turn.resolve_proposal(USER, card.thread_id, [
        {"index": 0, "approve": True, "list_id": one["id"]}, {"index": 1, "approve": True, "list_id": two["id"]},
    ]))

    assert sorted(result["recorded_lists"]) == sorted([one["id"], two["id"]])
    assert len(asyncio.run(main._budget_cards_after_save(USER, result))) == 2
    assert len(messages()[result["assistant_message_id"]]["cards"]) == 2


def test_the_service_returns_the_cards_of_an_approved_save(logging_in):
    made = budgeted()
    logging_in["items"] = [item("300", "inr", "rice")]
    card = card_of(ask("Spent 300 inr on rice"))

    async def work(stub):
        return await stub.ResolveFactProposal(chat_pb2.ResolveFactProposalRequest(
            user_id=USER, thread_id=card.thread_id,
            decisions=[chat_pb2.FactDecision(index=0, approve=True, list_id=made["id"])],
        ))

    reply = call(work)

    assert reply.recorded == 1 and len(reply.cards) == 1
    assert (reply.cards[0].list_id, reply.cards[0].spent, reply.cards[0].remaining) == (made["id"], "300", "4700")


# ---------- GetBudgetStatus ----------

def test_the_status_is_returned_and_is_refused_for_no_budget_and_for_another_user():
    made, plain = budgeted(), budgeted("Plain", budget=None)

    async def work(stub):
        return await stub.GetBudgetStatus(chat_pb2.BudgetStatusRequest(user_id=USER, list_id=made["id"]))

    got = call(work)

    assert (got.list_name, got.budget, got.remaining, got.sentence) == ("Groceries", "5000", "5000", "Groceries: 5,000 left of 5,000.")

    for user, list_id in ((USER, plain["id"]), (OTHER, made["id"]), (USER, "no-such-list")):
        async def refused(stub, user=user, list_id=list_id):
            await stub.GetBudgetStatus(chat_pb2.BudgetStatusRequest(user_id=user, list_id=list_id))

        assert code_of(refused) == grpc.StatusCode.NOT_FOUND


def test_the_status_needs_a_user_and_a_list():
    async def work(stub):
        await stub.GetBudgetStatus(chat_pb2.BudgetStatusRequest(user_id=USER))

    assert code_of(work) == grpc.StatusCode.INVALID_ARGUMENT


# ---------- TickBudgetItem ----------

def tick(record_id, done=True, amount="", unit="", user=USER, chat=CHAT):
    async def work(stub):
        return await stub.TickBudgetItem(chat_pb2.TickBudgetRequest(
            user_id=user, conversation_id=chat, record_id=record_id, done=done, amount=amount, unit=unit,
        ))

    return call(work)


def failing(record_id, **kwargs):
    async def work(stub):
        await stub.TickBudgetItem(chat_pb2.TickBudgetRequest(
            user_id=kwargs.get("user", USER), conversation_id=kwargs.get("chat", CHAT),
            record_id=record_id, done=kwargs.get("done", True), amount=kwargs.get("amount", ""),
        ))

    return code_of(work)


@pytest.fixture
def chat(tracker):  # noqa: F811
    ask("hello there")


def test_ticking_in_the_card_adds_a_confirmation_and_the_new_card_to_the_chat(chat):
    made = budgeted(checklist=True)
    milk = add(made["id"], "milk", "60")

    reply = tick(milk)

    assert reply.text == "Ticked off: milk. Groceries: 4,940 left of 5,000."
    assert (reply.card.spent, reply.card.remaining) == ("60", "4940") and reply.card.items[0].done
    saved = messages()[reply.message_id]
    assert (saved["role"], saved["content"]) == ("assistant", reply.text)
    assert [c["remaining"] for c in saved["cards"]] == ["4940"]


def test_unticking_in_the_card_gives_the_money_back(chat):
    made = budgeted(checklist=True)
    milk = add(made["id"], "milk", "60")
    tick(milk)

    reply = tick(milk, done=False)

    assert reply.text == "Unticked: milk. Groceries: 5,000 left of 5,000." and reply.card.remaining == "5000"


def test_ticking_twice_changes_nothing_and_adds_no_message(chat):
    made = budgeted(checklist=True)
    milk = add(made["id"], "milk", "60")
    tick(milk)
    before = len(messages())

    again = tick(milk)

    assert again.message_id == "" and again.text == "" and again.card.remaining == "4940"
    assert len(messages()) == before


def test_an_item_with_no_price_needs_one_and_is_not_ticked_without_it(chat):
    made = budgeted(checklist=True)
    bread = add(made["id"], "bread", "0")
    before = len(messages())

    reply = tick(bread)

    assert reply.text == PRICE.format(name="bread") and reply.message_id == ""
    assert tracker_repo.get_record(USER, bread)["done"] is False and len(messages()) == before


def test_the_price_given_in_the_card_is_what_the_item_cost(chat):
    made = budgeted(checklist=True)
    bread = add(made["id"], "bread", "0")

    reply = tick(bread, amount="45", unit="Rs")

    assert reply.text == "Ticked off: bread. Groceries: 4,955 left of 5,000." and reply.card.remaining == "4955"
    found = tracker_repo.get_record(USER, bread)
    assert (found["amount"], found["unit"], found["done"]) == (Decimal("45"), "rs", True)


@pytest.mark.parametrize("amount", ["0", "-5", "abc", "NaN", "Infinity", "1e30"])
def test_a_bad_price_is_refused_and_nothing_changes(chat, amount):
    made = budgeted(checklist=True)
    bread = add(made["id"], "bread", "0")

    assert failing(bread, amount=amount) == grpc.StatusCode.INVALID_ARGUMENT
    assert tracker_repo.get_record(USER, bread)["done"] is False


def test_another_users_item_chat_and_list_are_not_found(chat):
    theirs = budgeted(checklist=True, user=OTHER)
    their_item = add(theirs["id"], "milk", "60", user=OTHER)
    mine = budgeted("Mine", checklist=True)
    my_item = add(mine["id"], "tea", "10")

    assert failing(their_item) == grpc.StatusCode.NOT_FOUND
    assert failing(my_item, user=OTHER) == grpc.StatusCode.NOT_FOUND
    assert failing(my_item, chat="not-my-chat") == grpc.StatusCode.NOT_FOUND
    assert failing("no-such-record") == grpc.StatusCode.NOT_FOUND
    assert tracker_repo.get_record(OTHER, their_item)["done"] is False
    assert tracker_repo.get_record(USER, my_item)["done"] is False


def test_an_item_of_a_list_with_no_budget_or_no_checklist_is_not_found(chat):
    no_budget = budgeted("Plain", budget=None, checklist=True)
    not_checklist = budgeted("Spend")
    first, second = add(no_budget["id"], "milk", "60"), add(not_checklist["id"], "rice", "60")

    assert failing(first) == grpc.StatusCode.NOT_FOUND and failing(second) == grpc.StatusCode.NOT_FOUND


def test_the_request_needs_a_user_a_chat_and_an_item(chat):
    async def work(stub):
        await stub.TickBudgetItem(chat_pb2.TickBudgetRequest(user_id=USER, record_id="x", done=True))

    assert code_of(work) == grpc.StatusCode.INVALID_ARGUMENT


def test_a_converted_item_is_ticked_with_the_rate_applied(chat):
    import tracker_rates

    made = budgeted(unit="INR", checklist=True)
    milk = add(made["id"], "milk", "160", unit="Rs")
    tracker_rates.set_rate(USER, Decimal("1"), "INR", Decimal("1.6"), "Rs")

    reply = tick(milk)

    assert reply.card.remaining == "4900" and list(reply.card.converted) == ["Rs"]
