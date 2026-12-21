"""The model reads each message first and decides what it is for; code checks
what it returns, and the rules take over when it is unavailable."""

import json
from datetime import date
from decimal import Decimal

import pytest

import journal_dates
import journal_repo
import tracker_lists
import tracker_repo
import understand
from test_fact_approval import CHAT, USER, ask, proposed, resolve  # noqa: F401
from test_tracker_turn import card_of, done_of, keep, stored, text_of

TODAY = date(2026, 12, 10)


@pytest.fixture
def ai(proposed, rewriter, monkeypatch):  # noqa: F811
    """Sets what the reading model answers."""

    proposed.clear()
    monkeypatch.setattr(understand, "ENABLED", True)
    monkeypatch.setattr(journal_dates, "local_today", lambda zone="", now=None: TODAY)

    def reply(intent, **fields):
        rewriter.reply = json.dumps({"intent": intent, **fields})

    reply.model = rewriter
    return reply


def record(item="", amount="", unit="", **more):
    return {"item": item, "amount": amount, "unit": unit, **more}


def rows(events):
    return [(i["category"], i["amount"], i["unit"], i["list_name"], i["date"]) for i in card_of(events).items]


@pytest.mark.parametrize("message, item, amount", [
    ("lunch was fifty", "lunch", "50"),
    ("petrol five hundred", "petrol", "500"),
    ("grocries ma milk 80 halnu", "milk", "80"),
])
def test_loose_wording_gives_a_card(ai, message, item, amount):
    ai("add", records=[record(item, amount, "inr")])

    events = ask(message)

    assert rows(events) == [(item, amount, "inr", "Expenses", "2026-12-10")]
    assert stored() == []


def test_a_unit_is_taken_from_the_users_own_history(ai):
    keep("150", "momo", TODAY, unit="npr", chat="old")
    ai("add", records=[record("momo", "200")])

    assert rows(ask("momo 200"))[0][2] == "npr"


def test_with_no_history_the_unit_is_asked(ai):
    ai("add", records=[record("momo", "200")])

    events = ask("momo 200")

    assert card_of(events) is None
    assert text_of(events).startswith("What unit is the 200 in?")


def test_the_model_cannot_invent_an_amount(ai):
    ai("add", records=[record("lunch", "450", "inr")])

    events = ask("had lunch, add it to my expenses")

    assert card_of(events) is None
    assert text_of(events) == "How much was the lunch?"


def test_the_answer_to_a_follow_up_completes_the_record(ai):
    ai("add", records=[record("lunch", "", "inr")])
    ask("had lunch, add it to my expenses")
    ai("add", records=[record("lunch", "300", "inr")])

    events = ask("three hundred")

    assert rows(events)[0][:3] == ("lunch", "300", "inr")
    sent = json.loads(ai.model.calls[-1]["messages"][-1]["content"])
    assert sent["earlier"] == [
        {"user": "had lunch, add it to my expenses", "app": "How much was the lunch?"}
    ]


def test_an_amount_from_before_the_follow_up_still_counts(ai):
    ai("add", records=[record("", "300", "inr")])
    assert text_of(ask("gave 300 inr")) == "What was the 300 for?"
    ai("add", records=[record("coffee", "300", "inr")])

    assert rows(ask("coffee"))[0][:2] == ("coffee", "300")


def test_half_an_hour_of_jogging_is_thirty_minutes_in_the_workout_list(ai):
    tracker_lists.all_lists(USER)
    tracker_lists.create_list(USER, "Gym", "workout")
    ai("add", records=[record("jogging", minutes="30")])

    events = ask("did some jogging for half an hour")

    item = card_of(events).items[0]
    assert (item["category"], item["list_name"], item["minutes"]) == ("jogging", "Gym", 30)


def test_a_named_checklist_takes_items_with_no_price(ai):
    tracker_lists.all_lists(USER)
    tracker_lists.create_list(USER, "Shopping", "spending", True)
    ai("add", records=[record("milk", list="shopping"), record("eggs", list="shopping")])

    events = ask("milk n eggs for the shoping")

    assert [r[:4] for r in rows(events)] == [("milk", "0", "", "Shopping"), ("eggs", "0", "", "Shopping")]


def test_a_date_the_model_gives_is_checked(ai):
    ai("add", records=[record("tea", "20", "inr", date="2031-01-01")])

    assert rows(ask("tea 20 inr"))[0][4] == "2026-12-10"


