"""The study endpoints. The cards live in the records service; the chat service makes them from documents and
answers questions about the documents (with the model). These check who is asking (the session cookie) and pass the request on.
The user id is always the session's. Nothing here reads or logs a card's text."""

import asyncio
import uuid
from datetime import date
from typing import Annotated, Literal

import grpc
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

import chat_client
import records_client
import records_pb2
from email_checks import verified_only
from auth import get_current_user
from chat_client import ChatServiceError
from models import User
from rate_limit import (
    chat_daily_limiter, study_ask_limiter, study_feedback_limiter, study_generate_limiter, study_limiter, too_many, use_shared_ai,
)

router = APIRouter(prefix="/study", tags=["study"])


OWN_DOCUMENT = "own"        # records' document id for a card that did not come from a document
MAX_CARDS_PER_USER = 2000   # the records service's cap
EARLIER_SENT = 3

Documents = Annotated[list[uuid.UUID], Field(min_length=1, max_length=5)]


def _text(most: int, least: int = 1):
    return Annotated[str, StringConstraints(strip_whitespace=True, min_length=least, max_length=most)]


class CardText(BaseModel):
    question: _text(300)
    answer: _text(1500)
    topic: _text(80, least=0) = ""


class NewCard(CardText):
    origin: Literal["own", "web", "ai"]   # a card from the notes is only made by /generate
    today: date


class Turn(BaseModel):
    question: str = Field(max_length=1000)
    answer: str = Field("", max_length=4000)


class AskBody(BaseModel):
    question: _text(1000)
    document_ids: Documents
    extra: Literal["", "web", "ai"] = ""
    only_extra: bool = False
    earlier: list[Turn] = Field([], max_length=20)

    @model_validator(mode="after")
    def _something_to_answer(self):
        if self.only_extra and not self.extra:
            raise ValueError("only_extra needs extra")

        return self


class ReviewBody(BaseModel):
    grade: Literal["again", "good", "easy"]
    today: date          # the browser's calendar day; records refuses a day far from the server's


class GenerateBody(BaseModel):
    document_ids: Documents
    count: int = Field(10, ge=1, le=20)
    today: date


class GuideBody(BaseModel):
    document_ids: Documents


class QuizBody(GuideBody):
    count: int = Field(10, ge=1, le=20)
    kind: Literal["choice", "blank", "short"] = "choice"


class MarkBody(BaseModel):
    question: _text(300)
    points: list[_text(200)] = Field(min_length=1, max_length=4)
    answer: _text(2000)


