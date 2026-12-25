"""StudyQuiz and StudyGuide over a real in-process gRPC server."""

import json

import grpc
import pytest

import chat_pb2
import study_gen
import study_guide
from test_study_generate_rpc import QUOTE, call, item, refused, world  # noqa: F401  (world is a fixture)

QUIZ = json.dumps([{
    "chunk": 1, "topic": "Plants", "question": "What does photosynthesis make?", "correct": "Sugar",
    "wrong": ["Salt", "Iron", "Sand"], "reason": "It turns light and water into sugar.", "quote": QUOTE,
}])
GUIDE = json.dumps({"title": "Photosynthesis", "points": [{"text": "Photosynthesis makes sugar.", "chunk": 2}]})


def quiz(stub, user="u1", documents=("doc1",), count=5):
    return stub.StudyQuiz(chat_pb2.StudyQuizRequest(user_id=user, document_ids=documents, count=count))


def guide(stub, user="u1", documents=("doc1",)):
    return stub.StudyGuide(chat_pb2.StudyGuideRequest(user_id=user, document_ids=documents))


def test_a_quiz_comes_back_with_its_source(world):  # noqa: F811
    world.use(QUIZ)

    [question] = call(quiz).questions

    assert question.options[question.correct] == "Sugar" and len(question.options) == 4
    assert (question.document_name, question.page, question.reason) == ("Biology.pdf", 1, "It turns light and water into sugar.")
    assert QUOTE in question.passage


def test_a_guide_comes_back_with_the_passages_its_labels_count(world):  # noqa: F811
    world.use(GUIDE)

    made = call(guide)

    assert made.guide == "### Photosynthesis\n\n- Photosynthesis makes sugar. [C1]"
    assert [(s.document_id, s.filename, s.chunk_index) for s in made.sources] == [("doc1", "Biology.pdf", 1)]
    assert list(made.document_names) == ["Biology.pdf"] and not made.partial


def test_a_guide_says_when_not_all_of_the_notes_were_read(world):  # noqa: F811
    world.use(GUIDE)
    assert call(lambda stub: guide(stub, documents=("doc1", "gone"))).partial

    world.documents["doc1"] = [item(n) for n in range(200)]
    made = call(guide)

    assert made.partial and study_gen.llm.async_client.calls <= 1 + study_guide.MAX_CALLS


@pytest.mark.parametrize("ask", [quiz, guide])
def test_failures_are_plain_errors(world, ask):  # noqa: F811
    code = lambda **more: call(lambda stub: refused(ask(stub, **more)))[0]  # noqa: E731

    assert code(user="") == code(documents=()) == code(documents=tuple("abcdef")) == grpc.StatusCode.INVALID_ARGUMENT
    assert code(user="u2") == grpc.StatusCode.NOT_FOUND
    assert study_gen.llm.async_client.calls == 0
    world.use("Sorry, no.")
    assert code() == grpc.StatusCode.FAILED_PRECONDITION
    world.use(RuntimeError("down"))
    assert code() == grpc.StatusCode.UNAVAILABLE
