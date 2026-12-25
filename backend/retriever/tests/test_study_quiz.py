"""The quiz: what the model writes is kept only when the passage supports it, and code sets the order."""

import asyncio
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
    {"question": "What is on this line of page 3?"},
    {"question": "What mistake does the passage correct?"},               # the student does not see a passage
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


def test_questions_are_spread_over_the_passages_before_one_gives_a_second():
    other = {"id": "p2", "payload": {**GROUP[0]["payload"], "chunk_index": 1}}
    raw = json.dumps([one(question=q, chunk=c) for q, c in [("A?", 1), ("B?", 1), ("C?", 1), ("D?", 2)]])

    assert [q["question"] for q in study_quiz.parse_questions(raw, GROUP + [other])] == ["A?", "D?", "B?", "C?"]


def test_a_quiz_asks_for_spare_questions_and_gives_no_more_than_wanted(monkeypatch):
    monkeypatch.setattr(study_gen.doc_retrieval, "read_document_chunks", lambda *a, **k: [
        {"document_id": "d1", "items": [{**GROUP[0], "payload": {**GROUP[0]["payload"], "content": TEXT * 3}}], "total_chunks": 1, "complete": True}])
    orders = []

    async def ask_all(asked, system, step, temperature):
        orders.extend(order for _group, order in asked)
        return [json.dumps([one(question=f"Why does thing{n} need light{n}?") for n in range(20)]) for _ in asked]

    monkeypatch.setattr(study_gen, "ask_all", ask_all)

    assert len(asyncio.run(study_quiz.make("u", ["d1"], 10))) == 10
    assert orders == ["Write 14 questions."]


def test_a_quiz_does_not_ask_what_is_in_a_picture():
    assert parse(one(question="What does this diagram show?")) == []

    picture = {**GROUP[0], "payload": {**GROUP[0]["payload"], "chunk_type": "image_caption"}}
    raw = json.dumps([one(question="How many leaves are there?"), one()])
    assert [q["question"] for q in study_quiz.parse_questions(raw, [picture, *GROUP[1:]])] == [one()["question"]]