class FeedbackBody(BaseModel):
    """Fixed words only: there is no field for the user's own text, and an unknown field is refused."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["card", "answer"]
    id: uuid.UUID
    rating: Literal["up", "down", ""]    # "" takes the rating back
    reason: Literal["", "wrong", "incomplete", "unclear", "off_topic", "bad_source", "too_easy", "too_hard"] = ""

    @model_validator(mode="after")
    def _a_reason_only_for_down(self):
        if self.reason and self.rating != "down":
            raise ValueError("a reason needs the rating down")

        return self


def study_user(user: User = Depends(get_current_user)) -> User:
    allowed, retry_after = study_limiter.allow(user.id)

    if not allowed:
        raise too_many(retry_after, "study requests")

    return user


def _checked_id(value: str, what: str) -> str:
    try:
        return str(uuid.UUID(value))
    except ValueError:
        raise HTTPException(status_code=404, detail=f"{what} not found.") from None


def _records_error(error: Exception) -> HTTPException:
    if isinstance(error, records_client.RecordsRefused):
        if error.code == grpc.StatusCode.NOT_FOUND:
            return HTTPException(status_code=404, detail="Card not found.")
        if error.code == grpc.StatusCode.INVALID_ARGUMENT:
            return HTTPException(status_code=400, detail=error.details or "That request is not valid.")
        if error.code == grpc.StatusCode.RESOURCE_EXHAUSTED:
            return HTTPException(status_code=409, detail=error.details or "Your study cards are full.")

    return HTTPException(status_code=503, detail="Study cards are unavailable. Please try again.")


def _card(item) -> dict:
    return {
        "id": item.id, "document_id": item.document_id, "source_name": item.source_name,
        "chunk_index": item.chunk_index, "page": item.page if item.has_page else None,
        "passage": item.passage, "question": item.question, "answer": item.answer,
        "due_on": item.due_on, "interval_days": item.interval_days, "reps": item.reps, "lapses": item.lapses,
        "topic": item.topic, "origin": item.origin or "notes",
    }


def _counts(item) -> dict:
    return {"total": item.total, "due": item.due, "new": item.new, "reviewed_today": item.reviewed_today}


async def _ask(method: str, message, user_id: str):
    try:
        return await records_client.ask(method, message, user_id)
    except (records_client.RecordsRefused, records_client.RecordsDown) as error:
        raise _records_error(error) from None


@router.get("/cards/due")
async def due_cards(
    today: date, limit: int = Query(20, ge=1, le=50), topic: str | None = Query(None, max_length=80),
    user: User = Depends(study_user),
):
    """Cards due on or before `today`, most overdue first, with the counts for the page header (of every topic).
    With `topic` only its cards; an empty one means the cards without a topic."""

    day = today.isoformat()
    cards = await _ask("DueStudyCards", records_pb2.DueStudyCardsRequest(today=day, limit=limit, topic=topic), user.id)
    counts = await _ask("StudyCounts", records_pb2.StudyCountsRequest(today=day), user.id)

    return {"cards": [_card(item) for item in cards.cards], "counts": _counts(counts)}


@router.get("/counts")
async def counts(today: date, user: User = Depends(study_user)):
    found = await _ask("StudyCounts", records_pb2.StudyCountsRequest(today=today.isoformat()), user.id)

    return _counts(found)


@router.get("/topics")
async def topics(today: date, user: User = Depends(study_user)):
    """How far the user is with each topic, the weakest first."""

    found = await _ask("StudyTopics", records_pb2.StudyCountsRequest(today=today.isoformat()), user.id)

    return {"topics": [
        {"topic": item.topic, "cards": item.cards, "due": item.due, "known": item.known, "lapses": item.lapses}
        for item in found.topics
    ]}


@router.post("/cards/{card_id}/review")
async def review_card(card_id: str, body: ReviewBody, user: User = Depends(study_user)):
    card_id = _checked_id(card_id, "Card")
    found = await _ask(
        "ReviewStudyCard",
        records_pb2.ReviewStudyCardRequest(id=card_id, grade=body.grade, today=body.today.isoformat()),
        user.id,
    )

    return _card(found)


@router.delete("/cards/{card_id}", status_code=204)
async def delete_card(card_id: str, user: User = Depends(study_user)):
    card_id = _checked_id(card_id, "Card")
    found = await _ask("DeleteStudyCard", records_pb2.RecordIdRequest(id=card_id), user.id)

    if not found.deleted:
        raise HTTPException(status_code=404, detail="Card not found.")

    return Response(status_code=204)


@router.put("/cards/{card_id}")
async def edit_card(card_id: str, body: CardText, user: User = Depends(study_user)):
    """Change a card's texts; when it is due stays the same."""

    card_id = _checked_id(card_id, "Card")
    found = await _ask(
        "UpdateStudyCard",
        records_pb2.UpdateStudyCardRequest(id=card_id, question=body.question, answer=body.answer, topic=body.topic),
        user.id,
    )

    return _card(found)


@router.post("/cards")
async def create_card(body: NewCard, user: User = Depends(study_user)):
    """Save one card the user wrote or kept from an answer. The same card twice adds nothing ("saved": 0)."""

    found = await _ask(
        "SaveStudyCards",
        records_pb2.SaveStudyCardsRequest(
            document_id=OWN_DOCUMENT, source_name=OWN_DOCUMENT, today=body.today.isoformat(),
            cards=[records_pb2.StudyCardInput(
                question=body.question, answer=body.answer, topic=body.topic, origin=body.origin,
            )],
        ),
        user.id,
    )

    if not found.saved:
        held = await _ask("StudyCounts", records_pb2.StudyCountsRequest(today=body.today.isoformat()), user.id)

        if held.total >= MAX_CARDS_PER_USER:
            raise HTTPException(status_code=409, detail="Your study cards are full. Delete some to add more.")

    return {"saved": found.saved}


@router.get("/cards")
async def list_cards(document_id: str = "", user: User = Depends(study_user)):
    """One document's cards in reading order, or with no document the newest cards from everywhere."""

    document_id = _checked_id(document_id, "Document") if document_id else ""
    found = await _ask(
        "ListStudyCards", records_pb2.ListStudyCardsRequest(document_id=document_id, limit=200), user.id,
    )

    return {"cards": [_card(item) for item in found.cards]}


@router.post("/feedback", status_code=204)
async def feedback(body: FeedbackBody, user: User = Depends(study_user)):
    """Rate a flashcard or an answer. It changes how this user's next ones are written."""

    allowed, retry_after = study_feedback_limiter.allow(user.id)

    if not allowed:
        raise too_many(retry_after, "ratings")

    await _ask(
        "RateStudyItem",
        records_pb2.RateStudyItemRequest(kind=body.kind, id=str(body.id), rating=body.rating, reason=body.reason),
        user.id,
    )

    return Response(status_code=204)


