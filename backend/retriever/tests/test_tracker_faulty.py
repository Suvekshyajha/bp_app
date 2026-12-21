"""Confusing messages must never save or overwrite the wrong thing."""

import uuid
from datetime import date, timedelta
from types import SimpleNamespace

import pytest

import journal_repo
import journal_update
import llm
import tracker_browse
import tracker_lists
import tracker_newlist as newlist
from turn import answer as answering
from test_fact_approval import CHAT, USER, ask, proposed, threads  # noqa: F401
from test_tracker_turn import TODAY, card_of, done_of, tracker  # noqa: F401  (TODAY: the day the fixture gives the app)


@pytest.fixture
def setup(tracker, monkeypatch):  # noqa: F811
    async def extract(message, categories, last, **extra):
        return []

    async def create(**request):
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="CHANGED"))], usage=None)

    monkeypatch.setattr(llm, "extract_records", extract)
    monkeypatch.setattr(llm, "async_client", SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create))))
    tracker_lists.create_list(USER, "Groceries", "spending", True)

    for days, text in ((5, "Dentist visit."), (0, "Meeting at 12:45 PM.")):
        journal_repo.save_from_chat(USER, str(uuid.uuid4()), "t", text, TODAY - timedelta(days=days), f"m{days}", "other")


def names():
    return [x["name"] for x in tracker_lists.all_lists(USER)]


@pytest.mark.parametrize("answer", ["never mind", "thanks", "delete it", "ok thanks", "stop", "nothing", "show it", "hello"])
def test_chatter_after_the_item_question_is_not_an_item(setup, answer):
    ask("add an item to the groceries list")

    assert card_of(ask(answer)) is None


@pytest.mark.parametrize("answer", ["thanks", "ok", "hello", "delete it", "yes"])
def test_chatter_is_not_a_list_name(setup, answer):
    ask("add a new list")
    ask(answer)

    assert names() == ["Expenses", "Groceries"]


def test_the_named_day_picks_that_entry(setup):
    day = TODAY - timedelta(days=5)

    card = card_of(ask(f"update my journal entry for {day.day} {day:%B}: dentist moved"))

    assert card.items[0]["previous"] == "Dentist visit."


def test_a_named_day_in_an_earlier_month_picks_that_entry(setup):
    day = TODAY - timedelta(days=40)
    journal_repo.save_from_chat(USER, str(uuid.uuid4()), "t", "Hiking trip.", day, "m40", "other")

    card = card_of(ask(f"update my journal entry for {day.day} {day:%B}: it rained"))

    assert card.items[0]["previous"] == "Hiking trip."


@pytest.mark.parametrize("when", ["2 January 2020", "last year"])
def test_a_day_with_no_entry_or_unreadable_changes_nothing(setup, when):
    events = ask(f"update my journal entry for {when}: it rained")

    assert card_of(events) is None and "journal" in done_of(events).answer.lower()


@pytest.mark.parametrize("message", ["update my journal", "update my journal entry: ", "can you edit my diary entry"])
def test_with_nothing_to_change_it_asks(setup, message):
    events = ask(message)

    assert card_of(events) is None and done_of(events).answer == journal_update.WHAT


@pytest.mark.parametrize("message", ["change the alarm app time to 6 am", "change my phone call settings time to 6 am"])
def test_an_unrelated_time_change_is_ordinary_chat(setup, message):
    assert not journal_update.asks_to_change(message)


@pytest.mark.parametrize("message", ["how much is in groceries", "how much is in my groceries list", "total of my groceries list"])
def test_how_much_is_in_a_list(setup, message):
    assert "Groceries" in done_of(ask(message)).answer


def test_a_list_is_renamed_from_chat_and_a_journal_points_to_the_page(setup):
    assert done_of(ask("rename groceries list to food")).answer == 'Done. "Groceries" is now called "food".'
    assert names() == ["Expenses", "food"]
    assert "Journal page" in done_of(ask("rename my journal to notes")).answer


@pytest.mark.parametrize("message", ["delete that from your memory", "remove the background from my photo", "clear my doubts"])
def test_other_delete_talk_is_ordinary_chat(setup, message):
    assert done_of(ask(message)).answer == "ok"


@pytest.mark.parametrize("answer, item", [
    ("no sugar biscuits", "no sugar biscuits"), ("can of beans", "can of beans"), ("please milk", "milk"),
    ("i want milk", "milk"), ("also add eggs please", "eggs"),
])
def test_items_that_start_like_talk_are_still_items(setup, answer, item):
    ask("add an item to the groceries list")

    assert [i["category"] for i in card_of(ask(answer)).items] == [item]


