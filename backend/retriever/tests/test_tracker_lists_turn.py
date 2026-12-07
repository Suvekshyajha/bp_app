"""Logging into a named list from chat: the list is the one the message names, never a guess."""

import asyncio
from decimal import Decimal

import grpc
import pytest

import chat_pb2
import chat_pb2_grpc
import llm
import tracker_lists
import tracker_parse
import tracker_repo
import turn
from main import HistoryServicer
from test_fact_approval import CHAT, USER, ask, proposed, threads  # noqa: F401
from test_tracker_followup import said, want  # noqa: F401
from test_tracker_save import decide  # noqa: F401
from test_tracker_turn import TODAY, card_of, item, tracker  # noqa: F401


@pytest.fixture
def hints(tracker, monkeypatch):
    """The extractor with the optional list-names argument, and what it was given."""

    calls, reply = tracker
    seen = []

    async def extract(message, categories, last, lists=None):
        seen.append({"message": message, "lists": lists})
        calls.append({"message": message, "categories": list(categories), "last": last})
        return reply["items"]

    monkeypatch.setattr(llm, "extract_records", extract)

    return seen


def lists_of(card):
    return {(i["list_name"], i["list_id"]) for i in card.items}


def kept():
    return tracker_repo.list_records(USER, None, None, None, 50)["items"]


def test_a_message_that_names_a_list_logs_into_it(hints, tracker):
    groceries = tracker_lists.create_list(USER, "Groceries", "spending")
    want(tracker[1], item("60", "inr", "milk"))

    card = card_of(ask("Add milk 60 inr to groceries"))

    assert lists_of(card) == {("Groceries", groceries["id"])}
    assert [(i["amount"], i["category"]) for i in card.items] == [("60", "milk")]


def test_a_message_with_no_list_goes_to_the_default_one(hints, tracker):
    tracker_lists.create_list(USER, "Groceries", "spending")
    want(tracker[1], item("450", "inr", "lunch"))

    card = card_of(ask("Spent 450 inr on lunch"))

    assert lists_of(card) == {("Expenses", tracker_lists.default_list(USER)["id"])}


def test_the_model_is_told_the_list_names_only_when_there_are_several(hints, tracker):
    want(tracker[1], item("450", "inr", "lunch"))
    ask("Spent 450 inr on lunch")
    tracker_lists.create_list(USER, "Groceries", "spending")
    ask("Spent 450 inr on lunch again")

    assert [entry["lists"] for entry in hints] == [None, ["Expenses", "Groceries"]]


def test_the_list_name_itself_is_never_taken_as_the_category(hints, tracker):
    tracker_lists.create_list(USER, "Groceries", "spending")
    want(tracker[1], item("60", "inr", "groceries"))

    events = ask("Add 60 inr to groceries")

    assert card_of(events) is None
    assert said(events) == "What was the 60 for?"


def test_the_answer_to_a_question_keeps_the_list_the_first_message_named(hints, tracker):
    groceries = tracker_lists.create_list(USER, "Groceries", "spending")
    want(tracker[1], item("60", "", "milk"))
    assert tracker_parse.question_kind(said(ask("Add milk 60 to groceries"))) == "unit"

    want(tracker[1], item("60", "inr", "milk"))
    card = card_of(ask("inr"))

    assert lists_of(card) == {("Groceries", groceries["id"])}


def test_every_item_of_a_list_message_goes_to_the_named_list(hints, tracker):
    groceries = tracker_lists.create_list(USER, "Groceries", "spending")
    want(tracker[1], item("60", "inr", "milk"), item("40", "inr", "bread"))

    card = card_of(ask("groceries:\nmilk 60 inr\nbread 40 inr"))

    assert lists_of(card) == {("Groceries", groceries["id"])} and len(card.items) == 2


def test_approving_saves_the_record_into_the_named_list(hints, tracker):
    groceries = tracker_lists.create_list(USER, "Groceries", "spending")
    want(tracker[1], item("60", "inr", "milk"))
    card = card_of(ask("Add milk 60 inr to groceries"))

    result = decide(card.thread_id, [{"index": 0, "approve": True}])

    assert result["recorded"] == 1
    assert [(r["category"], r["list_id"]) for r in kept()] == [("milk", groceries["id"])]
    assert tracker_repo.list_records(USER, None, None, None, 10, list_id=tracker_lists.default_list(USER)["id"])["matched"] == 0


def test_approving_without_a_named_list_saves_into_the_default_list(hints, tracker):
    want(tracker[1], item("450", "inr", "lunch"))
    card = card_of(ask("Spent 450 inr on lunch"))

    decide(card.thread_id, [{"index": 0, "approve": True}])

    assert [r["list_id"] for r in kept()] == [tracker_lists.default_list(USER)["id"]]


def test_a_list_deleted_before_approval_saves_nothing_and_never_falls_back(hints, tracker):
    groceries = tracker_lists.create_list(USER, "Groceries", "spending")
    want(tracker[1], item("60", "inr", "milk"))
    card = card_of(ask("Add milk 60 inr to groceries"))
    tracker_lists.delete_list(USER, groceries["id"])

    result = decide(card.thread_id, [{"index": 0, "approve": True}])

    assert result["recorded"] == 0 and kept() == []


def test_another_users_list_name_is_not_found_in_my_message(hints, tracker):
    tracker_lists.create_list("u2", "Groceries", "spending")
    want(tracker[1], item("60", "inr", "milk"))

    card = card_of(ask("Add milk 60 inr to groceries"))

    assert lists_of(card) == {("Expenses", tracker_lists.default_list(USER)["id"])}


def test_the_card_over_grpc_carries_the_list(hints, tracker):
    groceries = tracker_lists.create_list(USER, "Groceries", "spending")
    want(tracker[1], item("60", "inr", "milk"))
    ask("Add milk 60 inr to groceries")

    async def run():
        server = grpc.aio.server()
        chat_pb2_grpc.add_HistoryServiceServicer_to_server(HistoryServicer(), server)
        port = server.add_insecure_port("127.0.0.1:0")
        await server.start()

        try:
            async with grpc.aio.insecure_channel(f"127.0.0.1:{port}") as channel:
                stub = chat_pb2_grpc.HistoryServiceStub(channel)
                return (await stub.ListFacts(chat_pb2.ListFactsRequest(user_id=USER))).proposals
        finally:
            await server.stop(None)

    shown = asyncio.run(run())[0].items[0]

    assert (shown.list_id, shown.list_name) == (groceries["id"], "Groceries")
