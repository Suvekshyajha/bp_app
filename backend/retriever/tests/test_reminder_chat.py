"""Reading a reminder typed in chat, by code."""

from datetime import datetime, timezone

import pytest

import reminder_chat as chat

NOW = datetime(2026, 12, 28, 8, 15, tzinfo=timezone.utc)  # Monday 14:00 in Kathmandu
ZONE = "Asia/Kathmandu"


def read(message, *before, zone=ZONE, now=NOW):
    history = [{"role": "user" if i % 2 == 0 else "assistant", "content": text} for i, text in enumerate(before)]
    return chat.read(message, history, zone, now)


def card(message, *before, **more):
    found = read(message, *before, **more)["change"]
    return found["text"], found["date"], found["time"], found["repeat"]


@pytest.mark.parametrize("message, expected", [
    ("remind me to call the bank tomorrow at 5pm", ("Call the bank", "2026-12-29", "17:00", "none")),
    ("Remind me tomorrow at 5 p.m. to call the bank.", ("Call the bank", "2026-12-29", "17:00", "none")),
    ("please remind me at 17:30 to leave", ("Leave", "2026-12-28", "17:30", "none")),
    ("can you remind me to stretch at 9:15 am?", ("Stretch", "2026-12-29", "09:15", "none")),
    ("remind me to pay rent on 5 January at 10am", ("Pay rent", "2027-01-05", "10:00", "none")),
    ("remind me to pay rent on Jan 5th, 2028 at noon", ("Pay rent", "2028-01-05", "12:00", "none")),
    ("remind me on friday at 8 in the morning to water the plants", ("Water the plants", "2027-01-01", "08:00", "none")),
    ("remind me to call mum tonight at 8", ("Call mum", "2026-12-28", "20:00", "none")),
    ("remind me to call mum this evening at 7:30", ("Call mum", "2026-12-28", "19:30", "none")),
    ("remind me in 20 minutes to check the oven", ("Check the oven", "2026-12-28", "14:20", "none")),
    ("remind me to check the oven in half an hour", ("Check the oven", "2026-12-28", "14:30", "none")),
    ("remind me to renew it in 2 weeks at 9am", ("Renew it", "2027-01-11", "09:00", "none")),
    ("remind me about the meeting day after tomorrow at 11 am", ("The meeting", "2026-12-30", "11:00", "none")),
    ("set a reminder for the dentist on the 3rd at 15:00", ("The dentist", "2027-01-03", "15:00", "none")),
    # repeats
    ("remind me to take my medicine every day at 8am", ("Take my medicine", "2026-12-29", "08:00", "daily")),
    ("remind me every morning at 8 to stretch", ("Stretch", "2026-12-29", "08:00", "daily")),
    ("remind me every monday at 9am to send the report", ("Send the report", "2026-12-28", "09:00", "weekly")),
    ("remind me to pay rent every month on the 31st at 10am", ("Pay rent", "2026-12-31", "10:00", "monthly")),
    ("set a daily reminder to drink water at 3pm", ("Drink water", "2026-12-28", "15:00", "daily")),
    # what it is about keeps its own days and numbers
    ("remind me to read Monday's report tomorrow at 4pm", ("Read Monday's report", "2026-12-29", "16:00", "none")),
    ("remind me to buy 12 eggs tomorrow at 4pm", ("Buy 12 eggs", "2026-12-29", "16:00", "none")),
    ("remind me to pay the bill of 5 January tomorrow at 9am", ("Pay the bill of 5 January", "2026-12-29", "09:00", "none")),
    ("remind me to buy a daily planner tomorrow at 5pm", ("Buy a daily planner", "2026-12-29", "17:00", "none")),
    ("remind me to cancel my monthly subscription tomorrow at 9am", ("Cancel my monthly subscription", "2026-12-29", "09:00", "none")),
    ("remind me to do my weekly review on Friday at 5pm", ("Do my weekly review", "2027-01-01", "17:00", "none")),
    ("remind me to march 5 km at 6pm", ("March 5 km", "2026-12-28", "18:00", "none")),
    ("remind me daily at 3pm to drink water", ("Drink water", "2026-12-28", "15:00", "daily")),
    ("remind me on mondays at 6pm to go to the gym", ("Go to the gym", "2026-12-28", "18:00", "weekly")),
    # how people say a time
    ("remind me to lock up tonight at 12", ("Lock up", "2026-12-29", "00:00", "none")),
    ("remind me to lock up tonight at midnight", ("Lock up", "2026-12-29", "00:00", "none")),
    ("remind me to lock up friday night at 12", ("Lock up", "2027-01-02", "00:00", "none")),
    ("remind me to leave tomorrow at half past 5 pm", ("Leave", "2026-12-29", "17:30", "none")),
    ("remind me to leave tomorrow at quarter to six pm", ("Leave", "2026-12-29", "17:45", "none")),
    ("remind me to check the oven in 1 hour and 30 minutes", ("Check the oven", "2026-12-28", "15:30", "none")),
    ("remind me to check the oven in an hour and a half", ("Check the oven", "2026-12-28", "15:30", "none")),
    ("remind me to call mum sat at 9am", ("Call mum", "2027-01-02", "09:00", "none")),
    ("remind me to call mum tmrw at 9am", ("Call mum", "2026-12-29", "09:00", "none")),
    # a weekday whose time has gone by today is the next one
    ("remind me on monday at 9am to start", ("Start", "2027-01-04", "09:00", "none")),
])
def test_what_is_read(message, expected):
    assert card(message) == expected


