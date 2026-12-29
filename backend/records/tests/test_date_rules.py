"""Month ends, leap years, summer time and time zones."""

from datetime import date, datetime, time

import pytest

import date_rules as rules

NEW_YORK, KATHMANDU = rules.zone("America/New_York"), rules.zone("Asia/Kathmandu")


def test_the_31st_is_the_last_day_of_a_short_month_and_the_31st_again_after_it():
    day, found = date(2027, 1, 31), []

    for _ in range(5):
        found.append(day.isoformat())
        day = rules.next_day("monthly", date(2027, 1, 31), date.fromordinal(day.toordinal() + 1))

    assert found == ["2027-01-31", "2027-02-28", "2027-03-31", "2027-04-30", "2027-05-31"]
    assert rules.next_day("monthly", date(2027, 1, 31), date(2028, 2, 1)) == date(2028, 2, 29)
    assert rules.next_day("monthly", date(2026, 12, 15), date(2026, 12, 16)) == date(2027, 1, 15)


def test_the_other_rules():
    start = date(2026, 12, 28)

    assert rules.next_day("weekly", start, date(2026, 12, 29)) == date(2027, 1, 4)
    assert rules.next_day("weekly", start, date(2027, 1, 4)) == date(2027, 1, 4)
    assert rules.next_day("daily", start, date(2027, 3, 1)) == date(2027, 3, 1)
    assert rules.next_day("none", start, date(2026, 12, 29)) is None
    assert all(rules.next_day(repeat, start, date(2026, 1, 1)) == start for repeat in rules.REPEATS)

    with pytest.raises(ValueError):
        rules.next_day("yearly", start, start)


def test_nine_oclock_stays_nine_oclock_when_summer_time_begins():
    before = rules.next_moment("daily", date(2027, 3, 13), time(9), NEW_YORK, datetime(2027, 3, 13))
    after = rules.next_moment("daily", date(2027, 3, 13), time(9), NEW_YORK, before)

    assert (before, after) == (datetime(2027, 3, 13, 14), datetime(2027, 3, 14, 13))


def test_a_skipped_time_moves_forward_and_a_repeated_one_is_the_first():
    assert rules.moment(date(2027, 3, 14), time(2, 30), NEW_YORK) == datetime(2027, 3, 14, 7, 30)  # 3:30 there
    assert rules.moment(date(2027, 11, 7), time(1, 30), NEW_YORK) == datetime(2027, 11, 7, 5, 30)


def test_a_day_that_is_not_the_day_in_utc():
    # 1:00 on the 29th in Kathmandu (+5:45) is still the 28th in UTC
    assert rules.next_moment("none", date(2026, 12, 29), time(1), KATHMANDU, datetime(2026, 12, 28, 12)) == datetime(2026, 12, 28, 19, 15)
    assert rules.next_moment("none", date(2026, 12, 28), time(1), KATHMANDU, datetime(2026, 12, 28, 12)) is None


@pytest.mark.parametrize("name", ["", "Nowhere/City", "../../etc/passwd", "/etc", "A" * 200, "Asia/", None])
def test_what_is_no_zone(name):
    assert rules.zone(name) is None


@pytest.mark.parametrize("text", ["", "9:00", "24:00", "12:60", "12:00:00", "noon", "１２:00", "1\u0967:00"])
def test_what_is_no_time(text):
    assert rules.clock(text) is None
