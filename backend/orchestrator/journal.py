"""The journal endpoints. The entries live in the chat service; these check who
is asking (the session cookie) and pass the request on. The user id is always
the session's."""

import asyncio
import uuid
from datetime import date
from datetime import timedelta
from typing import Annotated, Literal

import grpc
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field, StringConstraints

import chat_client
from email_checks import verified_only
from auth import get_current_user
from chat_client import ChatServiceError
from models import User
from rate_limit import journal_limiter, journal_summary_limiter, memory_search_limiter, too_many, use_shared_ai
from spaces import SpaceChoice, move_item, within

router = APIRouter(prefix="/journal", tags=["journal"])


class Entry(BaseModel):
    title: str = Field("", max_length=200)
    content: str = Field("", max_length=10_000)
    entry_date: date
    mood: int | None = Field(None, ge=1, le=5)  # how the user felt; none given = None
    tags: list[Annotated[str, StringConstraints(max_length=30)]] = Field(default_factory=list, max_length=5)
    space_id: str = ""  # the space a new entry is made in; one that exists keeps its own

# The longest stretch the calendar and the mood chart may ask for
MAX_DAYS_SPAN = 800


class SummaryRequest(BaseModel):
    """What to summarize: one entry, or the entries in some dates and on a topic."""

    entry_id: str = ""
    date_from: date | None = None
    date_to: date | None = None
    topic: str = Field("", max_length=100)
    space_id: str = ""  # only the entries of this space


def journal_user(user: User = Depends(get_current_user)) -> User:
    allowed, retry_after = journal_limiter.allow(user.id)

    if not allowed:
        raise too_many(retry_after, "journal requests")

    return user


def _checked_id(entry_id: str) -> str:
    try:
        return str(uuid.UUID(entry_id))
    except ValueError:
        raise HTTPException(status_code=404, detail="Entry not found.") from None


def _error(error: ChatServiceError) -> HTTPException:
    if error.code == grpc.StatusCode.NOT_FOUND:
        return HTTPException(status_code=404, detail="Entry not found.")
    if error.code == grpc.StatusCode.INVALID_ARGUMENT:
        return HTTPException(status_code=400, detail="The entry or its date is not valid.")
    if error.code == grpc.StatusCode.RESOURCE_EXHAUSTED:
        return HTTPException(status_code=409, detail=error.message or "The journal is full.")
    return HTTPException(status_code=503, detail="The journal is unavailable. Please try again.")


@router.get("")
async def list_entries(
    q: str = Query("", max_length=100),
    date_from: date | None = Query(None, alias="from"),
    date_to: date | None = Query(None, alias="to"),
    limit: int = Query(5, ge=1, le=1000),
    mode: Literal["keyword", "topic"] = Query("keyword"),
    mood: int | None = Query(None, ge=1, le=5),
    tag: str = Query("", max_length=30),
    space_id: str = "",
    user: User = Depends(journal_user),
):
    """`mode=topic` finds entries by meaning; that asks the embedding service,
    so it has the same tighter limit as searching memories."""

    space = await within(space_id, user)
    topic = mode == "topic" and bool(q.strip())

    if topic:
        allowed, retry_after = await asyncio.to_thread(memory_search_limiter.allow, user.id)

        if not allowed:
            raise too_many(retry_after, "topic searches")

    try:
        return await chat_client.list_journal(
            user.id, q,
            date_from.isoformat() if date_from else "",
            date_to.isoformat() if date_to else "",
            limit,
            **({"topic": True} if topic else {}),
            **({"mood": mood} if mood else {}),
            **({"tag": tag.strip()} if tag.strip() else {}),
            **space,
        )
    except ChatServiceError as error:
        raise _error(error) from None


@router.post("/summary", dependencies=[Depends(verified_only)])
async def summarize(request: SummaryRequest, user: User = Depends(journal_user)):
    """A short summary written from the chosen entries only. It asks the model,
    so it has its own, tighter limit."""

    entry_id = _checked_id(request.entry_id) if request.entry_id else ""
    topic = " ".join(request.topic.split())

    if not (entry_id or request.date_from or request.date_to or topic):
        raise HTTPException(status_code=400, detail="Choose an entry, dates or a topic to summarize.")

    space = await within(request.space_id, user)

    allowed, retry_after = await asyncio.to_thread(journal_summary_limiter.allow, user.id)

    if not allowed:
        raise too_many(retry_after, "journal summaries")

    await asyncio.to_thread(use_shared_ai)

    try:
        return await chat_client.summarize_journal(
            user.id, entry_id,
            request.date_from.isoformat() if request.date_from else "",
            request.date_to.isoformat() if request.date_to else "",
            topic, **space,
        )
    except ChatServiceError as error:
        raise _error(error) from None


@router.get("/days")
async def days(
    date_from: date = Query(alias="from"),
    date_to: date = Query(alias="to"),
    space_id: str = "",
    user: User = Depends(journal_user),
):
    """The days that have entries, with how many and the day's average mood:
    for the calendar, the streak and the mood chart. No text is read."""

    if date_to < date_from or date_to - date_from > timedelta(days=MAX_DAYS_SPAN):
        raise HTTPException(status_code=400, detail="Choose a shorter stretch of days.")

    space = await within(space_id, user)

    try:
        return {"days": await chat_client.journal_days(user.id, date_from.isoformat(), date_to.isoformat(), **space)}
    except ChatServiceError as error:
        raise _error(error) from None


@router.get("/{entry_id}")
async def get_entry(entry_id: str, user: User = Depends(journal_user)):
    entry_id = _checked_id(entry_id)

    try:
        return await chat_client.get_journal(user.id, entry_id)
    except ChatServiceError as error:
        raise _error(error) from None


@router.put("/{entry_id}", dependencies=[Depends(verified_only)])
async def save_entry(entry_id: str, entry: Entry, user: User = Depends(journal_user)):
    """Create or change an entry. The browser chooses the id, so a repeated
    save never makes a second one."""

    entry_id = _checked_id(entry_id)
    space = await within(entry.space_id, user)

    try:
        return await chat_client.save_journal(
            user.id, entry_id, entry.title, entry.content, entry.entry_date.isoformat(),
            **({"mood": entry.mood} if entry.mood else {}),
            **({"tags": entry.tags} if entry.tags else {}),
            **space,
        )
    except ChatServiceError as error:
        raise _error(error) from None


@router.put("/{entry_id}/space")
async def move_entry(entry_id: str, body: SpaceChoice, user: User = Depends(journal_user)):
    return await move_item("MoveJournalEntry", _checked_id(entry_id), body, user)


@router.delete("/{entry_id}", status_code=204)
async def delete_entry(entry_id: str, user: User = Depends(journal_user)):
    entry_id = _checked_id(entry_id)

    try:
        await chat_client.delete_journal(user.id, entry_id)
    except ChatServiceError as error:
        raise _error(error) from None

    return Response(status_code=204)
