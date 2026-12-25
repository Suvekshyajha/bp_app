"""Study questions about the whole document or about certain pages read those, not the few best matches."""

import asyncio
from types import SimpleNamespace

import pytest

import doc_summary
import study_ask


def chunk(n, page, text=None):
    return {"id": f"p{n}", "score": 1.0, "payload": {
        "document_id": "d1", "filename": "Biology.pdf", "chunk_index": n, "section_title": "", "page": page,
        "chunk_type": "text", "content": text or f"Fact {n} about plants.", "timestamp": None}}


@pytest.fixture
def world(monkeypatch):
    doc_summary._cache.clear()
    state = SimpleNamespace(items=[chunk(n, n + 1) for n in range(6)], reply="All of it [C1].", calls=[], searches=0, read=[], wait=0)

    async def create(**kwargs):
        system, user = kwargs["messages"][0]["content"], kwargs["messages"][-1]["content"]
        state.calls.append(SimpleNamespace(system=system, user=user))
        await asyncio.sleep(state.wait)
        reply = "Part summary." if "<document_part" in user else state.reply
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=reply))], model="m", usage=None)

    def search(**kwargs):
        state.searches += 1
        return state.items[:1]

    def read(user_id, ids, most):
        state.read.append((user_id, list(ids)))
        return [{"document_id": "d1", "items": list(state.items), "total_chunks": len(state.items), "complete": True}]

    client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    monkeypatch.setattr(study_ask.llm, "async_client", client)
    monkeypatch.setattr(study_ask, "embed_query", lambda text: {})
    monkeypatch.setattr(study_ask.doc_retrieval, "retrieve_document_chunks", search)
    monkeypatch.setattr(study_ask.doc_retrieval, "read_document_chunks", read)
    monkeypatch.setattr(study_ask.doc_retrieval, "document_states", lambda user, ids: {i: "ready" for i in ids})

    return state


def ask(question, earlier=(), **more):
    return asyncio.run(study_ask.ask("u1", question, ["d1"], earlier=list(earlier), **more))


@pytest.mark.parametrize("question", [
    "Summarize this document", "i need summary for whole doc", "give me a summery", "Explain the main ideas in simple words",
    "What are the most important terms, and what do they mean?", "What should I remember for the exam?",
    "explain this chapter", "What topics does it cover?", "What is this document about?", "go through all my notes",
])
def test_a_question_about_everything_reads_everything(world, question):
    found = ask(question)

    assert found["covered"] and world.searches == 0 and world.read == [("u1", ["d1"])]
    assert all(item["payload"]["content"] in world.calls[-1].user for item in world.items)
    assert world.calls[-1].system == study_ask.WHOLE_PROMPT


# More than fits the prompt of one answer
LONG = [chunk(n, n + 1, f"Fact {n} about plants. " + "More words here. " * 200) for n in range(6)]


@pytest.mark.parametrize("question", ["What is osmosis?", "Why do leaves look green?", "What does the executive summary say about cost?"])
def test_a_question_on_one_topic_is_searched_in_long_notes(world, question):
    world.items = LONG
    ask(question)

    assert world.searches == 1 and world.calls[-1].system == study_ask.NOTES_PROMPT


@pytest.mark.parametrize("question", ["What is osmosis?", "Why do leaves look green?"])
def test_short_notes_are_read_whole_so_no_passage_can_be_missed(world, question):
    ask(question)

    assert world.searches == 0 and world.calls[-1].system == study_ask.NOTES_PROMPT
    assert all(item["payload"]["content"] in world.calls[-1].user for item in world.items)


def test_the_room_for_notes_is_not_the_one_of_the_chat(world, monkeypatch):
    monkeypatch.setattr(study_ask.llm, "DOC_BUDGET_CHARS", 100)
    ask("What is osmosis?")
    ask("Summarize this document")

    for call in world.calls:
        assert all(item["payload"]["content"] in call.user for item in world.items)


def test_a_follow_up_on_a_summary_stays_on_the_whole_document(world):
    ask("Make it shorter", earlier=[("Summarize this document", "Plants.")])
    assert world.searches == 0

    world.items = LONG
    ask("Why is it green?", earlier=[("Summarize this document", "Plants.")])
    assert world.searches == 1


@pytest.mark.parametrize("question, pages", [
    ("Summarize page 2", {2}), ("summary of pages 2-4", {2, 3, 4}), ("explain pages 2 and 5", {2, 5}), ("from page 3 to page 4", {3, 4}),
    ("What does page 5 say about plants?", {5}), ("summarise the first two pages", {1, 2}), ("explain the last 2 pages", {5, 6}),
    ("what is on the last page", {6}),
])
def test_named_pages_are_read_and_only_those(world, question, pages):
    ask(question)

    shown = {item["payload"]["page"] for item in world.items if item["payload"]["content"] in world.calls[-1].user}
    assert shown == pages and world.searches == 0


