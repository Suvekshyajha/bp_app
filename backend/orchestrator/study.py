"""The study endpoints. The cards live in the records service and the questions are made by the chat service
(from a document, with the model); these check who is asking (the session cookie) and pass the request on.
The user id is always the session's. Nothing here reads or logs a card's text."""

import uuid
from datetime import date
from typing import Literal

import grpc
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field

import chat_client
import records_client
import records_pb2
from auth import get_current_user
from chat_client import ChatServiceError
from models import User
from rate_limit import study_generate_limiter, study_limiter, too_many, use_shared_ai

router = APIRouter(prefix="/study", tags=["study"])


class ReviewBody(BaseModel):
    grade: Literal["again", "good", "easy"]
    today: date          # the browser's calendar day; records refuses a day far from the server's


class GenerateBody(BaseModel):
    count: int = Field(10, ge=1, le=20)
    today: date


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
    }


def _counts(item) -> dict:
    return {"total": item.total, "due": item.due, "new": item.new, "reviewed_today": item.reviewed_today}


async def _ask(method: str, message, user_id: str):
    try:
        return await records_client.ask(method, message, user_id)
    except (records_client.RecordsRefused, records_client.RecordsDown) as error:
        raise _records_error(error) from None


@router.get("/cards/due")
async def due_cards(today: date, limit: int = Query(20, ge=1, le=50), user: User = Depends(study_user)):
    """Cards due on or before `today`, most overdue first, with the counts for the page header."""

    day = today.isoformat()
    cards = await _ask("DueStudyCards", records_pb2.DueStudyCardsRequest(today=day, limit=limit), user.id)
    counts = await _ask("StudyCounts", records_pb2.StudyCountsRequest(today=day), user.id)

    return {"cards": [_card(item) for item in cards.cards], "counts": _counts(counts)}


@router.get("/counts")
async def counts(today: date, user: User = Depends(study_user)):
    found = await _ask("StudyCounts", records_pb2.StudyCountsRequest(today=today.isoformat()), user.id)

    return _counts(found)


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


@router.get("/documents/{document_id}/cards")
async def document_cards(document_id: str, user: User = Depends(study_user)):
    document_id = _checked_id(document_id, "Document")
    found = await _ask(
        "ListStudyCards", records_pb2.ListStudyCardsRequest(document_id=document_id, limit=200), user.id,
    )

    return {"cards": [_card(item) for item in found.cards]}


@router.post("/documents/{document_id}/generate")
async def generate(document_id: str, body: GenerateBody, user: User = Depends(study_user)):
    """Make questions from a document. Asks the model several times, so it has a tighter limit."""

    document_id = _checked_id(document_id, "Document")
    allowed, retry_after = study_generate_limiter.allow(user.id)

    if not allowed:
        raise too_many(retry_after, "question sets")

    use_shared_ai()

    try:
        return await chat_client.generate_study_cards(user.id, document_id, body.count, body.today.isoformat())
    except ChatServiceError as error:
        if error.code == grpc.StatusCode.NOT_FOUND:
            raise HTTPException(status_code=404, detail="That document was not found, or it has too little text.") from None
        if error.code == grpc.StatusCode.FAILED_PRECONDITION:
            raise HTTPException(status_code=422, detail="Could not make questions from this document.") from None
        if error.code == grpc.StatusCode.INVALID_ARGUMENT:
            raise HTTPException(status_code=400, detail="That request is not valid.") from None

        raise HTTPException(status_code=503, detail="Questions could not be made just now. Please try again.") from None
