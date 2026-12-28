"""A reminder asked for in chat: a card first, and it is set only when the user approves."""

import asyncio

import pytest

import records_client
import records_pb2
import reminder_chat
import turn
from test_fact_approval import CHAT, USER, ask, proposed, threads  # noqa: F401
from test_tracker_turn import card_of, done_of, tracker  # noqa: F401


def decide(card, **decision):
    return asyncio.run(turn.resolve_proposal(USER, card.thread_id, [{"index": 0, "approve": True, **decision}]))


def stored(user=USER):
    return list(records_client.call("ListReminders", records_pb2.UserRequest(user_id=user)).reminders)


def test_nothing_is_set_until_it_is_approved_and_then_once(tracker):  # noqa: F811
    turned = ask("remind me to pay the groceries budget of 5000 tomorrow at 5pm")
    card = card_of(turned)

    assert done_of(turned).answer == reminder_chat.CARD
    assert card.items[0]["kind"] == "reminder" and card.items[0]["text"] == "Pay the groceries budget of 5000"
    assert (card.items[0]["time"], card.items[0]["repeat"]) == ("17:00", "none")
    assert stored() == []

    result = decide(card)
    assert (result["reminded"], result["reminder_problem"], result["remembered"]) == (1, "", [])
    assert [(one.text, one.time) for one in stored()] == [("Pay the groceries budget of 5000", "17:00")]
    assert stored("someone-else") == [] and threads() == []

    with pytest.raises(turn.ProposalNotFound):
        decide(card)


def test_what_the_user_changed_on_the_card_is_what_is_set(tracker):  # noqa: F811
    card = card_of(ask("remind me to call the bank every day at 8am"))
    decide(card, text="Call the new bank", date="2027-06-01", time="09:30")

    (one,) = stored()
    assert (one.text, one.day, one.time, one.repeat) == ("Call the new bank", "2027-06-01", "09:30", "daily")


def test_a_time_that_passed_while_the_card_waited_is_told(tracker):  # noqa: F811
    result = decide(card_of(ask("remind me to call the bank tomorrow at 5pm")), date="2020-01-01")

    assert result["reminded"] == 0 and result["reminder_problem"] and stored() == []


def test_a_rejected_one_is_not_set(tracker):  # noqa: F811
    card = card_of(ask("remind me to call the bank tomorrow at 5pm"))
    asyncio.run(turn.resolve_proposal(USER, card.thread_id, [{"index": 0, "approve": False}]))

    assert stored() == [] and threads() == []


def test_the_missing_part_is_asked_for_in_the_chat(tracker):  # noqa: F811
    assert done_of(ask("remind me to call the bank")).answer == reminder_chat.WHEN
    assert card_of(ask("tomorrow at 5pm")).items[0]["text"] == "Call the bank"


def test_records_away_keeps_the_card(tracker, monkeypatch):  # noqa: F811
    card = card_of(ask("remind me to call the bank tomorrow at 5pm"))
    real = records_client.call

    def down(method, request):
        raise records_client.RecordsUnavailable

    monkeypatch.setattr(records_client, "call", down)
    with pytest.raises(records_client.RecordsUnavailable):
        decide(card)

    monkeypatch.setattr(records_client, "call", real)
    assert decide(card)["reminded"] == 1
