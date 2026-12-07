"""Workout records: sets, reps, weight and minutes, kept next to an optional amount."""

import uuid
from datetime import date
from decimal import Decimal

import grpc
import pytest
from sqlalchemy import text

import chat_pb2
import llm
import tracker_lists
import tracker_parse
import tracker_repo
import tracker_workout as workout
from database import SessionLocal
from test_fact_approval import CHAT, USER, ask, proposed, threads  # noqa: F401
from test_tracker_followup import said, want  # noqa: F401
from test_tracker_lists_service import code, named  # noqa: F401
from test_tracker_save import decide  # noqa: F401
from test_tracker_service import OTHER, call, fresh_database, item as wire  # noqa: F401
from test_tracker_turn import TODAY, card_of, tracker  # noqa: F401

DAY = date(2026, 12, 5)


# ---------- The rules ----------

def test_clean_keeps_only_valid_fields_and_tidies_them():
    assert workout.clean({"sets": 3, "reps": "10", "weight": "40.5", "weight_unit": " KG ", "minutes": 25}) == {
        "sets": 3, "reps": 10, "weight": "40.5", "weight_unit": "kg", "minutes": 25,
    }
    assert workout.clean({}) == {} and workout.clean(None) == {}
    assert workout.clean({"sets": 0, "reps": -2, "weight": "abc", "minutes": 0}) == {}


@pytest.mark.parametrize("raw", [
    {"sets": 1000}, {"reps": 10001}, {"weight": "5001"}, {"weight": "1.234"}, {"minutes": 1441}, {"sets": 2.5}, {"sets": True},
])
def test_clean_refuses_out_of_range_values(raw):
    assert workout.clean(raw) == {}


def test_a_weight_unit_needs_a_weight():
    assert workout.clean({"sets": 3, "weight_unit": "kg"}) == {"sets": 3}


def test_describe_reads_like_a_log_line():
    assert workout.describe({"sets": 3, "reps": 10, "weight": "40", "weight_unit": "kg", "minutes": 25}) == "3 x 10 at 40 kg, 25 min"
    assert workout.describe({"sets": 3}) == "3 sets"
    assert workout.describe({"reps": 12}) == "12 reps"
    assert workout.describe({"weight": "60"}) == "at 60"
    assert workout.describe({"minutes": 25}) == "25 min"
    assert workout.describe({}) == ""


def test_the_detail_is_kept_as_text_and_comes_back():
    assert workout.loads(workout.dumps({"sets": 3, "weight": "40"})) == {"sets": 3, "weight": "40"}
    assert workout.dumps({}) is None
    assert workout.loads(None) == {} and workout.loads("not json") == {}


@pytest.mark.parametrize("message", ["bench press 3x10 at 40 kg", "bench press 3 x 10 at 40kg", "bench press 3 sets of 10 at 40 kg"])
def test_grounded_accepts_what_the_user_wrote_in_the_usual_ways(message):
    raw = {"sets": "3", "reps": "10", "weight": "40", "weight_unit": "kg"}

    assert workout.grounded(raw, message) == {"sets": 3, "reps": 10, "weight": "40", "weight_unit": "kg"}


def test_grounded_drops_what_the_user_did_not_say():
    raw = {"sets": "3", "reps": "12", "weight": "45", "weight_unit": "lb", "minutes": "30"}

    assert workout.grounded(raw, "bench press 3 sets of 10 at 40 kg") == {"sets": 3}


# ---------- Storage ----------

def save(list_id, detail=None, amount="0", category="bench press", user=USER, record_id=None):
    record_id = record_id or str(uuid.uuid4())
    assert tracker_repo.save_record(user, record_id, Decimal(amount), "", category, DAY, "m", "c", list_id=list_id, detail=detail)
    return record_id


def gym():
    return tracker_lists.create_list(USER, "Gym", "workout")


def test_the_detail_round_trips_and_is_encrypted_at_rest():
    record_id = save(gym()["id"], {"sets": 3, "reps": 10, "weight": "40", "weight_unit": "kg"})

    assert tracker_repo.list_records(USER, None, None, None, 5)["items"][0]["detail"] == {
        "sets": 3, "reps": 10, "weight": "40", "weight_unit": "kg",
    }
    with SessionLocal() as db:
        raw = db.execute(text("SELECT detail FROM tracker_records WHERE id = :id"), {"id": record_id}).scalar()
    assert raw and "sets" not in raw and "40" not in raw


