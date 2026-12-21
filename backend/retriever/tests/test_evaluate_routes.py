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


def test_a_command_is_named_by_its_wording_not_by_the_models_label():
    reading = {"intent": "change", "command": "make a list called Movies"}

    assert routes.label("create a list named Movies", reading) == "new_list"


def test_a_command_with_blanks_is_chat():
    reading = {"intent": "delete", "command": "delete <list name> list"}

    assert routes.label("how do I remove a list?", reading) == "chat"


def test_a_copied_message_is_not_a_journal_ask():
    reading = {"intent": "journal_add", "journal": {"text": "I went to the gym."}}

    assert routes.label("I went to the gym", reading) == "chat"


def test_an_answer_that_is_also_fine_is_not_a_miss():
    assert routes.score([("paid 350 today", "ask_where", "add")]) == (1, [])


def test_the_traps_are_listed_as_chat():
    expected = dict(routes.SAMPLES)

    for trap in ("change my password to 12345", "I went to the gym", "how do I remove a list?"):
        assert expected[trap] == "chat"
