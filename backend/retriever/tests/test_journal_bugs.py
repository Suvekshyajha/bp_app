"""Bugs found in review, each reproduced here."""

from datetime import date

import pytest

import facts
import journal_dates
import journal_repo
import llm
import turn
from test_fact_approval import USER, ask, proposed, resolve  # noqa: F401
from test_journal_answer import done, journal  # noqa: F401

TODAY = date(2026, 12, 4)


@pytest.mark.parametrize("question, start, end", [
    ("What did I get done in the last week?", date(2026, 11, 23), date(2026, 11, 29)),
    ("What did I do during this month?", date(2026, 12, 1), TODAY),
    ("What did I do so far this week?", date(2026, 11, 30), TODAY),
    ("What did I log the day before yesterday?", date(2026, 12, 2), date(2026, 12, 2)),
    ("What did I log 3 days ago?", date(2026, 12, 1), date(2026, 12, 1)),
    ("What did I do 2 days ago?", date(2026, 12, 2), date(2026, 12, 2)),
    ("What did I log last night?", date(2026, 12, 3), date(2026, 12, 3)),
    ("What did I log on 3 December?", date(2026, 12, 3), date(2026, 12, 3)),
    ("What did I log on December 1st?", date(2026, 12, 1), date(2026, 12, 1)),
    ("What did I log on 2026-12-01?", date(2026, 12, 1), date(2026, 12, 1)),
])
def test_dates_in_journal_questions(question, start, end):
    found = journal_dates.read_question(question, TODAY)

    assert found and (found["from"], found["to"], found["topic"]) == (start, end, "")


def test_a_date_that_cannot_be_read_does_not_search_everything():
    assert journal_dates.read_question("What did I log 900 days ago?", TODAY) is None


def test_a_publication_called_a_journal_is_not_a_request_to_keep_private_things():
    assert not facts.explicitly_asked("I read in the journal Nature that sleep matters")
    assert facts.explicitly_asked("Add this to the journal: slept well")
    assert facts.explicitly_asked("put it in my diary")


def test_made_up_labels_in_wide_brackets_are_removed(journal, monkeypatch):  # noqa: F811
    _, add = journal
    add(1, TODAY, "Walk", "Walked.")

    async def stream(question, block):
        yield "You walked 【J1】 and flew 【J7】."

    monkeypatch.setattr(llm, "stream_journal", stream)

    answer = done(ask("What did I do today?")).answer

    assert "J7" not in answer and "[J1]" in answer


def test_an_approved_entry_is_saved_even_if_saving_a_fact_fails(proposed, monkeypatch):  # noqa: F811
    proposed.clear()
    proposed.append({"kind": "journal", "op": "add", "title": "Walk", "text": "I walked.",
                     "date": "2026-12-03", "date_unsure": False, "previous": ""})
    proposed.append({"kind": "fact", "op": "add", "text": "Likes walking", "previous": ""})

    def down(texts):
        raise RuntimeError("embedding service down")

    monkeypatch.setattr(facts.embeddings, "embed_messages", down, raising=False)
    thread = ask()[-1].thread_id

    with pytest.raises(RuntimeError):
        resolve(thread, [{"index": 0, "approve": True}, {"index": 1, "approve": True}])

    assert [e["title"] for e in journal_repo.list_entries(USER)["items"]] == ["Walk"]


@pytest.mark.parametrize("question, kept", [("I like walking a lot", ["journal"]),
                                            ("Remember that I like walking", ["journal", "fact"])])
def test_facts_that_could_not_be_compared_are_not_offered_unasked(session_factory, monkeypatch, question, kept):
    def down(text):
        raise RuntimeError("down")

    async def reply(*args):
        return ('{"changes": [{"op": "add", "text": "Likes walking"}],'
                ' "journal": [{"title": "Walk", "text": "I walked", "when": ""}]}')

    monkeypatch.setattr(facts, "FACTS_ENABLED", True)
    monkeypatch.setattr(facts.embeddings, "embed_query", down, raising=False)
    monkeypatch.setattr(facts, "_ask_extractor", reply)

    import asyncio
    found = asyncio.run(facts.propose_facts(USER, question))

    assert [i["kind"] for i in found] == kept