def _ids(found: list[uuid.UUID]) -> list[str]:
    return list(dict.fromkeys(str(item) for item in found))


async def _one_call(user: User) -> None:
    """Room for one call to the model: a question asked, or an answer marked."""

    allowed, retry_after = await asyncio.to_thread(study_ask_limiter.allow, user.id)

    if not allowed:
        raise too_many(retry_after, "questions")

    allowed, retry_after = await asyncio.to_thread(chat_daily_limiter.allow, user.id)

    if not allowed:
        raise too_many(retry_after, "messages today")

    await asyncio.to_thread(use_shared_ai)


@router.post("/ask", dependencies=[Depends(verified_only)])
async def ask(body: AskBody, user: User = Depends(study_user)):
    """Answer a question from the chosen documents. Text from the web or the model's own knowledge is made only
    when `extra` asks for it, and comes back apart. Counts as one of the user's daily messages."""

    await _one_call(user)

    try:
        return await chat_client.study_ask(
            user.id, body.question, _ids(body.document_ids), body.extra, body.only_extra,
            [(turn.question, turn.answer) for turn in body.earlier[-EARLIER_SENT:]],
        )
    except ChatServiceError as error:
        if error.code == grpc.StatusCode.NOT_FOUND:
            raise HTTPException(status_code=404, detail="One of the documents was not found.") from None
        if error.code == grpc.StatusCode.FAILED_PRECONDITION:
            raise HTTPException(status_code=409, detail="A document is still being prepared. Try again in a moment.") from None
        if error.code == grpc.StatusCode.INVALID_ARGUMENT:
            raise HTTPException(status_code=400, detail="That question is not valid.") from None

        raise HTTPException(status_code=503, detail="Your question could not be answered just now. Please try again.") from None


async def _made(user: User, work, what: str, down: str):
    """Runs one of the calls that ask the model several times (cards, quiz, guide). They share one tight limit."""

    allowed, retry_after = await asyncio.to_thread(study_generate_limiter.allow, user.id)

    if not allowed:
        raise too_many(retry_after, "sets of flashcards, quizzes and guides")

    await asyncio.to_thread(use_shared_ai)

    try:
        return await work()
    except ChatServiceError as error:
        if error.code == grpc.StatusCode.NOT_FOUND:
            raise HTTPException(status_code=404, detail="Those documents were not found, or have too little text.") from None
        if error.code == grpc.StatusCode.FAILED_PRECONDITION:
            raise HTTPException(status_code=422, detail=f"Could not make {what} from these notes. Try other documents.") from None
        if error.code == grpc.StatusCode.INVALID_ARGUMENT:
            raise HTTPException(status_code=400, detail="That request is not valid.") from None

        raise HTTPException(status_code=503, detail=f"{down} could not be made just now. Please try again.") from None


@router.post("/generate", dependencies=[Depends(verified_only)])
async def generate(body: GenerateBody, user: User = Depends(study_user)):
    """Make flashcards from documents and save them."""

    return await _made(
        user, lambda: chat_client.generate_study_cards(user.id, _ids(body.document_ids), body.count, body.today.isoformat()),
        "flashcards", "Flashcards",
    )


@router.post("/quiz", dependencies=[Depends(verified_only)])
async def quiz(body: QuizBody, user: User = Depends(study_user)):
    """A quiz from documents: multiple choice, fill in the blank or short answer. Nothing is saved."""

    return await _made(user, lambda: chat_client.study_quiz(user.id, _ids(body.document_ids), body.count, body.kind), "a quiz", "The quiz")


@router.post("/quiz/mark", dependencies=[Depends(verified_only)])
async def mark(body: MarkBody, user: User = Depends(study_user)):
    """Which key points stand in a short answer. Counts as one of the user's daily messages. Nothing is saved."""

    await _one_call(user)

    try:
        return await chat_client.study_mark(user.id, body.question, body.points, body.answer)
    except ChatServiceError:
        raise HTTPException(status_code=503, detail="Your answer could not be marked just now. Tick the points you had yourself.") from None


@router.post("/guide", dependencies=[Depends(verified_only)])
async def guide(body: GuideBody, user: User = Depends(study_user)):
    """A study guide from documents. Nothing is saved."""

    return await _made(user, lambda: chat_client.study_guide(user.id, _ids(body.document_ids)), "a study guide", "The study guide")
