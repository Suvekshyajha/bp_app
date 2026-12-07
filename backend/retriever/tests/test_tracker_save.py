"""Records are saved only after the user approves the card, with the values shown."""

import asyncio
from datetime import date
from decimal import Decimal

import grpc
import pytest

import chat_pb2
import chat_pb2_grpc
import tracker_repo
import turn
from main import HistoryServicer
from test_fact_approval import CHAT, USER, ask, contents, proposed, threads  # noqa: F401
from test_tracker_turn import TODAY, card_of, item, keep, stored, tracker  # noqa: F401


def decide(thread_id, decisions, user=USER):
    return asyncio.run(turn.resolve_proposal(user, thread_id, decisions))


def logged(reply, message="Spent 450 inr on lunch"):
    reply["items"] = [item("450", "inr", "lunch")]
    return card_of(ask(message))


def test_approving_saves_the_record_with_the_shown_values(tracker):
    card = logged(tracker[1])

    result = decide(card.thread_id, [{"index": 0, "approve": True}])

    assert result["recorded"] == 1 and result["remembered"] == []
    found = stored()
    assert [(r["amount"], r["unit"], r["category"], r["date"]) for r in found] == [
        (Decimal("450"), "inr", "lunch", TODAY),
    ]
    assert threads() == []


def test_rejecting_saves_nothing_and_ends_the_pause(tracker):
    card = logged(tracker[1])

    result = decide(card.thread_id, [{"index": 0, "approve": False}])

    assert result["recorded"] == 0 and stored() == [] and threads() == []


def test_an_item_left_out_of_the_decision_is_rejected(tracker):
    card = logged(tracker[1])

    assert decide(card.thread_id, [])["recorded"] == 0
    assert stored() == []


def test_approving_twice_leaves_one_record(tracker):
    card = logged(tracker[1])
    decide(card.thread_id, [{"index": 0, "approve": True}])

    with pytest.raises(turn.ProposalNotFound):
        decide(card.thread_id, [{"index": 0, "approve": True}])

    assert len(stored()) == 1


def test_the_user_can_edit_the_amount_unit_category_and_day_on_the_card(tracker):
    card = logged(tracker[1])

    decide(card.thread_id, [{
        "index": 0, "approve": True, "amount": "500.5", "unit": "inr", "category": "Dinner",
        "date": "2026-12-05",
    }])

    assert [(r["amount"], r["unit"], r["category"], r["date"]) for r in stored()] == [
        (Decimal("500.5"), "inr", "dinner", date(2026, 12, 5)),
    ]


@pytest.mark.parametrize("edit", [
    {"amount": "-5"}, {"amount": "0"}, {"amount": "1.234"}, {"amount": "abc"}, {"amount": "1e9"},
    {"date": "2099-01-01"}, {"date": "1800-01-01"}, {"date": "not a day"},
])
def test_an_invalid_edit_keeps_the_proposed_value(tracker, edit):
    card = logged(tracker[1])

    decide(card.thread_id, [{"index": 0, "approve": True, **edit}])

    assert [(r["amount"], r["date"]) for r in stored()] == [(Decimal("450"), TODAY)]


def test_two_items_are_saved_under_their_own_ids(tracker):
    tracker[1]["items"] = [item("5", "km", "ran"), item("300", "inr", "coffee")]
    card = card_of(ask("Ran 5 km and spent 300 inr on coffee"))

    result = decide(card.thread_id, [{"index": 0, "approve": True}, {"index": 1, "approve": True}])

    assert result["recorded"] == 2
    assert sorted((r["category"], r["amount"]) for r in stored()) == [("coffee", Decimal("300")), ("ran", Decimal("5"))]


def test_approving_a_correction_changes_the_record_instead_of_adding_one(tracker):
    keep("450", "lunch", date(2026, 12, 9))
    tracker[1]["items"] = [item("350")]
    card = card_of(ask("Sorry, it was 350"))

    result = decide(card.thread_id, [{"index": 0, "approve": True}])

    assert result["recorded"] == 1
    assert [(r["amount"], r["category"], r["date"]) for r in stored()] == [
        (Decimal("350"), "lunch", date(2026, 12, 9)),
    ]


