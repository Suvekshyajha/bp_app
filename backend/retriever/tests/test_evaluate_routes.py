"""The routing evaluation's sample set and scoring (no model is called)."""

import evaluate_routes as routes
import understand

INTENTS = set(understand.COMMANDS) | {"add", "journal_add", "journal_change", "journal_question", "upload", "ask_where", "chat"}


def test_every_sample_has_a_known_intent():
    assert {expected for _, expected in routes.SAMPLES} <= INTENTS


def test_no_message_is_listed_twice():
    messages = [message for message, _ in routes.SAMPLES]

    assert len(messages) == len(set(messages))


def test_the_samples_cover_every_intent():
    assert {expected for _, expected in routes.SAMPLES} == INTENTS


def test_score_counts_a_missing_reading_as_a_miss():
    rows = [("m", "chat", None), ("n", "add", "add")]

    assert routes.score(rows) == (1, [("m", "chat", None)])


def test_the_traps_are_listed_as_chat():
    expected = dict(routes.SAMPLES)

    for trap in ("my budget is too high, I spent 300 on lunch", "change my password to 12345", "I went to the gym"):
        assert expected[trap] == "chat"