def test_a_journal_entry_is_offered_and_saved_on_approval(ai):
    ai("journal_add", journal={"title": "Hike", "text": "Went hiking.", "when": "yesterday"})

    events = ask("jot this in jurnal went hiking yesterday")

    item = card_of(events).items[0]
    assert (item["kind"], item["title"], item["text"], item["date"]) == (
        "journal", "Hike", "Went hiking.", "2026-12-09")
    assert journal_repo.list_entries(USER, "", None, None, 5)["items"] == []

    resolve(card_of(events).thread_id, [{"index": 0, "approve": True}])

    assert len(journal_repo.list_entries(USER, "", None, None, 5)["items"]) == 1


def test_a_remark_the_model_copies_as_an_entry_stays_chat(ai):
    ai("journal_add", journal={"title": "", "text": "I went to the gym.", "when": ""})

    events = ask("I went to the gym")

    assert card_of(events) is None
    assert journal_repo.list_entries(USER, "", None, None, 5)["items"] == []


def test_an_amount_in_a_copied_remark_is_offered_as_an_expense_only(ai):
    keep("100", "lunch", TODAY, unit="inr", chat="old")
    ai("journal_add", records=[record("lunch", "600")], journal={"title": "", "text": "Spent 600 on lunch today", "when": ""})

    events = ask("spent 600 on lunch today")

    assert kinds(events) == [("record", "lunch")]


def test_a_how_to_question_is_not_turned_into_a_command_with_blanks(ai):
    ai("delete", command="delete <list name> list")

    events = ask("how do I remove a list?")

    assert card_of(events) is None and done_of(events).answer == "ok"


def test_a_loosely_worded_journal_question_goes_to_the_journal(ai):
    ai("journal_question", topic="", **{"from": "2026-12-01", "to": "2026-12-10"})

    events = ask("whats been going on with me lately")

    assert "journal entries" in done_of(events).answer


def test_unsure_where_to_save_asks(ai):
    ai("ask_where")

    assert text_of(ask("ran into an old friend 5")) == understand.WHERE


def test_chat_stays_chat_and_the_rules_do_not_override(ai):
    ai("chat")

    events = ask("my room is 12 by 14")

    assert card_of(events) is None and done_of(events).answer == "ok"


def test_a_command_is_run_by_the_existing_code(ai):
    keep("80", "tea", TODAY, unit="inr")
    ai("total", command="how much did I spend on tea")

    assert "80 inr" in text_of(ask("tea ka kharcha kitna"))


def test_a_command_with_a_number_the_user_did_not_say_is_dropped(ai):
    keep("80", "tea", TODAY, unit="inr")
    ai("change", command="change my tea to 900")

    events = ask("the tea thing is wrong")

    assert card_of(events) is None and stored()[0]["amount"] == Decimal("80")


def test_a_deletion_is_only_suggested(ai):
    keep("80", "tea", TODAY, unit="inr")
    ai("delete", command="delete my tea record")

    assert text_of(ask("get rid of that tea one")) == 'To do that, send: "delete my tea record"'
    assert len(stored()) == 1


def test_yes_to_a_deletion_is_handled_by_code_without_the_model(ai):
    keep("80", "tea", TODAY, unit="inr")
    ai("delete", command="delete my tea record")
    ask("delete my tea record")
    before = len(ai.model.calls)

    ask("yes")

    assert stored() == [] and len(ai.model.calls) == before


def test_a_file_in_a_message_is_pointed_to_upload(ai):
    ai("upload")

    assert text_of(ask("take in my report pdf")) == understand.UPLOAD


@pytest.mark.parametrize("broken", ["error", "garbage"])
def test_an_unavailable_model_falls_back_to_the_rules(ai, broken):
    if broken == "error":
        ai.model.error = RuntimeError("down")
    else:
        ai.model.reply = "sure!"

    assert "Delete the list" not in text_of(ask("make a list called Trip, checklist"))
    assert any(e["name"] == "Trip" for e in tracker_lists.all_lists(USER))


def test_reading_a_chat_message_does_not_create_the_default_list(ai):
    ai("chat")

    ask("hello there")

    assert tracker_lists.existing(USER) == []


