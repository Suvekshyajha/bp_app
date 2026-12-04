"""Date words from a chat message become a calendar day by code, never by
the model. Anything unclear gives None, so the user picks the day."""

from datetime import date, datetime, timezone

import pytest

from journal_dates import local_today, resolve

FRIDAY = date(2026, 12, 4)


@pytest.mark.parametrize("words,expected", [
    ("", FRIDAY),
    ("today", FRIDAY),
    ("this morning", FRIDAY),
    ("tonight", FRIDAY),
    ("yesterday", date(2026, 12, 3)),
    ("last night", date(2026, 12, 3)),
    ("Yesterday evening", date(2026, 12, 3)),
    ("the day before yesterday", date(2026, 12, 2)),
    ("3 days ago", date(2026, 12, 1)),
    ("two days ago", date(2026, 12, 2)),
    ("on Monday", date(2026, 11, 30)),
    ("last Friday", date(2026, 11, 27)),
    ("friday", FRIDAY),
    ("on Saturday", date(2026, 11, 28)),
    ("2026-11-20", date(2026, 11, 20)),
    ("November 20", date(2026, 11, 20)),
    ("20th Nov", date(2026, 11, 20)),
    ("December 25", date(2025, 12, 25)),  # never in the future: last year's
])
def test_date_words_become_one_calendar_day(words, expected):
    assert resolve(words, FRIDAY) == expected


@pytest.mark.parametrize("words", [
    "recently", "last week", "last month", "a while ago", "someday",
    "tomorrow", "2027-01-01", "2010-01-01", "Feb 30", "Feb 29", "400 days ago",
])
def test_vague_future_or_too_old_gives_none(words):
    assert resolve(words, FRIDAY) is None


def test_a_year_start_looks_back_into_last_year():
    assert resolve("yesterday", date(2027, 1, 1)) == date(2026, 12, 31)
    assert resolve("last Thursday", date(2027, 1, 1)) == date(2026, 12, 31)


def test_today_follows_the_users_time_zone():
    late_utc = datetime(2026, 12, 3, 20, 0, tzinfo=timezone.utc)  # 01:45 next day in Nepal

    assert local_today("Asia/Kathmandu", late_utc) == date(2026, 12, 4)
    assert local_today("America/New_York", late_utc) == date(2026, 12, 3)


@pytest.mark.parametrize("zone", ["", "Not/AZone", "../etc/passwd", "x" * 100])
def test_an_unknown_zone_falls_back_to_utc(zone):
    moment = datetime(2026, 12, 3, 23, 30, tzinfo=timezone.utc)

    assert local_today(zone, moment) == date(2026, 12, 3)