@pytest.mark.parametrize("message, question", [
    ("remind me to call the bank", chat.WHEN),
    ("remind me to call the bank tomorrow", chat.WHAT_TIME),
    ("remind me to take my medicine every day", chat.WHAT_TIME),
    ("remind me to call the bank tomorrow at 5", chat.MORNING_OR_EVENING),
    ("remind me to call the bank on 30 February at 5pm", chat.WHICH_DAY),
    ("remind me to call the bank on 5/1 at 5pm", chat.WHICH_DAY),
    ("remind me to call the bank today at 9am", chat.PASSED),
    ("remind me to call the bank on 2026-12-01 at 9am", chat.PASSED),
    ("remind me to call the bank on 5 January 2099 at 9am", chat.WHICH_DAY),
    ("remind me to call the bank tomorrow at 25:70", chat.WHAT_TIME),
    ("remind me to pay rent next month at 9am", chat.WHICH_DAY),
    ("remind me to pay rent in 2 months at 9am", chat.WHICH_DAY),
    ("remind me 10 minutes before my 5pm meeting", chat.WHEN),
    ("remind me to pack 2 days before 5 January at 9am", chat.WHEN),
    ("remind me every weekday at 9am to stand up", chat.LIMITS),
    ("remind me every 2 days at 9am to water the plants", chat.LIMITS),
    ("remind me every other day at 9am to water the plants", chat.LIMITS),
    ("remind me every 1st of the month at 9 am to pay rent", chat.LIMITS),
    ("remind me every monday and wednesday at 6pm to go to the gym", chat.LIMITS),
    ("remind me every day at 9am and 9pm to take pills", chat.LIMITS),
    ("remind me every day at 9am until friday to take pills", chat.LIMITS),
    ("remind me tomorrow at 5pm", chat.HOW),
    ("set a reminder", chat.HOW),
    ("show my reminders", chat.WHERE),
    ("cancel the reminder about the bank", chat.WHERE),
])
def test_what_is_missing_is_asked_never_guessed(message, question):
    assert read(message) == {"say": question}


@pytest.mark.parametrize("message", [
    "remind me what I said about tea", "can you remind me how to cook rice", "remind me of what we decided",
    "remind me about our project", "remind me again", "don't remind me", "I hate when people remind me to call tomorrow at 5pm",
    "write an email to remind my team about tomorrow at 5pm", "how do reminders work in React?", "remind me the capital of France",
    "remind me the name of that book", "remind me my wifi password", "remind me please what is my budget",
    "remind me, did I pay the rent on Monday?", "can you create a reminder email for my team",
    "create reminder email to customers about invoice due 5 January at 5 pm", "add a reminder app to my wishlist", "the reminder list is long", "",
])
def test_ordinary_chat_stays_ordinary_chat(message):
    assert read(message) is None