@pytest.mark.parametrize("message, name, expected", [
    ("did 3 sets 12 reps bench press 40kg", "bench press", {"sets": 3, "reps": 12, "weight": "40", "weight_unit": "kg"}),
    ("bench 40kg 3x12", "bench", {"sets": 3, "reps": 12, "weight": "40", "weight_unit": "kg"}),
    ("squats 4 sets of 8 reps at 60 kgs", "squats", {"sets": 4, "reps": 8, "weight": "60", "weight_unit": "kgs"}),
    ("treadmill 20 min", "treadmill", {"minutes": 20}),
    ("deadlift 80kg, 3x5", "deadlift", {"sets": 3, "reps": 5, "weight": "80", "weight_unit": "kg"}),
])
def test_gym_shorthand_is_read_without_the_model(ai, message, name, expected):
    tracker_lists.all_lists(USER)
    tracker_lists.create_list(USER, "Gym", "workout")
    ai.model.error = RuntimeError("rate limited")

    events = ask(message)

    item = card_of(events).items[0]
    assert (item["category"], item["list_name"]) == (name, "Gym")
    assert {k: item[k] for k in expected} == expected


@pytest.mark.parametrize("message", ["bench 40kg was too heavy for me", "my desk is 3x12", "rice 5kg", "bench 45x12"])
def test_other_talk_is_not_an_exercise(message):
    import tracker_parse

    assert tracker_parse.exercise_item(message) is None


def test_each_set_keeps_its_reps_and_the_usual_weight_unit(ai):
    tracker_lists.all_lists(USER)
    gym = tracker_lists.create_list(USER, "Gym", "workout")
    tracker_repo.save_record(
        USER, "old-bench", Decimal(0), "", "bench press", TODAY, "m", "old",
        list_id=gym["id"], detail={"reps": 8, "weight": "40", "weight_unit": "kg"},
    )
    ai("add", records=[record("bench press", sets=1, reps=12, weight=45),
                       record("bench press", sets=1, reps=10, weight=50)])

    items = card_of(ask("bench press 45x12 50x10")).items

    assert [(i["sets"], i["reps"], i["weight"], i["weight_unit"]) for i in items] == [
        (1, 12, "45", "kg"), (1, 10, "50", "kg")]


BOTH = "spent 250 on momo today and save a journal entry about how I visited my friend and watched a movie"


def kinds(events):
    return [(i["kind"], i.get("category") or i["text"]) for i in card_of(events).items]


@pytest.mark.parametrize("key", ["journal", "journal_add"])
@pytest.mark.parametrize("intent", ["add", "journal_add"])
def test_an_expense_and_a_journal_entry_share_one_card(ai, intent, key):
    keep("100", "momo", TODAY, unit="inr", chat="old")
    ai(intent, records=[record("momo", "250")], **{key: {"text": "I visited my friend.", "when": "yesterday"}})

    events = ask(BOTH)

    assert kinds(events) == [("record", "momo"), ("journal", "I visited my friend.")]
    resolve(card_of(events).thread_id, [{"index": 0, "approve": True}, {"index": 1, "approve": True}])
    assert len(stored()) == 2 and len(journal_repo.list_entries(USER, "", None, None, 5)["items"]) == 1


def test_without_the_model_both_parts_survive_a_follow_up(ai, monkeypatch):
    import llm

    seen = []

    async def extract(message, categories, last, **extra):
        seen.append(message)
        return [{"amount": "250", "unit": "inr" if "inr" in message else "", "category": "momo", "date_words": "today"}]

    monkeypatch.setattr(llm, "extract_records", extract)
    ai.model.error = RuntimeError("rate limited")
    assert text_of(ask(BOTH)).startswith("What unit is the 250 in?")

    events = ask("inr")

    assert kinds(events) == [("record", "momo"), ("journal", "I visited my friend and watched a movie")]
    assert not any("friend" in message for message in seen)


@pytest.mark.parametrize("edits, expected", [
    ({}, {"sets": 4, "reps": 10, "weight": "40", "weight_unit": "kg"}),
    ({"sets": "5", "reps": "8", "weight": "42.5"}, {"sets": 5, "reps": 8, "weight": "42.5", "weight_unit": "kg"}),
    ({"weight": "-", "minutes": "15"}, {"sets": 4, "reps": 10, "minutes": 15}),
    ({"sets": "lots"}, {"sets": 4, "reps": 10, "weight": "40", "weight_unit": "kg"}),
])
def test_workout_values_edited_on_the_card_are_saved(ai, edits, expected):
    tracker_lists.all_lists(USER)
    tracker_lists.create_list(USER, "Gym", "workout")
    ai("add", records=[record("squats", sets=4, reps=10, weight=40, weight_unit="kg")])
    card = card_of(ask("today did 4x10 squats 40kg"))

    resolve(card.thread_id, [{"index": 0, "approve": True, **edits}])

    assert stored()[0]["detail"] == expected