@pytest.mark.parametrize("when", ["last week", "this month", "last year", "the 3rd"])
def test_a_period_with_several_entries_asks_which_day(setup, when):
    for n in range(1, 60):
        journal_repo.save_from_chat(USER, str(uuid.uuid4()), "t", f"day {n}", TODAY - timedelta(days=n * 7), f"w{n}", "other")

    events = ask(f"update my journal entry from {when}: it rained")

    if when == "the 3rd":  # one day: that entry, or none
        assert card_of(events) is None or card_of(events).items[0]["date"].endswith("-03")
    elif card_of(events) is None:
        assert "Which day" in done_of(events).answer


def test_a_period_with_one_entry_changes_that_one(setup):
    journal_repo.save_from_chat(USER, str(uuid.uuid4()), "t", "Trip.", date(TODAY.year - 1, 6, 15), "y", "other")

    card = card_of(ask("update my journal entry from last year: it rained"))

    assert card.items[0]["previous"] == "Trip."


def test_a_full_date_with_a_year_is_read(setup):
    journal_repo.save_from_chat(USER, str(uuid.uuid4()), "t", "Old trip.", date(2025, 1, 2), "z", "other")

    card = card_of(ask("update my journal entry for 2 January 2025: it rained"))

    assert card.items[0]["previous"] == "Old trip."


@pytest.mark.parametrize("message", [
    "add balloons to party", "add balloons to my party checklist", "add balloons to the party check list",
    "add balloons in party please", "can yo add balloons to party list",
])
def test_adding_without_ending_in_the_word_list(setup, message):
    tracker_lists.create_list(USER, "Party", "spending", True)

    card = card_of(ask(message))

    assert card and [i["category"] for i in card.items] == ["balloons"]


@pytest.mark.parametrize("message", ["add some spice to my life", "add an item to my cart"])
def test_adding_to_something_that_is_no_list_is_ordinary_chat(setup, message):
    assert done_of(ask(message)).answer == "ok"


@pytest.mark.parametrize("message", [
    "Put plates and cups in Party", "put plates and cups on my party list", "include plates and cups in party",
])
def test_other_verbs_for_adding(setup, message):
    tracker_lists.create_list(USER, "Party", "spending", True)

    card = card_of(ask(message))

    assert card and sorted(i["category"] for i in card.items) == ["cups", "plates"]


@pytest.mark.parametrize("claim", [
    "I’ll add “plates” to your Party checklist. A confirmation card will appear now.",
    "I've added balloons to your Party list.",
    "I have updated your journal entry.",
    "I deleted the milk record from your tracker.",
    "A confirmation box should appear shortly for you to approve.",
])
def test_a_false_claim_is_corrected(claim):
    assert answering.false_claim(claim)


@pytest.mark.parametrize("answer", [
    "You can add items to your list on the Tracker page.", "I can't add that from here.",
    "Add the card to your wallet and a box will arrive.", "Here is a packing list: plates, cups.",
])
def test_honest_answers_get_no_note(answer):
    assert not answering.false_claim(answer)


@pytest.mark.parametrize("message, wanted", [
    ("Add a can of beans to Party", ["can of beans"]),
    ("add a bottle of olive oil to party", ["bottle of olive oil"]),
    ("add some paper plates and a big pack of red cups to party", ["big pack of red cups", "paper plates"]),
])
def test_longer_item_names(setup, message, wanted):
    tracker_lists.create_list(USER, "Party", "spending", True)

    card = card_of(ask(message))

    assert card and sorted(i["category"] for i in card.items) == wanted


@pytest.mark.parametrize("message", [
    "create a list called Party with elements milk and eggs.", "make a checklist called Party with milk, eggs",
    "create a list named Party with the items: milk and eggs", "make a list called Party and add milk and eggs",
    "create a list called Party containing milk and eggs",
])
def test_a_list_made_with_its_items(setup, message):
    card = card_of(ask(message))

    assert "Party" in names()
    assert card and sorted(i["category"] for i in card.items) == ["eggs", "milk"]


def test_a_name_that_merely_has_with_in_it_is_kept(setup):
    ask("make a checklist called Trip with friends")

    assert "Trip with friends" in names()


def test_items_for_a_list_that_exists_are_not_added_silently(setup):
    events = ask("create a list called Groceries with items milk and eggs")

    assert card_of(events) is None and "already have" in done_of(events).answer