def test_a_correction_for_a_record_deleted_meanwhile_changes_nothing(tracker):
    keep("450", "lunch", date(2026, 12, 9))
    tracker[1]["items"] = [item("350")]
    card = card_of(ask("Sorry, it was 350"))
    tracker_repo.delete_record(USER, stored()[0]["id"])

    result = decide(card.thread_id, [{"index": 0, "approve": True}])

    assert result["recorded"] == 0 and stored() == []


def test_the_service_carries_the_record_fields_both_ways(tracker):
    card = logged(tracker[1])

    async def run():
        server = grpc.aio.server()
        chat_pb2_grpc.add_HistoryServiceServicer_to_server(HistoryServicer(), server)
        port = server.add_insecure_port("127.0.0.1:0")
        await server.start()

        try:
            async with grpc.aio.insecure_channel(f"127.0.0.1:{port}") as channel:
                stub = chat_pb2_grpc.HistoryServiceStub(channel)

                waiting = (await stub.ListFacts(chat_pb2.ListFactsRequest(user_id=USER))).proposals
                shown = waiting[0].items[0]
                assert (shown.kind, shown.op, shown.amount, shown.unit, shown.category, shown.date, shown.date_assumed) == (
                    "record", "add", "450", "inr", "lunch", "2026-12-10", True,
                )

                reply = await stub.ResolveFactProposal(chat_pb2.ResolveFactProposalRequest(
                    user_id=USER, thread_id=card.thread_id,
                    decisions=[chat_pb2.FactDecision(index=0, approve=True, amount="500", unit="inr", category="dinner", date="2026-12-05")],
                ))
                assert reply.recorded == 1 and reply.journaled == 0 and list(reply.remembered) == []
        finally:
            await server.stop(None)

    asyncio.run(run())

    assert [(r["amount"], r["unit"], r["category"], r["date"]) for r in stored()] == [
        (Decimal("500"), "inr", "dinner", date(2026, 12, 5)),
    ]


def test_clearing_a_proposed_unit_on_the_card_saves_no_unit(tracker):
    tracker[1]["items"] = [item("5", "km", "ran")]
    card = card_of(ask("Ran 5 km"))

    decide(card.thread_id, [{"index": 0, "approve": True, "unit": "-"}])

    assert [(r["amount"], r["unit"]) for r in stored()] == [(Decimal("5"), "")]


def test_an_empty_unit_in_a_decision_keeps_the_proposed_unit(tracker):
    tracker[1]["items"] = [item("5", "km", "ran")]
    card = card_of(ask("Ran 5 km"))

    decide(card.thread_id, [{"index": 0, "approve": True, "unit": ""}])

    assert [r["unit"] for r in stored()] == ["km"]


def test_approving_a_second_identical_card_saves_nothing_new(tracker):
    """Sent twice before the first card was answered: both cards are shown, but
    only one record is saved."""

    first = logged(tracker[1])
    second = card_of(ask("Spent 450 inr on lunch"))

    assert first.thread_id != second.thread_id

    one = decide(first.thread_id, [{"index": 0, "approve": True}])
    two = decide(second.thread_id, [{"index": 0, "approve": True}])

    assert (one["recorded"], two["recorded"]) == (1, 0)
    assert [(r["amount"], r["category"]) for r in stored()] == [(Decimal("450"), "lunch")]


def test_two_identical_items_in_one_message_are_both_saved(tracker):
    tracker[1]["items"] = [item("300", "inr", "coffee"), item("300", "inr", "coffee")]
    card = card_of(ask("Spent 300 inr on coffee and 300 inr on coffee"))

    result = decide(card.thread_id, [{"index": 0, "approve": True}, {"index": 1, "approve": True}])

    assert result["recorded"] == 2 and len(stored()) == 2


def test_a_same_looking_record_on_another_day_or_in_another_chat_is_not_a_repeat(tracker):
    keep("450", "lunch", date(2026, 12, 9), unit="inr")
    keep("450", "lunch", TODAY, unit="inr", chat="another-chat")
    card = logged(tracker[1])

    result = decide(card.thread_id, [{"index": 0, "approve": True}])

    assert result["recorded"] == 1 and len(stored()) == 3