def test_a_record_with_no_detail_has_an_empty_one():
    save(gym()["id"], None, amount="5")

    assert tracker_repo.list_records(USER, None, None, None, 5)["items"][0]["detail"] == {}


def test_update_can_change_the_detail_and_leaves_it_alone_otherwise():
    record_id = save(gym()["id"], {"sets": 3, "reps": 10})

    tracker_repo.update_record(USER, record_id, amount=Decimal("5"))
    assert tracker_repo.list_records(USER, None, None, None, 5)["items"][0]["detail"] == {"sets": 3, "reps": 10}

    tracker_repo.update_record(USER, record_id, detail={"sets": 4})
    assert tracker_repo.list_records(USER, None, None, None, 5)["items"][0]["detail"] == {"sets": 4}


def test_a_replace_save_changes_the_detail():
    record_id = save(gym()["id"], {"sets": 3})

    tracker_repo.save_record(USER, record_id, Decimal("0"), "", "bench press", DAY, "", "", replace=True, detail={"reps": 8})

    assert tracker_repo.list_records(USER, None, None, None, 5)["items"][0]["detail"] == {"reps": 8}


# ---------- Over gRPC ----------

def workout_record(list_id, **more):
    record = wire("0", "", "bench press")
    record.list_id = list_id
    for key, value in more.items():
        setattr(record, key, value)
    return record


def test_a_workout_record_with_details_goes_over_the_wire():
    async def work(stub):
        made = await stub.CreateTrackerList(named("Gym", "workout"))
        saved = await stub.SaveRecord(workout_record(made.id, sets=3, reps=10, weight="40", weight_unit="kg", minutes=25))
        listed = await stub.ListRecords(chat_pb2.ListRecordsRequest(user_id=USER, limit=5, list_id=made.id))
        return saved, listed

    saved, listed = call(work)
    got = listed.items[0]

    assert (saved.sets, saved.reps, saved.weight, saved.weight_unit, saved.minutes) == (3, 10, "40", "kg", 25)
    assert (got.sets, got.reps, got.weight, got.weight_unit, got.minutes, got.amount) == (3, 10, "40", "kg", 25, "0")


def test_a_workout_record_needs_an_amount_or_a_detail():
    async def work(stub):
        made = await stub.CreateTrackerList(named("Gym", "workout"))

        with pytest.raises(grpc.aio.AioRpcError) as nothing:
            await stub.SaveRecord(workout_record(made.id))

        distance = wire("5", "km", "ran")
        distance.list_id = made.id
        ok = await stub.SaveRecord(distance)

        return code(nothing), ok.amount

    assert call(work) == (grpc.StatusCode.INVALID_ARGUMENT, "5")


@pytest.mark.parametrize("more", [{"sets": 1000}, {"weight": "abc"}, {"minutes": 2000}, {"reps": -1}])
def test_an_invalid_detail_is_invalid_argument(more):
    async def work(stub):
        made = await stub.CreateTrackerList(named("Gym", "workout"))

        with pytest.raises(grpc.aio.AioRpcError) as error:
            await stub.SaveRecord(workout_record(made.id, **more))

        return code(error)

    assert call(work) == grpc.StatusCode.INVALID_ARGUMENT


def test_a_spending_list_does_not_take_workout_details_and_zero_stays_invalid():
    async def work(stub):
        spend = await stub.CreateTrackerList(named("Trips", "spending"))
        record = wire("450", "inr", "taxi")
        record.list_id = spend.id
        record.sets = 3

        with pytest.raises(grpc.aio.AioRpcError) as detail:
            await stub.SaveRecord(record)

        zero = wire("0", "", "taxi")
        zero.list_id = spend.id

        with pytest.raises(grpc.aio.AioRpcError) as nothing:
            await stub.SaveRecord(zero)

        return code(detail), code(nothing)

    assert call(work) == (grpc.StatusCode.INVALID_ARGUMENT, grpc.StatusCode.INVALID_ARGUMENT)


# ---------- In chat ----------

def lift(category="bench press", amount="", unit="", **more):
    return {"amount": amount, "unit": unit, "category": category, "date_words": "", **more}


@pytest.fixture
def hints(tracker, monkeypatch):
    """The extractor with the optional arguments, and what it was given."""

    calls, reply = tracker
    seen = []

    async def extract(message, categories, last, lists=None, workout=False):
        seen.append({"message": message, "workout": workout})
        calls.append({"message": message, "categories": list(categories), "last": last})
        return reply["items"]

    monkeypatch.setattr(llm, "extract_records", extract)

    return seen