def book(titles):
    return [{**chunk(n, n + 1), "payload": {**chunk(n, n + 1)["payload"], "section_title": title}} for n, title in enumerate(titles)]


BOOK = ["Contents", "Chapter 1 Cells", "Chapter 1 Cells > 1.1 Membranes", "Chapter 2 Transport > 2.1 Osmosis", "2.1 Osmosis > Examples",
        "Chapter 2 Transport > 2.2 Diffusion"]


@pytest.mark.parametrize("question, facts", [
    ("Summarize chapter 2", {3, 4, 5}), ("explain chapter one", {1, 2}), ("What does chapter 2 say about plants?", {3, 4, 5}),
    ("summary of section 2.1", {3, 4}), ("Summarize osmosis", {3, 4}), ("give me the key points of the diffusion", {5}),
    ("summerize the membranes part in simple words", {2}),
    ("Summarize this quickly for my friend please", {0, 1, 2, 3, 4, 5}), ("Summarize the whole document in 100 words", {0, 1, 2, 3, 4, 5}),
])
def test_a_named_part_is_read_and_a_bare_summary_reads_everything(world, question, facts):
    world.items = book(BOOK)
    ask(question)

    assert {n for n in range(6) if f"Fact {n} " in world.calls[-1].user} == facts and world.searches == 0


def test_a_chapter_is_found_in_the_text_when_there_are_no_headings_and_a_contents_list_is_not_it(world):
    world.items = [chunk(0, 1, "Fact 0\nChapter 1\nChapter 2\nChapter 3"), chunk(1, 2, "Fact 1\nChapter 1\nCells"),
                   chunk(2, 3, "Fact 2\nChapter 2\nWater"), chunk(3, 4, "Fact 3"), chunk(4, 5, "Fact 4\nChapter 3\nEnergy")]
    ask("Summarize chapter 2")

    assert {n for n in range(5) if f"Fact {n}" in world.calls[-1].user} == {2, 3}


def test_a_chapter_that_is_not_there_is_said_so_but_a_question_about_it_is_searched(world):
    assert "could not find chapter 9" in ask("Summarize chapter 9")["answer"] and world.calls == []

    world.items = LONG
    ask("What does section 9 say about plants?")
    assert world.searches == 1


def test_a_topic_without_a_heading_is_searched(world):
    world.items = LONG
    ask("Summarize plants")

    assert world.searches == 1 and world.calls[-1].system == study_ask.NOTES_PROMPT


def test_a_follow_up_stays_on_the_part_that_was_asked_about(world):
    ask("Make it shorter", earlier=[("Summarize page 2", "Fact."), ("Make it simpler", "Fact.")])

    assert "Fact 1 " in world.calls[-1].user and "Fact 2 " not in world.calls[-1].user


def test_a_page_that_starts_in_the_middle_of_a_passage_is_found(world):
    world.items = [chunk(0, 1), chunk(1, 2, "Runs over to page three."), chunk(2, 4)]
    ask("Summarize page 3")

    assert "Runs over" in world.calls[-1].user and "Fact 2" not in world.calls[-1].user


def test_pages_that_are_not_there_are_said_so_without_a_model_call(world):
    assert "page 6" in ask("Summarize page 40")["answer"]

    world.items = [chunk(0, None)]
    assert "no page numbers" in ask("Summarize page 2")["answer"]
    assert world.calls == []


def test_a_long_document_is_summarized_in_parts_to_its_end(world):
    world.items = [chunk(n, n + 1, f"Fact {n}. " + "word " * 900) for n in range(20)]
    found = ask("Summarize this document")

    parts = [call.user for call in world.calls if "<document_part" in call.user]
    assert len(parts) > 1 and any("Fact 19." in part for part in parts)
    assert found["covered"] and "Summary of page" in world.calls[-1].user


def test_a_summary_that_is_not_ready_asks_the_student_to_come_back(world, monkeypatch):
    world.items = [chunk(n, n + 1, "word " * 900) for n in range(20)]
    world.wait = 5
    monkeypatch.setattr(doc_summary, "DOC_SUMMARY_WAIT_SECONDS", 0.01)

    found = ask("Summarize this document")

    assert found["covered"] and "again" in found["answer"] and found["sources"] == []


def test_when_the_whole_cannot_be_read_the_search_still_answers(world, monkeypatch):
    def broken(*a):
        raise RuntimeError("down")

    monkeypatch.setattr(study_ask.doc_retrieval, "read_document_chunks", broken)

    assert ask("Summarize this document")["covered"] and world.searches == 1


def test_every_call_of_the_study_page_uses_its_own_key(world, monkeypatch):
    """Also the summaries of a long document: they must not use up the limits of the chat."""

    world.items = LONG * 2
    monkeypatch.setattr(study_ask.llm, "study_client", study_ask.llm.async_client)
    monkeypatch.setattr(study_ask.llm, "async_client", None)

    assert ask("Summarize this document")["covered"]
    assert any("<document_part" in call.user for call in world.calls) and "<notes>" in world.calls[-1].user
