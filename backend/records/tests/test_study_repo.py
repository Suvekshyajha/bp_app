"""Study cards: saved once, found when due, moved by a review, never another user's."""

from datetime import date, timedelta

import pytest

import study_repo
from database import SessionLocal
from models import StudyCard

TODAY = date(2026, 12, 24)
DOC = "doc-aaaa-1111"


def card(n=0, question=None, **more):
    return {
        "chunk_index": n, "page": n + 1, "passage": f"Passage number {n} about photosynthesis.",
        "question": question or f"Question {n}?", "answer": f"Answer {n}.", **more,
    }


def save(cards, user="u1", document=DOC, name="Biology notes.pdf", today=TODAY):
    return study_repo.save_cards(user, document, name, cards, today)


def test_cards_are_saved_with_their_source_and_start_due_today():
    assert save([card(0), card(1)]) == (2, 0)

    first = study_repo.for_document("u1", DOC, 10)[0]

    assert (first["document_id"], first["source_name"], first["chunk_index"], first["page"]) == (DOC, "Biology notes.pdf", 0, 1)
    assert first["passage"] == "Passage number 0 about photosynthesis."
    assert (first["question"], first["answer"]) == ("Question 0?", "Answer 0.")
    assert (first["due_on"], first["interval_days"], first["reps"], first["ease"], first["lapses"]) == (TODAY, 0, 0, 250, 0)


def test_saving_the_same_card_again_adds_nothing():
    assert save([card(0)]) == (1, 0)
    assert save([card(0)]) == (0, 1)
    assert save([card(0, question="QUESTION 0?"), card(0)]) == (0, 2)   # the same question in other case is the same card
    assert study_repo.counts("u1", TODAY)["total"] == 1


def test_an_invalid_card_is_skipped_and_the_rest_still_save():
    invalid = [card(0, question="x" * 301), card(1, question="  "), card(2, answer=""), card(3, passage="p" * 3001),
               card(-1)]
    # a page below 1 is not a page: the card is kept, without one
    result = save(invalid + [card(5, page=0), card(6)])

    assert result == (2, 5)
    kept = {c["chunk_index"]: c for c in study_repo.for_document("u1", DOC, 50)}
    assert set(kept) == {5, 6}
    assert kept[5]["page"] is None and kept[6]["page"] == 7


def test_the_cap_per_user_stops_saving_and_counts_the_rest_as_skipped(monkeypatch):
    monkeypatch.setattr(study_repo, "MAX_CARDS_PER_USER", 3)

    assert save([card(i) for i in range(5)]) == (3, 2)
    assert save([card(9)]) == (0, 1)
    assert save([card(9)], user="u2") == (1, 0)                          # another user has their own room


def test_due_returns_only_due_cards_oldest_first_and_only_the_users():
    save([card(0), card(1), card(2)])
    save([card(0)], user="u2")
    first = study_repo.due("u1", TODAY, 10)[0]
    study_repo.review("u1", first["id"], "good", TODAY)                   # due tomorrow now

    due = study_repo.due("u1", TODAY, 10)

    assert len(due) == 2 and first["id"] not in [c["id"] for c in due]
    assert len(study_repo.due("u1", TODAY + timedelta(days=1), 10)) == 3
    assert len(study_repo.due("u1", TODAY, 1)) == 1                       # the limit holds
    assert study_repo.due("nobody", TODAY, 10) == []


def test_a_review_moves_the_card_by_the_schedule_and_remembers_the_day():
    save([card(0)])
    first = study_repo.due("u1", TODAY, 1)[0]

    after = study_repo.review("u1", first["id"], "good", TODAY)

    assert (after["reps"], after["interval_days"], after["due_on"], after["last_reviewed"]) == (1, 1, TODAY + timedelta(days=1), TODAY)

    again = study_repo.review("u1", first["id"], "again", TODAY + timedelta(days=1))
    assert (again["reps"], again["lapses"], again["ease"], again["due_on"]) == (0, 1, 230, TODAY + timedelta(days=2))


def test_reviewing_another_users_card_or_a_missing_one_changes_nothing():
    save([card(0)])
    mine = study_repo.due("u1", TODAY, 1)[0]

    assert study_repo.review("u2", mine["id"], "good", TODAY) is None
    assert study_repo.review("u1", "no-such-card", "good", TODAY) is None
    assert study_repo.due("u1", TODAY, 1)[0]["reps"] == 0


def test_counts_show_total_due_new_and_reviewed_today():
    save([card(0), card(1), card(2)])
    assert study_repo.counts("u1", TODAY) == {"total": 3, "due": 3, "new": 3, "reviewed_today": 0}

    first = study_repo.due("u1", TODAY, 1)[0]
    study_repo.review("u1", first["id"], "good", TODAY)

    assert study_repo.counts("u1", TODAY) == {"total": 3, "due": 2, "new": 2, "reviewed_today": 1}
    assert study_repo.counts("u1", TODAY + timedelta(days=1)) == {"total": 3, "due": 3, "new": 2, "reviewed_today": 0}
    assert study_repo.counts("u2", TODAY) == {"total": 0, "due": 0, "new": 0, "reviewed_today": 0}


def test_delete_one_card_and_all_cards_of_a_document_touch_only_the_users_own():
    save([card(0), card(1)])
    save([card(0)], document="doc-other-2222")
    save([card(0)], user="u2")
    target = study_repo.for_document("u1", DOC, 10)[0]

    assert study_repo.delete_card("u2", target["id"]) is False
    assert study_repo.delete_card("u1", target["id"]) is True
    assert study_repo.delete_for_document("u1", DOC) == 1
    assert study_repo.delete_for_document("u1", DOC) == 0

    assert study_repo.counts("u1", TODAY)["total"] == 1                    # the other document's card
    assert study_repo.counts("u2", TODAY)["total"] == 1


