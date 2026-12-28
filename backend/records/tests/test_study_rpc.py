"""The study card calls: checked inputs, the user's own cards only."""

from datetime import date, datetime, timedelta, timezone

import grpc
import pytest

import records_pb2 as pb

DOC = "doc-aaaa-1111"


def today(offset=0):
    return (datetime.now(timezone.utc).date() + timedelta(days=offset)).isoformat()


def inputs(count=2):
    return [pb.StudyCardInput(chunk_index=i, page=i + 1, has_page=True, passage=f"Passage {i} on cells.",
                              question=f"Question {i}?", answer=f"Answer {i}.") for i in range(count)]


async def save(records, user="u1", count=2, **more):
    request = {"user_id": user, "document_id": DOC, "source_name": "Notes.pdf", "cards": inputs(count), "today": today(), **more}

    return await records.SaveStudyCards(pb.SaveStudyCardsRequest(**request))


async def refused(awaitable):
    with pytest.raises(grpc.aio.AioRpcError) as error:
        await awaitable

    return error.value.code()


@pytest.mark.asyncio
async def test_saved_cards_come_back_due_with_their_source(records):
    reply = await save(records)
    assert (reply.saved, reply.skipped) == (2, 0)

    due = await records.DueStudyCards(pb.DueStudyCardsRequest(user_id="u1", today=today(), limit=10))
    first = sorted(due.cards, key=lambda c: c.chunk_index)[0]

    assert len(due.cards) == 2
    assert (first.document_id, first.source_name, first.page, first.has_page) == (DOC, "Notes.pdf", 1, True)
    assert (first.question, first.answer, first.passage) == ("Question 0?", "Answer 0.", "Passage 0 on cells.")
    assert (first.due_on, first.reps) == (today(), 0)


@pytest.mark.asyncio
async def test_saving_twice_adds_nothing_the_second_time(records):
    await save(records)
    again = await save(records)

    assert (again.saved, again.skipped) == (0, 2)


@pytest.mark.asyncio
async def test_a_review_moves_the_card_and_counts_follow(records):
    await save(records)
    card = (await records.DueStudyCards(pb.DueStudyCardsRequest(user_id="u1", today=today(), limit=10))).cards[0]

    after = await records.ReviewStudyCard(pb.ReviewStudyCardRequest(user_id="u1", id=card.id, grade="good", today=today()))
    counts = await records.StudyCounts(pb.StudyCountsRequest(user_id="u1", today=today()))

    assert (after.reps, after.interval_days, after.due_on) == (1, 1, today(1))
    assert (counts.total, counts.due, counts.new, counts.reviewed_today) == (2, 1, 1, 1)


@pytest.mark.asyncio
async def test_a_grade_that_is_not_one_of_the_three_is_refused_and_changes_nothing(records):
    await save(records)
    card = (await records.DueStudyCards(pb.DueStudyCardsRequest(user_id="u1", today=today(), limit=10))).cards[0]

    for grade in ("great", "GOOD", ""):
        assert await refused(records.ReviewStudyCard(pb.ReviewStudyCardRequest(
            user_id="u1", id=card.id, grade=grade, today=today()))) == grpc.StatusCode.INVALID_ARGUMENT

    assert (await records.StudyCounts(pb.StudyCountsRequest(user_id="u1", today=today()))).reviewed_today == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("day", ["2100-01-01", "2020-01-01", "x", ""])
async def test_a_day_far_from_now_is_refused_everywhere(records, day):
    await save(records)
    card = (await records.DueStudyCards(pb.DueStudyCardsRequest(user_id="u1", today=today(), limit=10))).cards[0]
    invalid = grpc.StatusCode.INVALID_ARGUMENT

    assert await refused(records.SaveStudyCards(pb.SaveStudyCardsRequest(
        user_id="u1", document_id=DOC, cards=inputs(1), today=day))) == invalid
    assert await refused(records.DueStudyCards(pb.DueStudyCardsRequest(user_id="u1", today=day, limit=5))) == invalid
    assert await refused(records.StudyCounts(pb.StudyCountsRequest(user_id="u1", today=day))) == invalid
    assert await refused(records.ReviewStudyCard(pb.ReviewStudyCardRequest(
        user_id="u1", id=card.id, grade="good", today=day))) == invalid


