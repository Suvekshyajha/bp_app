"""Fixes from the security audit: deleted messages staying out of search
(F-06), a deleted document's text leaving saved answers (F-07) and one user's
share of summary calls (F-10)."""

import asyncio
import threading
import uuid

import pytest

import doc_summary
import repository
from turn import memory, search

DOC = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"


# ---------- F-06 ----------

@pytest.mark.asyncio
async def test_a_message_deleted_while_indexing_does_not_stay_in_the_index(session_factory, monkeypatch):
    index = {}
    gate = threading.Event()
    started = threading.Event()

    def slow_store(user_id, conversation_id, role, content, message_id, **_):
        started.set()
        gate.wait(5)
        index[message_id] = content

    def delete_points(ids):
        for message_id in ids:
            index.pop(message_id, None)

    monkeypatch.setattr(memory, "store_message", slow_store)
    monkeypatch.setattr(memory, "delete_message_points", delete_points)
    repository.get_or_create_conversation("u1", "conv-fix-0001", "hi")
    message = repository.add_message("conv-fix-0001", "user", "secret")

    task = asyncio.create_task(memory._index("u1", "conv-fix-0001", "user", "secret", message))
    await asyncio.to_thread(started.wait, 5)
    await asyncio.to_thread(repository.delete_messages, "conv-fix-0001", [message])
    gate.set()
    await task

    assert index == {}


@pytest.mark.asyncio
async def test_search_never_returns_a_message_that_no_longer_exists(session_factory, monkeypatch):
    repository.get_or_create_conversation("u1", "conv-fix-0002", "hi")
    kept = repository.add_message("conv-fix-0002", "user", "kept")

    async def found(*a, **k):
        return [
            {"id": str(uuid.uuid4()), "score": 0.9, "payload": {"role": "user", "content": "gone"}},
            {"id": kept, "score": 0.8, "payload": {"role": "user", "content": "kept"}},
        ]

    async def no_facts(*a, **k):
        return []

    monkeypatch.setattr(memory, "_retrieve", found)
    monkeypatch.setattr(search.facts, "relevant_facts", no_facts)

    result = await search.node_retrieve_chat({"user_id": "u1", "query": "q", "history": []})

    assert [item["payload"]["content"] for item in result["chat_results"]] == ["kept"]


# ---------- F-07 ----------

def excerpt(document, text):
    return {"id": str(uuid.uuid4()), "score": 1.0, "role": None, "content": text,
            "document_id": document, "filename": "contract.pdf", "chunk_index": 3,
            "section_title": "Fees", "page": 2}


def seed(user, conversation):
    repository.get_or_create_conversation(user, conversation, "q")
    repository.add_message(conversation, "user", "question", attachments=[
        {"document_id": DOC, "filename": "contract.pdf"}])
    repository.add_message(conversation, "assistant", "answer [C1][C2]", context=[
        excerpt(DOC, "CONFIDENTIAL CLAUSE"), excerpt("other", "other text")])


def test_erasing_a_document_removes_its_text_and_name_but_keeps_positions(session_factory):
    seed("u1", "conv-fix-0003")

    assert repository.erase_document("u1", DOC) == 2

    items, _ = repository.list_messages("u1", "conv-fix-0003", 10, None)
    question, answer = items
    assert question["attachments"] == [{"document_id": DOC, "filename": "Deleted document"}]
    first, second = answer["context"]  # same places, so [C1] and [C2] still match
    assert first["document_id"] == DOC and first["filename"] == "Deleted document"
    assert "CONFIDENTIAL" not in str(answer["context"]) and "contract" not in str(first)
    assert first["page"] is None and first["section_title"] is None
    assert second["content"] == "other text"


def test_erasing_never_touches_another_users_chats(session_factory):
    seed("u2", "conv-fix-0004")

    assert repository.erase_document("u1", DOC) == 0

    items, _ = repository.list_messages("u2", "conv-fix-0004", 10, None)
    assert items[1]["context"][0]["content"] == "CONFIDENTIAL CLAUSE"


def test_erasing_drops_the_cached_summaries_of_that_users_document():
    doc_summary._cache.clear()
    doc_summary._cache[("u1", DOC, "h")] = "summary"
    doc_summary._cache[("u2", DOC, "h")] = "other user's"

    doc_summary.forget("u1", DOC)

    assert list(doc_summary._cache) == [("u2", DOC, "h")]
    doc_summary._cache.clear()


# ---------- F-10 ----------

@pytest.mark.asyncio
async def test_one_user_cannot_queue_more_summary_calls_than_one_question_allows(monkeypatch):
    release = asyncio.Event()

    async def held(key, filename, group, words, client=None):
        await release.wait()
        return "s"

    monkeypatch.setattr(doc_summary, "_ask_and_keep", held)
    monkeypatch.setattr(doc_summary, "DOC_SUMMARY_MAX_CALLS", 3)
    doc_summary._running.clear()

    def wanted(user, name):
        return [((user, name, str(n)), "f", [], 10) for n in range(3)]

    first = doc_summary._start(wanted("u1", "a"))
    second = doc_summary._start(wanted("u1", "b"))
    other = doc_summary._start(wanted("u2", "a"))

    assert (len(first), len(second), len(other)) == (3, 0, 3)
    release.set()
    await asyncio.gather(*first, *other)
    doc_summary._running.clear()