def test_text_is_encrypted_in_the_database():
    save([card(0, question="What is the secret question?")])

    with SessionLocal() as db:
        raw = db.connection().exec_driver_sql("SELECT question, answer, passage, source_name FROM study_cards").fetchone()

    assert all("secret" not in value and "photosynthesis" not in value and "Biology" not in value for value in raw)


# ---------- topic, origin, own cards and editing ----------

def own(question="What is osmosis?", **more):
    return {"chunk_index": 0, "page": None, "passage": "", "question": question, "answer": "Water moves.", "origin": "own", **more}


def test_a_card_keeps_its_topic_origin_and_line_breaks():
    save([card(0, topic="Cells", answer="**Short**\n\n- one\n- two")])

    found = study_repo.for_document("u1", DOC, 1)[0]

    assert (found["topic"], found["origin"], found["answer"]) == ("Cells", "notes", "**Short**\n\n- one\n- two")


def test_the_topic_is_encrypted_in_the_database():
    save([card(0, topic="Secret topic")])

    with SessionLocal() as db:
        raw = db.connection().exec_driver_sql("SELECT topic FROM study_cards").scalar()

    assert raw and "Secret" not in raw


def test_only_a_card_from_the_notes_needs_a_source_text():
    cards = [own("a?"), own("b?", origin="web"), own("c?", origin="ai"), own("d?", origin="notes"), own("e?", origin="made up")]

    assert save(cards, document=study_repo.OWN_DOCUMENT) == (3, 2)
    assert {c["origin"] for c in study_repo.for_document("u1", study_repo.OWN_DOCUMENT, 9)} == {"own", "web", "ai"}


def test_an_answer_may_have_1500_characters_and_a_topic_80():
    assert save([card(0, answer="a" * 1500, topic="t" * 80), card(1, answer="a" * 1501), card(2, topic="t" * 81)]) == (2, 1)
    assert study_repo.for_document("u1", DOC, 9)[1]["topic"] == ""        # a topic that is too long is left out


def test_editing_changes_the_texts_and_nothing_else():
    save([card(0)])
    before = study_repo.review("u1", study_repo.due("u1", TODAY, 1)[0]["id"], "good", TODAY)

    after = study_repo.update_card("u1", before["id"], "New question?", "New answer", "New topic")

    assert after == {**before, "question": "New question?", "answer": "New answer", "topic": "New topic"}
    assert study_repo.for_document("u1", DOC, 1)[0] == after


def test_editing_another_users_card_does_nothing():
    save([card(0)])
    mine = study_repo.for_document("u1", DOC, 1)[0]

    assert study_repo.update_card("u2", mine["id"], "Q?", "A", "") is None
    assert study_repo.for_document("u1", DOC, 1)[0] == mine


def test_all_cards_are_listed_newest_first_and_only_the_users():
    save([card(0)])
    save([own("Mine?")], document=study_repo.OWN_DOCUMENT)
    save([card(5)], user="u2")

    assert [c["question"] for c in study_repo.all_cards("u1", 10)] == ["Mine?", "Question 0?"]
    assert len(study_repo.all_cards("u1", 1)) == 1


def test_two_answers_to_one_question_that_are_not_from_a_document_are_two_cards():
    def keep(answer, origin):
        card = {"chunk_index": 0, "question": "What is osmosis?", "answer": answer, "passage": "", "origin": origin}
        return study_repo.save_cards("two-answers", study_repo.OWN_DOCUMENT, "", [card], date(2026, 12, 24))

    assert keep("From the notes.", "own") == (1, 0)
    assert keep("From the AI.", "ai") == (1, 0)
    assert keep("From the notes.", "own") == (0, 1)


def test_topics_show_how_far_each_one_is_the_weakest_first():
    save([card(0, topic="Cells"), card(1, topic="cells "), card(2, topic="Plants"), card(3), card(4, topic="Atoms")])
    save([card(0, topic="Cells")], user="u2")

    with SessionLocal() as db:
        for row in db.query(StudyCard).filter(StudyCard.user_id == "u1"):
            if row.topic == "Plants":
                row.lapses, row.due_on = 2, TODAY + timedelta(days=1)
            if row.topic == "Atoms":
                row.interval_days, row.due_on = 21, TODAY + timedelta(days=21)
        db.commit()

    found = study_repo.topics("u1", TODAY)

    assert [(t["topic"], t["cards"], t["due"], t["known"], t["lapses"]) for t in found] == [
        ("Plants", 1, 0, 0, 2), ("", 1, 1, 0, 0), ("Cells", 2, 2, 0, 0), ("Atoms", 1, 0, 1, 0),
    ]
    assert study_repo.topics("nobody", TODAY) == []


def test_due_cards_of_one_topic_only():
    save([card(0, topic="Cells"), card(1, topic="cells"), card(2, topic="Plants"), card(3)])
    save([card(7, topic="Cells")], user="u2")

    assert {c["chunk_index"] for c in study_repo.due("u1", TODAY, 10, "CELLS ")} == {0, 1}
    assert len(study_repo.due("u1", TODAY, 1, "Cells")) == 1
    assert [c["chunk_index"] for c in study_repo.due("u1", TODAY, 10, "")] == [3]
    assert study_repo.due("u1", TODAY, 10, "Rocks") == []
    assert len(study_repo.due("u1", TODAY, 10)) == 4