@pytest.mark.asyncio
async def test_another_users_card_is_not_found_not_forbidden(records):
    await save(records)
    card = (await records.DueStudyCards(pb.DueStudyCardsRequest(user_id="u1", today=today(), limit=10))).cards[0]

    assert await refused(records.ReviewStudyCard(pb.ReviewStudyCardRequest(
        user_id="u2", id=card.id, grade="good", today=today()))) == grpc.StatusCode.NOT_FOUND
    assert (await records.DeleteStudyCard(pb.RecordIdRequest(user_id="u2", id=card.id))).deleted is False
    assert (await records.DueStudyCards(pb.DueStudyCardsRequest(user_id="u2", today=today(), limit=10))).cards == []


@pytest.mark.asyncio
async def test_the_limit_is_kept_between_1_and_50_and_a_missing_user_is_refused(records):
    await save(records, count=2)

    one = await records.DueStudyCards(pb.DueStudyCardsRequest(user_id="u1", today=today(), limit=0))
    many = await records.DueStudyCards(pb.DueStudyCardsRequest(user_id="u1", today=today(), limit=100000))

    assert len(one.cards) == 1 and len(many.cards) == 2
    assert await refused(records.StudyCounts(pb.StudyCountsRequest(user_id="", today=today()))) == grpc.StatusCode.INVALID_ARGUMENT


@pytest.mark.asyncio
async def test_a_batch_of_more_than_50_cards_is_refused(records):
    assert await refused(save(records, count=51)) == grpc.StatusCode.INVALID_ARGUMENT


@pytest.mark.asyncio
async def test_list_and_delete_a_documents_cards(records):
    await save(records)
    listed = await records.ListStudyCards(pb.ListStudyCardsRequest(user_id="u1", document_id=DOC, limit=10))
    gone = await records.DeleteStudyCardsForDocument(pb.DeleteStudyCardsForDocumentRequest(user_id="u1", document_id=DOC))

    assert [c.chunk_index for c in listed.cards] == [0, 1]
    assert gone.deleted == 2
    assert (await records.StudyCounts(pb.StudyCountsRequest(user_id="u1", today=today()))).total == 0


@pytest.mark.asyncio
async def test_a_card_is_edited_over_the_wire_but_only_by_its_owner(records):
    await save(records, count=1)
    card = (await records.ListStudyCards(pb.ListStudyCardsRequest(user_id="u1", limit=10))).cards[0]

    def edit(user="u1", question="New?", answer="New.", topic="Cells"):
        return records.UpdateStudyCard(pb.UpdateStudyCardRequest(
            user_id=user, id=card.id, question=question, answer=answer, topic=topic))

    assert await refused(edit(user="u2")) == grpc.StatusCode.NOT_FOUND
    assert await refused(edit(question=" ")) == grpc.StatusCode.INVALID_ARGUMENT
    assert await refused(edit(answer="a" * 1501)) == grpc.StatusCode.INVALID_ARGUMENT
    assert await refused(edit(topic="t" * 81)) == grpc.StatusCode.INVALID_ARGUMENT

    after = await edit()

    assert (after.question, after.answer, after.topic, after.origin) == ("New?", "New.", "Cells", "notes")
    assert (after.id, after.due_on) == (card.id, card.due_on)


@pytest.mark.asyncio
async def test_an_unknown_origin_is_refused(records):
    card = pb.StudyCardInput(question="Q?", answer="A.", origin="made up")

    assert await refused(save(records, cards=[card])) == grpc.StatusCode.INVALID_ARGUMENT


@pytest.mark.asyncio
async def test_topics_and_the_due_cards_of_one_are_the_users_own(records):
    await save(records)
    (found,) = (await records.StudyTopics(pb.StudyCountsRequest(user_id="u1", today=today()))).topics
    assert (found.topic, found.cards, found.due, found.known) == ("", 2, 2, 0)
    assert not (await records.StudyTopics(pb.StudyCountsRequest(user_id="u2", today=today()))).topics

    async def due(user="u1", **more):
        return len((await records.DueStudyCards(pb.DueStudyCardsRequest(user_id=user, today=today(), limit=9, **more))).cards)

    assert [await due(), await due(topic=""), await due(topic="Cells"), await due("u2", topic="")] == [2, 2, 0, 0]
    assert await refused(due(topic="x" * 81)) == grpc.StatusCode.INVALID_ARGUMENT
