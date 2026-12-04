"""Facts wait for the user's approval: the turn's graph pauses at
approve_facts (LangGraph interrupt) and resolve_facts resumes it."""

import asyncio
import json

import pytest

import facts
import facts_repo
import repository
import turn
from database import SessionLocal
from graph_store import _decode, saver
from models import GraphThread

USER = "u1"
CHAT = "chat-approve"


@pytest.fixture
def proposed(session_factory, monkeypatch):
    """A turn whose model answers "ok" and whose extractor proposes facts.
    Returns the list of proposals (tests may change it)."""

    proposals = [{"op": "add", "text": "Is vegetarian", "previous": ""}]

    async def stream(query, context, history=None, **_):
        yield "ok"

    async def nothing(*args, **kwargs):
        return []

    async def propose(user_id, question, previous_answer="", care_level="normal", **_):
        return [dict(p) for p in proposals]

    monkeypatch.setattr(turn.answer, "stream_response", stream)
    monkeypatch.setattr(turn.memory, "store_message", lambda **kw: kw.get("message_id"))
    monkeypatch.setattr(turn.memory, "_retrieve", nothing)
    monkeypatch.setattr(turn.memory, "delete_fact_points", lambda ids: None)
    monkeypatch.setattr(turn.memory, "delete_message_points", lambda ids: None)
    monkeypatch.setattr(facts, "relevant_facts", nothing)
    monkeypatch.setattr(facts, "propose_facts", propose)
    monkeypatch.setattr(
        facts.embeddings, "embed_messages",
        lambda texts: [{"dense": [1.0]} for _ in texts], raising=False,
    )
    monkeypatch.setattr(facts, "upsert_fact_point", lambda fact_id, user_id, dense: None)
    monkeypatch.setattr(facts, "delete_fact_points", lambda ids: None)

    return proposals


def ask(query="I am vegetarian"):
    async def run():
        events = [e async for e in turn.run_turn(USER, CHAT, query)]
        while turn.jobs._background:
            await asyncio.gather(*list(turn.jobs._background), return_exceptions=True)
            # gather of finished tasks does not yield: let them leave the set
            await asyncio.sleep(0)
        return events

    return asyncio.run(run())


def resolve(thread_id, decisions, user=USER):
    return asyncio.run(turn.resolve_facts(user, thread_id, decisions))


def contents():
    return [f["content"] for f in facts_repo.list_facts(USER)]


def threads():
    with SessionLocal() as db:
        return [row.thread_id for row in db.query(GraphThread).all()]


def test_turn_pauses_and_nothing_is_saved_before_approval(proposed):
    events = ask()

    assert [type(e).__name__ for e in events][-2:] == ["Done", "FactsProposed"]
    proposal = events[-1]
    assert [i["text"] for i in proposal.items] == ["Is vegetarian"]

    assert contents() == []                          # nothing saved yet
    assert threads() == [proposal.thread_id]         # the paused run is in SQL
    assert proposal.thread_id not in saver.storage   # ...not kept in memory
    assert [p["thread_id"] for p in facts_repo.list_proposals(USER)] == [proposal.thread_id]


def test_approving_resumes_the_graph_and_saves(proposed):
    proposal = ask()[-1]

    assert resolve(proposal.thread_id, [{"index": 0, "approve": True}]) == ["Is vegetarian"]
    assert contents() == ["Is vegetarian"]
    assert threads() == [] and facts_repo.list_proposals(USER) == []


def test_the_user_can_edit_before_saving(proposed):
    proposal = ask()[-1]

    resolve(proposal.thread_id, [{"index": 0, "approve": True, "text": "Vegetarian since 2020"}])

    assert contents() == ["Vegetarian since 2020"]


def test_rejecting_saves_nothing_and_ends_the_pause(proposed):
    proposal = ask()[-1]

    assert resolve(proposal.thread_id, [{"index": 0, "approve": False}]) == []
    assert contents() == [] and threads() == []


def test_only_the_approved_ones_are_saved(proposed):
    proposed.append({"op": "add", "text": "Lives in Pokhara", "previous": ""})
    proposal = ask()[-1]

    resolve(proposal.thread_id, [{"index": 1, "approve": True}])

    assert contents() == ["Lives in Pokhara"]


def test_a_proposal_is_decided_only_once(proposed):
    proposal = ask()[-1]
    resolve(proposal.thread_id, [{"index": 0, "approve": True}])

    with pytest.raises(turn.ProposalNotFound):
        resolve(proposal.thread_id, [{"index": 0, "approve": True}])

    assert contents() == ["Is vegetarian"]


def test_another_user_cannot_resolve_it(proposed):
    proposal = ask()[-1]

    with pytest.raises(turn.ProposalNotFound):
        resolve(proposal.thread_id, [{"index": 0, "approve": True}], user="intruder")

    assert contents() == [] and threads() == [proposal.thread_id]


def test_forgetting_the_question_drops_the_proposal_and_paused_run(proposed):
    proposal = ask()[-1]

    repository.set_forgotten(CHAT, [proposal.user_message_id], True)

    assert facts_repo.list_proposals(USER) == [] and threads() == []
    with pytest.raises(turn.ProposalNotFound):
        resolve(proposal.thread_id, [{"index": 0, "approve": True}])
    assert contents() == []


def test_deleting_the_chat_drops_the_proposal(proposed):
    ask()

    repository.delete_conversation(USER, CHAT)

    assert facts_repo.list_proposals(USER) == [] and threads() == []


def test_no_proposal_means_no_pause_and_no_saved_state(proposed):
    proposed.clear()

    events = ask()

    assert type(events[-1]).__name__ == "Done"
    assert threads() == []


def test_a_paused_run_can_be_resumed_after_a_restart(proposed):
    """The paused run lives only in SQL, so a fresh process can resume it."""

    proposal = ask()[-1]
    saver.storage.clear()
    saver.writes.clear()
    saver.blobs.clear()

    assert resolve(proposal.thread_id, [{"index": 0, "approve": True}]) == ["Is vegetarian"]


def test_the_paused_state_holds_no_answer_or_history(proposed):
    proposal = ask("I am vegetarian, unique-question-text")[-1]

    with SessionLocal() as db:
        raw = db.get(GraphThread, proposal.thread_id).data
        stored = db.execute(
            GraphThread.__table__.select().where(GraphThread.thread_id == proposal.thread_id)
        ).first()

    assert _decode(json.loads(raw))["storage"]      # the checkpoint is there
    assert "unique-question-text" not in str(stored)  # encrypted at rest