@pytest.mark.parametrize("message", [
    "add 250 lunch to expenses and delete my last expense",
    "delete my last expense and add 250 lunch to expenses",
])
@pytest.mark.parametrize("answer, left", [("yes", []), ("no", [Decimal("80")])])
def test_a_delete_and_an_add_are_both_done_in_order(ai, message, answer, left):
    import chat_actions

    keep("80", "tea", TODAY, unit="inr")
    ai("add", records=[record("lunch", "250", "inr")])

    first = ask(message)

    assert text_of(first).endswith(chat_actions.CONFIRM) and "tea" in text_of(first)
    assert card_of(first) is None and len(stored()) == 1

    events = ask(answer)

    assert rows(events)[0][:2] == ("lunch", "250")
    assert [r["amount"] for r in stored()] == left


def test_the_rest_can_still_ask_a_follow_up_after_the_deletion(ai):
    keep("80", "tea", TODAY, unit="inr")
    ai("add", records=[record("lunch", "250")])
    ask("add 250 lunch to expenses and delete my last expense")

    assert text_of(ask("yes")).startswith("What unit is the 250 in?")
    ai("add", records=[record("lunch", "250", "inr")])

    assert rows(ask("inr"))[0][:3] == ("lunch", "250", "inr")
    sent = json.loads(ai.model.calls[-1]["messages"][-1]["content"])
    assert sent["earlier"][0]["user"] == "add 250 lunch to expenses"


@pytest.mark.parametrize("message", ["delete milk and eggs from shopping list", "delete my last expense"])
def test_a_plain_deletion_is_not_split(message):
    import tracker_parse

    assert tracker_parse.split_delete(message) == (message, "")


@pytest.mark.parametrize("message", [
    "add 600 for dinne candles and tell me how much I spent this month",
    "how much did I spend this month and also add 600 for dinne candles",
    "add 600 for dinne candles, and what is my total this month?",
])
def test_an_add_and_a_total_are_both_answered(ai, message):
    keep("80", "tea", TODAY, unit="inr")
    ai("add", records=[record("dinner candles", "600", "inr")])

    events = ask(message)

    assert rows(events)[0][:2] == ("dinner candles", "600")
    assert "80 inr" in text_of(events) and "not counted until you approve" in text_of(events)


def test_an_add_and_a_list_request_are_both_answered(ai):
    keep("80", "tea", TODAY, unit="inr")
    ai("add", records=[record("candles", "600", "inr")])

    events = ask("add 600 for candles and show my lists")

    assert card_of(events) is not None and "Expenses" in text_of(events)


def test_a_delete_an_add_and_a_total_all_happen(ai):
    keep("80", "tea", TODAY, unit="inr")
    ai("add", records=[record("candles", "600", "inr")])
    ask("add 600 for candles and tell me how much I spent this month and delete my last expense")

    events = ask("yes")

    assert card_of(events) is not None and stored() == []
    assert "No records found" in text_of(events) and "Deleted 1 record." in text_of(events)


def test_a_total_over_two_things_is_not_split():
    import tracker_parse

    message = "how much did I spend on lunch and dinner this month"
    assert tracker_parse.split_side(message) == (message, "")


def test_the_reading_model_never_puts_a_number_into_a_habit_or_reading_list():
    habits = {"id": "h1", "name": "Habits", "kind": "habit", "is_default": False, "checklist": False}
    default = {"id": "d1", "name": "Expenses", "kind": "spending", "is_default": True, "checklist": False}

    found = understand.records_from([record("coffee", "50", "rs", list="Habits")], "coffee 50 rs", [default, habits], [], TODAY, False)

    assert found["kind"] == "say" and "Habits is a habit list" in found["text"]


def test_a_measure_list_asks_for_a_unit_even_when_the_user_said_no_unit_before():
    water = {"id": "w1", "name": "Water", "kind": "total", "is_default": False, "checklist": False}
    default = {"id": "d1", "name": "Expenses", "kind": "spending", "is_default": True, "checklist": False}

    found = understand.records_from([record("water", "500", "", list="Water")], "water 500", [default, water], [], TODAY, True)

    assert found["kind"] == "say" and "unit" in found["text"].lower()
