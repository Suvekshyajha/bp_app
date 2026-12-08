"""Bodyweight exercises ("i did 30 pushups") and answers the model drops."""

import pytest

import llm
import tracker_lists
from test_fact_approval import USER, ask, proposed, threads  # noqa: F401
from test_tracker_followup import said
from test_tracker_turn import card_of, item, stored, tracker  # noqa: F401


@pytest.fixture
def model(tracker, monkeypatch):  # noqa: F811
    calls, reply = [], {"items": []}

    async def extract(message, categories, last, **extra):
        calls.append(message)
        return [dict(entry) for entry in reply["items"]]

    monkeypatch.setattr(llm, "extract_records", extract)

    return calls, reply


@pytest.mark.parametrize("message, category, detail", [
    ("i did 30 pushups", "pushups", {"reps": 30}),
    ("did thirty squats today", "squats", {"reps": 30}),
    ("I did 3 sets of 10 pull ups", "pull ups", {"sets": 3, "reps": 10}),
])
def test_an_exercise_goes_to_the_workout_list_without_a_model_call(model, message, category, detail):
    calls, _ = model
    tracker_lists.create_list(USER, "Gym", "workout")

    card = card_of(ask(message))

    assert [(i["category"], i["list_name"]) for i in card.items] == [(category, "Gym")]
    assert {k: v for k, v in card.items[0].items() if k in ("sets", "reps") and v} == detail
    assert calls == [] and stored() == []


def test_an_exercise_with_no_workout_list_is_never_put_in_expenses(model):
    events = ask("i did 30 pushups")

    assert card_of(events) is None and stored() == []
    assert "create a workout list" in said(events)


def test_the_answer_to_what_for_is_used_when_the_model_drops_it(model):
    _, reply = model
    reply["items"] = [item("30", "inr", "")]
    assert said(ask("spent 30 inr")) == "What was the 30 for?"

    card = card_of(ask("stationery"))

    assert [(i["amount"], i["category"]) for i in card.items] == [("30", "stationery")]


# ---------- Money written against its currency ----------

@pytest.mark.parametrize("written", ["150rs", "rs150", "Rs.150", "150inr", "150 rs", "₹150"])
def test_a_currency_written_against_the_amount_is_read(model, written):
    calls, reply = model
    unit = "" if written == "₹150" else ("inr" if "inr" in written else "rs")
    reply["items"] = [item(written, unit, "lunch")]

    events = ask(f"i spent {written} on lunch")

    if unit:
        assert [(i["amount"], i["unit"], i["category"]) for i in card_of(events).items] == [("150", unit, "lunch")]
    else:
        assert said(events).startswith("What unit is the")


def test_the_unit_stuck_to_the_amount_is_not_asked_again(model):
    _, reply = model
    reply["items"] = [item("150rs", "", "lunch")]

    card = card_of(ask("i spent 150rs on lunch"))

    assert [(i["amount"], i["unit"]) for i in card.items] == [("150", "rs")]


def test_the_answer_is_used_when_the_model_changes_the_word(model):
    _, reply = model
    reply["items"] = [item("150", "rs", "food")]
    assert said(ask("150 rs on lucnh")) == "What was the 150 for?"

    card = card_of(ask("lunch"))

    assert [(i["amount"], i["category"]) for i in card.items] == [("150", "lunch")]