def test_answers_complete_it():
    first = "remind me to call the bank"

    assert card("tomorrow at 5pm", first, chat.WHEN) == ("Call the bank", "2026-12-29", "17:00", "none")
    assert read("tomorrow", first, chat.WHEN) == {"say": chat.WHAT_TIME}
    assert read("at 5", first, chat.WHEN, "tomorrow", chat.WHAT_TIME) == {"say": chat.MORNING_OR_EVENING}
    assert card("pm", first, chat.WHEN, "tomorrow", chat.WHAT_TIME, "at 5", chat.MORNING_OR_EVENING) == (
        "Call the bank", "2026-12-29", "17:00", "none")
    assert card("5 January", first + " on 30 February at 5pm", chat.WHICH_DAY)[1:3] == ("2027-01-05", "17:00")
    assert card("tomorrow at 10am", first + " today at 9am", chat.PASSED)[1:3] == ("2026-12-29", "10:00")
    assert card("17", first + " tomorrow", chat.WHAT_TIME)[1:3] == ("2026-12-29", "17:00")
    assert read("5", first + " tomorrow", chat.WHAT_TIME) == {"say": chat.MORNING_OR_EVENING}


def test_answers_in_the_ways_people_give_them():
    first = "remind me to call the bank tomorrow"

    assert read("next week", "remind me to call the bank", chat.WHEN) == {"say": chat.WHICH_DAY}
    assert card("how about friday at 3pm?", "remind me to call the bank", chat.WHEN)[1:3] == ("2027-01-01", "15:00")

    assert card("9 in the morning", first, chat.WHAT_TIME)[1:3] == ("2026-12-29", "09:00")
    assert card("make it 5 pm please", first, chat.WHAT_TIME)[1:3] == ("2026-12-29", "17:00")
    assert card("night", first + " at 12", chat.MORNING_OR_EVENING)[1:3] == ("2026-12-30", "00:00")
    assert card("today at 4:50 pm", "remind me 10 minutes before my 5pm meeting", chat.WHEN)[1:3] == ("2026-12-28", "16:50")
    assert card("tomorrow at 5pm to call the bank", "remind me to call the bank", chat.WHEN)[1:3] == ("2026-12-29", "17:00")


@pytest.mark.parametrize("message", [
    "I spent 300 on lunch today", "I paid 500 for lunch at 1 pm", "what is the capital of France today?", "add milk to groceries tomorrow",
])
def test_an_expense_or_a_question_is_no_answer_though_it_holds_a_time(message):
    assert read(message, "remind me to call mom", chat.WHEN) is None


def test_an_answer_about_something_else_goes_back_to_the_chat():
    assert read("what is the capital of Nepal?", "remind me to call", chat.WHEN) is None
    assert read("no", "remind me to call", chat.WHEN) == {"say": chat.CANCELLED}
    assert read("tomorrow at 5pm", "hello", "Hi, how are you?") is None


def test_the_day_is_the_one_where_the_user_is():
    late = datetime(2026, 12, 28, 20, 0, tzinfo=timezone.utc)  # already Tuesday 01:45 in Kathmandu

    assert card("remind me to go tomorrow at 9am", now=late)[1] == "2026-12-30"
    assert card("remind me to go tomorrow at 9am", now=late, zone="America/New_York")[1] == "2026-12-29"
    assert read("remind me to go tomorrow at 9am", zone="")["change"]["zone"] == "UTC"


def test_a_long_or_odd_message_is_read_quickly():
    import time

    start = time.perf_counter()
    for text in ("remind me " + " " * 280 + "x", "remind me to " + "at 5 " * 55, "please " * 40 + "remind me", "in a " * 60):
        read(text)
    assert time.perf_counter() - start < 1
    assert read("remind me to " + "x" * 400) is None
