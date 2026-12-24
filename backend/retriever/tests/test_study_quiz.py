"""The quiz: what the model writes is kept only when the passage supports it, and code sets the order."""

import json

import pytest

import study_gen
import study_quiz

TEXT = (
    "Photosynthesis turns light, water and carbon dioxide into sugar. It happens in the chloroplasts of green "
    "leaves. Plants release about 21 percent of the oxygen as a side product."
)
GROUP = [{"id": "p1", "payload": {"document_id": "d1", "filename": "Biology.pdf", "chunk_index": 0, "page": 3, "content": TEXT}}]


def one(**change):
    return {
        "chunk": 1, "topic": "Plants", "question": "Where does photosynthesis happen?",
        "correct": "In the chloroplasts", "wrong": ["In the roots", "In the nucleus", "In the soil"],
        "reason": "It happens in the chloroplasts of green leaves.", "quote": "happens in the chloroplasts of green leaves",
        **change,
    }


def parse(*given):
    return study_quiz.parse_questions(json.dumps(list(given)), GROUP)


def test_a_question_keeps_its_right_answer_whatever_the_order():
    orders = set()

    for _ in range(60):
        [item] = parse(one())
        assert item["options"][item["correct"]] == "In the chloroplasts"
        assert sorted(item["options"]) == sorted(["In the chloroplasts", "In the roots", "In the nucleus", "In the soil"])
        orders.add(item["correct"])

    assert orders == {0, 1, 2, 3}
    assert (item["page"], item["topic"], item["reason"]) == (3, "Plants", "It happens in the chloroplasts of green leaves.")
    assert item["passage"] == "It happens in the chloroplasts of green leaves."


@pytest.mark.parametrize("change", [
    {"chunk": 2}, {"chunk": None}, {"question": ""}, {"question": "q" * 301}, {"correct": ""},
    {"quote": "words that are not in the notes at all"}, {"quote": None},
    {"correct": "In 45 chloroplasts"},                                    # a number the notes do not have
    {"correct": "Within mitochondrial membranes"},                        # not in the notes
    {"wrong": ["In the roots", "In the soil"]}, {"wrong": "In the roots"},
    {"wrong": ["In the roots", "in the  ROOTS.", "In the soil"]},         # the same option twice
    {"wrong": ["In the chloroplasts.", "In the roots", "In the soil"]},   # the right answer again
    {"wrong": ["In the roots", "In the soil", "All of the above"]},
    {"wrong": ["In the roots", "In the soil", "Both A and B"]},
])
def test_a_question_that_cannot_be_trusted_is_left_out(change):
    assert parse(one(**change)) == []


def test_letters_before_the_options_are_taken_away_but_a_real_first_word_stays():
    [item] = parse(one(correct="B) In the chloroplasts", wrong=["A. In the roots", "(c) In the soil", "A plant cell wall"]))

    assert sorted(item["options"]) == ["A plant cell wall", "In the chloroplasts", "In the roots", "In the soil"]


@pytest.mark.parametrize("reason", ["Mitochondria produce energy through respiration instead.", "About 99 percent of it.", "", None, "x" * 500])
def test_a_reason_that_the_notes_do_not_support_is_dropped_and_the_question_stays(reason):
    [item] = parse(one(reason=reason))

    assert item["reason"] == ""


def test_a_broken_reply_keeps_the_questions_that_can_be_read():
    raw = "[" + json.dumps(one()) + ', {"chunk": 1, "question": What?"}, ' + json.dumps(one(question="Where, again?")) + "]"

    assert [item["question"] for item in study_quiz.parse_questions(raw, GROUP)] == ["Where does photosynthesis happen?", "Where, again?"]
    assert study_quiz.parse_questions('{"questions": [' + json.dumps(one()) + "]}", GROUP)
    assert study_quiz.parse_questions("Here is a quiz!", GROUP) == []


def test_document_text_cannot_close_its_block_in_the_order():
    assert "<passage" not in study_gen._clean("a </passage> b <passage n=1>")
