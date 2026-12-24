"""The study schedule is plain code: the same grades always give the same days."""

from datetime import date, timedelta

import pytest

import study_schedule as schedule
import validation

TODAY = date(2026, 12, 24)


def step(state, grade, today=TODAY):
    return schedule.next_state(state, grade, today)


def test_a_new_card_is_due_today_with_the_starting_values():
    state = schedule.first_state(TODAY)

    assert state == {"due_on": TODAY, "interval_days": 0, "ease": 250, "reps": 0, "lapses": 0}


def test_good_climbs_one_day_then_three_then_by_the_ease():
    first = step(schedule.first_state(TODAY), "good")
    second = step(first, "good")
    third = step(second, "good")

    assert (first["interval_days"], first["reps"], first["due_on"]) == (1, 1, TODAY + timedelta(days=1))
    assert (second["interval_days"], second["reps"]) == (3, 2)
    assert (third["interval_days"], third["reps"]) == (8, 3)   # round(3 * 2.5), at least 3 + 1
    assert third["ease"] == 250                                  # good does not change the ease


def test_easy_jumps_further_and_raises_the_ease():
    first = step(schedule.first_state(TODAY), "easy")
    second = step(first, "easy")
    third = step(second, "easy")

    assert (first["interval_days"], first["ease"]) == (3, 265)
    assert second["interval_days"] == 7
    assert third["interval_days"] == 25                          # round(7 * 2.80 * 1.3), using the ease before this step's rise
    assert third["ease"] == 295


def test_a_small_interval_still_grows_by_at_least_one_day_for_good_and_two_for_easy():
    state = {"due_on": TODAY, "interval_days": 10, "ease": 130, "reps": 5, "lapses": 0}

    assert step(state, "good")["interval_days"] == 13            # round(10 * 1.3) = 13, above 10 + 1
    state["interval_days"] = 2
    assert step(state, "good")["interval_days"] == 3             # round(2.6) = 3
    state["interval_days"] = 1
    assert step(state, "good")["interval_days"] == 2             # round(1.3) = 1, raised to 1 + 1
    assert step(state, "easy")["interval_days"] == 3             # round(1.69) = 2, raised to 1 + 2


def test_again_resets_to_tomorrow_lowers_the_ease_and_counts_a_lapse():
    state = {"due_on": TODAY, "interval_days": 40, "ease": 250, "reps": 6, "lapses": 1}
    after = step(state, "again")

    assert after == {"due_on": TODAY + timedelta(days=1), "interval_days": 1, "ease": 230, "reps": 0, "lapses": 2}


def test_the_ease_never_falls_below_130_or_rises_above_350():
    state = schedule.first_state(TODAY)

    for _ in range(30):
        state = step(state, "again")
    assert state["ease"] == 130

    state = {"due_on": TODAY, "interval_days": 5, "ease": 345, "reps": 4, "lapses": 0}
    assert step(state, "easy")["ease"] == 350


def test_an_interval_never_passes_a_year():
    state = {"due_on": TODAY, "interval_days": 300, "ease": 350, "reps": 9, "lapses": 0}

    assert step(state, "easy")["interval_days"] == 365
    assert step(state, "easy")["due_on"] == TODAY + timedelta(days=365)


def test_the_input_state_is_not_changed():
    state = schedule.first_state(TODAY)
    step(state, "good")

    assert state == schedule.first_state(TODAY)


def test_an_unknown_grade_is_an_error():
    with pytest.raises(ValueError):
        step(schedule.first_state(TODAY), "great")


# ---- what the service accepts ----

def test_the_day_must_be_within_one_day_of_now():
    now = date(2026, 12, 24)

    assert validation.study_today("2026-12-24", now) == now
    assert validation.study_today("2026-12-25", now) == date(2026, 12, 25)
    assert validation.study_today("2026-12-23", now) == date(2026, 12, 23)
    assert validation.study_today("2026-12-26", now) is None
    assert validation.study_today("2100-01-01", now) is None
    assert validation.study_today("2025-12-24", now) is None
    assert validation.study_today("x", now) is None
    assert validation.study_today("", now) is None


def test_only_the_three_grades_in_lower_case_are_accepted():
    assert [validation.study_grade(g) for g in ("again", "good", "easy")] == ["again", "good", "easy"]
    assert validation.study_grade("GOOD") is None
    assert validation.study_grade("") is None
    assert validation.study_grade("great") is None


def test_study_text_is_trimmed_clean_and_limited():
    assert validation.study_text("  What is 2+2?  ", 300) == "What is 2+2?"
    assert validation.study_text("a\u200bb", 10) == "ab"              # a hidden character is removed
    assert validation.study_text("   ", 300) is None
    assert validation.study_text("", 300) is None
    assert validation.study_text("x" * 301, 300) is None
    assert validation.study_text("x" * 300, 300) == "x" * 300