def test_a_workout_entry_in_a_workout_list_shows_its_details_on_the_card(hints, tracker):
    made = gym()
    want(tracker[1], lift(sets="3", reps="10", weight="40", weight_unit="kg"))

    card = card_of(ask("bench press 3x10 at 40 kg in gym"))

    row = card.items[0]
    assert (row["list_name"], row["category"], row["amount"], row["unit"]) == ("Gym", "bench press", "0", "")
    assert (row["sets"], row["reps"], row["weight"], row["weight_unit"], row["detail_text"]) == (3, 10, "40", "kg", "3 x 10 at 40 kg")
    assert stored_count() == 0


def stored_count():
    return tracker_repo.list_records(USER, None, None, None, 5)["total"]


def test_the_model_is_told_it_is_a_workout_list_only_then(hints, tracker):
    gym()
    tracker_lists.create_list(USER, "Groceries", "spending")
    want(tracker[1], lift(sets="3", reps="10"))
    ask("bench press 3x10 in gym")
    want(tracker[1], lift("milk", "60", "inr"))
    ask("milk 60 inr in groceries")

    assert [entry["workout"] for entry in hints] == [True, False]


def test_a_distance_and_a_time_are_kept_together(hints, tracker):
    gym()
    want(tracker[1], lift("ran", "5", "km", minutes="28"))

    row = card_of(ask("ran 5 km in 28 min in gym")).items[0]

    assert (row["amount"], row["unit"], row["minutes"], row["detail_text"]) == ("5", "km", 28, "28 min")


def test_a_number_the_model_made_up_is_dropped(hints, tracker):
    gym()
    want(tracker[1], lift(sets="3", reps="12", weight="45", weight_unit="lb"))

    row = card_of(ask("bench press 3 sets of 10 in gym")).items[0]

    assert (row["sets"], row["reps"], row["weight"], row["detail_text"]) == (3, 0, "", "3 sets")


def test_a_workout_with_no_number_at_all_asks_what_was_done(hints, tracker):
    gym()
    want(tracker[1], lift())

    events = ask("did bench press in gym")

    assert card_of(events) is None
    assert tracker_parse.question_kind(said(events)) == "detail" and "bench press" in said(events)


def test_the_answer_completes_the_workout(hints, tracker):
    gym()
    want(tracker[1], lift())
    ask("did bench press in gym")
    want(tracker[1], lift(sets="3", reps="10"))

    card = card_of(ask("3 sets of 10"))

    assert card.items[0]["detail_text"] == "3 x 10"


def test_a_money_list_ignores_workout_fields_from_the_model(hints, tracker):
    want(tracker[1], lift("milk", "60", "inr", sets="3"))

    row = card_of(ask("milk 60 inr")).items[0]

    assert row["sets"] == 0 and row["detail_text"] == ""


def test_approving_saves_the_workout_with_its_details_in_the_workout_list(hints, tracker):
    made = gym()
    want(tracker[1], lift(sets="3", reps="10", weight="40", weight_unit="kg"))
    card = card_of(ask("bench press 3x10 at 40 kg in gym"))

    result = decide(card.thread_id, [{"index": 0, "approve": True}])

    saved = tracker_repo.list_records(USER, None, None, None, 5)["items"][0]
    assert result["recorded"] == 1
    assert (saved["list_id"], saved["amount"], saved["category"]) == (made["id"], Decimal("0"), "bench press")
    assert saved["detail"] == {"sets": 3, "reps": 10, "weight": "40", "weight_unit": "kg"}


def test_looking_for_workout_lists_creates_nothing():
    assert tracker_lists.workout_names(USER) == []
    with SessionLocal() as db:
        assert db.execute(text("SELECT COUNT(*) FROM tracker_lists")).scalar() == 0

    gym()

    assert tracker_lists.workout_names(USER) == ["Gym"]
    assert tracker_lists.workout_names(OTHER) == []


def test_a_message_that_names_a_workout_list_is_a_log_even_with_no_number(hints, tracker):
    gym()
    want(tracker[1], lift())

    ask("did bench press in gym")

    assert len(tracker[0]) == 1


def test_a_plain_message_costs_no_model_call_and_makes_no_list(hints, tracker):
    ask("what is the capital of France?")
    ask("hello there")

    assert tracker[0] == []
    with SessionLocal() as db:
        assert db.execute(text("SELECT COUNT(*) FROM tracker_lists")).scalar() == 0
