"""Every citation in an answer must point at an excerpt it was written with."""

import asyncio
from types import SimpleNamespace

import pytest

import citations
import llm
import turn
from common import usage
from conftest import drain_background
from turn import Done, run_turn


@pytest.mark.parametrize("answer, expected, removed", [
    ("Five [C1]. Six [C2].", "Five [C1]. Six [C2].", 0),
    ("Five [C1]. Six [C7].", "Five [C1]. Six.", 1),
    ("Both [C1, C9] agree.", "Both [C1] agree.", 1),
    ("None [C0][C3].", "None.", 2),
    ("Odd 【C8†L1-L3】 style.", "Odd style.", 1),
    ("Good 【C2†L1-L3】 style.", "Good 【C2†L1-L3】 style.", 0),
    ("Code `x[C9]` stays [C9].", "Code `x[C9]` stays.", 1),
    ("```\n[C9]\n```\nText [C9]", "```\n[C9]\n```\nText", 1),
    ("No labels here.", "No labels here.", 0),
])
def test_labels_without_an_excerpt_are_removed(answer, expected, removed):
    assert citations.remove_unreal(answer, 2) == (expected, removed)


def hit(number):
    return {
        "id": f"c{number}", "score": 0.9,
        "payload": {"document_id": "d1", "filename": "r.pdf", "chunk_index": number, "content": "Five."},
    }


def test_the_saved_and_final_answer_has_only_real_citations(session_factory, model, indexed, retrieved, doc_search):
    doc_search.library = [{"document_id": "d1", "filename": "r.pdf"}]
    doc_search.results = [hit(0)]
    model.tokens = ["Five [C1]. ", "Six [C4]."]

    async def scenario():
        events = [event async for event in run_turn("alice", "chat-cite", "how much?")]
        await drain_background()
        return events

    done = asyncio.run(scenario())[-1]

    assert isinstance(done, Done)
    assert done.answer == "Five [C1]. Six."


def test_the_answer_call_counts_its_tokens(monkeypatch):
    usage.reset()
    spent = SimpleNamespace(prompt_tokens=11, completion_tokens=4)

    async def create(**arguments):
        async def chunks():
            yield SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content="hi"))])
            yield SimpleNamespace(choices=[], x_groq=SimpleNamespace(usage=spent))

        return chunks()

    monkeypatch.setattr(llm.async_client.chat.completions, "create", create)

    async def read():
        return [token async for token in llm.stream_response("q", [])]

    assert asyncio.run(read()) == ["hi"]
    assert usage.totals()[("answer", llm.GROQ_MODEL)] == {"calls": 1, "prompt": 11, "completion": 4}


@pytest.mark.parametrize("answer, expected", [
    ("It costs 129 (C3).", "It costs 129 [C3]."),
    ("Both (C1, C3) agree (C2).", "Both [C1, C3] agree [C2]."),
    ("Vitamin (C9) and `f(C1)` stay, and so does [C1].", "Vitamin (C9) and `f(C1)` stay, and so does [C1]."),
    ("Class C1 and (see C2) stay.", "Class C1 and (see C2) stay."),
])
def test_a_label_in_round_brackets_becomes_a_real_one(answer, expected):
    assert citations.square(answer, 3) == expected


def test_the_final_answer_has_labels_the_website_can_open(session_factory, model, indexed, retrieved, doc_search):
    doc_search.library = [{"document_id": "d1", "filename": "r.pdf"}]
    doc_search.results = [hit(0)]
    model.tokens = ["Five (C1)."]

    async def scenario():
        events = [event async for event in run_turn("alice", "chat-round", "how much?")]
        await drain_background()
        return events

    assert asyncio.run(scenario())[-1].answer == "Five [C1]."
