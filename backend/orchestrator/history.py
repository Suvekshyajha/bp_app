"""The sidebar list and a chat's messages.

The data lives in the chat service now. These endpoints check who is asking
(the session cookie) and pass the question on over gRPC.
"""

import asyncio
import math
from datetime import date as date_type
import re

import grpc
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field

import chat_client
from email_checks import verified_only
from auth import get_current_user
from chat_client import ChatServiceError
from models import User
from spaces import SpaceChoice, spaces_user, verified_space, within
from rate_limit import ai_write_limiter, memory_search_limiter, too_many, use_shared_ai
import logging

logger = logging.getLogger(__name__)


router = APIRouter(tags=["history"])

# Same rule the WebSocket applies to conversation ids
CONVERSATION_ID_PATTERN = re.compile(r"^[A-Za-z0-9-]{8,64}$")

CONVERSATIONS_PAGE_SIZE = 20
MESSAGES_PAGE_SIZE = 30
MAX_PAGE_SIZE = 100


def to_http_error(error: ChatServiceError) -> HTTPException:
    if error.code == grpc.StatusCode.NOT_FOUND:
        return HTTPException(status_code=404, detail="Conversation not found.")

    if error.code == grpc.StatusCode.INVALID_ARGUMENT:
        return HTTPException(status_code=400, detail="Invalid cursor.")

    if error.code == grpc.StatusCode.DEADLINE_EXCEEDED:
        return HTTPException(status_code=504, detail="The chat service took too long.")

    return HTTPException(status_code=503, detail="The chat service is unavailable.")


@router.get("/conversations")
async def list_conversations(
    limit: int = Query(CONVERSATIONS_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE),
    cursor: str | None = Query(None),
    space_id: str | None = Query(None),
    user: User = Depends(get_current_user),
):
    """The user's chats, most recently active first; with `space_id` only that space's.

    Pass the `next_cursor` of one page as `cursor` to get the next page.
    `next_cursor` is null on the last page.
    """

    space = await within(space_id, user)

    try:
        return await chat_client.list_conversations(user.id, limit, cursor, **space)
    except ChatServiceError as error:
        raise to_http_error(error)


@router.get("/conversations/{conversation_id}/messages")
async def list_messages(
    conversation_id: str,
    limit: int = Query(MESSAGES_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE),
    cursor: str | None = Query(None),
    user: User = Depends(get_current_user),
):
    """Messages of one chat, newest page first.

    Without a cursor you get the latest messages. `next_cursor` leads to the
    OLDER messages. Inside a page the messages are oldest first.
    """

    try:
        return await chat_client.list_messages(user.id, conversation_id, limit, cursor)
    except ChatServiceError as error:
        raise to_http_error(error)


@router.delete("/conversations/{conversation_id}", status_code=204)
async def delete_conversation(
    conversation_id: str,
    user: User = Depends(get_current_user),
):
    """Delete a chat for good: its messages, its saved context and its
    entries in the search index. Other browsers stop seeing it too.

    404 if the chat does not exist or belongs to someone else.
    """

    if not CONVERSATION_ID_PATTERN.fullmatch(conversation_id):
        raise HTTPException(status_code=404, detail="Conversation not found.")

    logger.info("Delete conversation: user=%s conversation=%s", user.id, conversation_id)

    try:
        await chat_client.delete_conversation(user.id, conversation_id)
    except ChatServiceError as error:
        raise to_http_error(error)

    return Response(status_code=204)


@router.put("/conversations/{conversation_id}/space")
async def move_conversation(conversation_id: str, choice: SpaceChoice, user: User = Depends(spaces_user)):
    """Put a chat in one of the user's spaces, or in none (null)."""

    if not CONVERSATION_ID_PATTERN.fullmatch(conversation_id):
        raise HTTPException(status_code=404, detail="Conversation not found.")

    space_id = await verified_space(choice.space_id, user) or ""

    try:
        await chat_client.move_conversation(user.id, conversation_id, space_id)
    except ChatServiceError as error:
        raise to_http_error(error)

    return {"id": conversation_id, "space_id": space_id}


def limited_user(user: User = Depends(get_current_user)) -> User:
    """The signed-in user, within their share of changes that cost an AI call."""

    allowed, retry_after = ai_write_limiter.allow(user.id)

    if not allowed:
        raise too_many(retry_after, "changes")

    return user


@router.post("/conversations/{conversation_id}/continue", dependencies=[Depends(verified_only)])
async def continue_conversation(
    conversation_id: str,
    user: User = Depends(limited_user),
):
    """Start a new chat that carries a summary of this one (for a chat that has
    grown long). Asking again returns the same new chat.

    404 if the chat does not exist or belongs to someone else; 503 if the
    summary could not be made (nothing is created, so it can be tried again).
    """

    if not CONVERSATION_ID_PATTERN.fullmatch(conversation_id):
        raise HTTPException(status_code=404, detail="Conversation not found.")

    logger.info("Continue conversation: user=%s conversation=%s", user.id, conversation_id)

    await asyncio.to_thread(use_shared_ai)

    try:
        return await chat_client.continue_conversation(user.id, conversation_id)
    except ChatServiceError as error:
        raise to_http_error(error)


class ForgottenRequest(BaseModel):
    forgotten: bool  # false = remember it again


@router.put("/conversations/{conversation_id}/messages/{message_id}/forgotten")
async def set_message_forgotten(
    conversation_id: str,
    message_id: str,
    data: ForgottenRequest,
    user: User = Depends(limited_user),
):
    """Make the assistant forget a question and its answer, or remember them
    again. They stay in the chat either way.

    404 if there is no such question in one of the user's chats.
    """

    if not CONVERSATION_ID_PATTERN.fullmatch(conversation_id) or not CONVERSATION_ID_PATTERN.fullmatch(message_id):
        raise HTTPException(status_code=404, detail="Message not found.")

    logger.info("Set forgotten=%s: user=%s conversation=%s", data.forgotten, user.id, conversation_id)

    try:
        ids = await chat_client.set_message_forgotten(
            user.id, conversation_id, message_id, data.forgotten
        )
    except ChatServiceError as error:
        if error.code == grpc.StatusCode.NOT_FOUND:
            raise HTTPException(status_code=404, detail="Message not found.")

        raise to_http_error(error)

    return {"message_ids": ids}


@router.get("/memories")
async def list_memories(
    limit: int = Query(CONVERSATIONS_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE),
    cursor: str | None = Query(None),
    user: User = Depends(get_current_user),
):
    """What the assistant can remember: the user's questions, newest first."""

    try:
        return await chat_client.list_memories(user.id, limit, cursor)
    except ChatServiceError as error:
        raise to_http_error(error)


class MemorySearchRequest(BaseModel):
    text: str = Field(min_length=1, max_length=4000)


# A POST, so the search text never appears in an address or an access log
@router.post("/memories/search", dependencies=[Depends(verified_only)])
async def search_memories(
    data: MemorySearchRequest,
    user: User = Depends(get_current_user),
):
    """The remembered exchanges related to a text."""

    allowed, retry_after = await asyncio.to_thread(memory_search_limiter.allow, user.id)

    if not allowed:
        wait = max(1, math.ceil(retry_after))
        raise HTTPException(
            status_code=429,
            detail=f"You are searching too quickly. Please wait {wait} seconds and try again.",
        )

    try:
        return await chat_client.list_memories(user.id, MAX_PAGE_SIZE, None, data.text)
    except ChatServiceError as error:
        raise to_http_error(error)


# ---------- Facts: what the assistant knows about the user ----------

# A fact id is a UUID
FACT_ID_PATTERN = re.compile(r"^[0-9a-fA-F-]{36}$")
MAX_FACT_CHARS = 300


class FactRequest(BaseModel):
    content: str = Field(min_length=1, max_length=MAX_FACT_CHARS)


def _fact_error(error: ChatServiceError) -> HTTPException:
    if error.code == grpc.StatusCode.NOT_FOUND:
        return HTTPException(status_code=404, detail="Fact not found.")

    if error.code == grpc.StatusCode.INVALID_ARGUMENT:
        return HTTPException(status_code=400, detail="The fact is empty or too long.")

    if error.code == grpc.StatusCode.RESOURCE_EXHAUSTED:
        return HTTPException(status_code=409, detail=error.message or "Too many facts.")

    return to_http_error(error)


@router.get("/facts")
async def list_facts(user: User = Depends(get_current_user)):
    """Everything the assistant knows about the user, newest change first,
    and the proposed facts waiting for approval."""

    try:
        return await chat_client.list_facts(user.id)
    except ChatServiceError as error:
        raise _fact_error(error)


@router.post("/facts", status_code=201, dependencies=[Depends(verified_only)])
async def create_fact(data: FactRequest, user: User = Depends(limited_user)):
    """A fact the user writes themselves."""

    try:
        return await chat_client.create_fact(user.id, data.content)
    except ChatServiceError as error:
        raise _fact_error(error)


@router.put("/facts/{fact_id}", dependencies=[Depends(verified_only)])
async def update_fact(
    fact_id: str,
    data: FactRequest,
    user: User = Depends(limited_user),
):
    """Change a fact. It then belongs to the user: forgetting the messages it
    came from no longer removes it."""

    if not FACT_ID_PATTERN.fullmatch(fact_id):
        raise HTTPException(status_code=404, detail="Fact not found.")

    try:
        return await chat_client.update_fact(user.id, fact_id, data.content)
    except ChatServiceError as error:
        raise _fact_error(error)


@router.delete("/facts/{fact_id}", status_code=204)
async def delete_fact(fact_id: str, user: User = Depends(get_current_user)):
    if not FACT_ID_PATTERN.fullmatch(fact_id):
        raise HTTPException(status_code=404, detail="Fact not found.")

    try:
        ids = await chat_client.delete_facts(user.id, [fact_id])
    except ChatServiceError as error:
        raise _fact_error(error)

    if not ids:
        raise HTTPException(status_code=404, detail="Fact not found.")

    return Response(status_code=204)


@router.delete("/facts", status_code=204)
async def delete_all_facts(user: User = Depends(get_current_user)):
    """Forget every fact about the user."""

    logger.info("Delete all facts: user=%s", user.id)

    try:
        await chat_client.delete_facts(user.id, None)
    except ChatServiceError as error:
        raise _fact_error(error)

    return Response(status_code=204)


class FactDecision(BaseModel):
    index: int = Field(ge=0, le=50)
    approve: bool
    # A fact is at most MAX_FACT_CHARS; a journal entry longer (checked per kind)
    text: str | None = Field(default=None, max_length=2000)
    title: str | None = Field(default=None, max_length=200)
    date: date_type | None = None  # journal entries and number records
    # Number records only; the retriever checks them again and keeps the proposed value if invalid
    amount: str | None = Field(default=None, max_length=20)
    unit: str | None = Field(default=None, max_length=20)
    category: str | None = Field(default=None, max_length=40)
    list_id: str | None = Field(default=None, max_length=36)
    time: str | None = Field(default=None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$")  # reminders only
    # Workout records only ("-" = cleared)
    sets: str | None = Field(default=None, max_length=5)
    reps: str | None = Field(default=None, max_length=5)
    weight: str | None = Field(default=None, max_length=10)
    weight_unit: str | None = Field(default=None, max_length=10)
    minutes: str | None = Field(default=None, max_length=5)


# Passed on only when the user changed them
_WHEN_CHANGED = {"time", "sets", "reps", "weight", "weight_unit", "minutes"}


def _decision(d: FactDecision) -> dict:
    return {
        **d.model_dump(exclude=_WHEN_CHANGED),
        **d.model_dump(include=_WHEN_CHANGED, exclude_none=True),
        "date": d.date.isoformat() if d.date else None,
    }


class ResolveRequest(BaseModel):
    decisions: list[FactDecision] = Field(max_length=20)


@router.post("/facts/proposals/{thread_id}")
async def resolve_fact_proposal(
    thread_id: str,
    data: ResolveRequest,
    user: User = Depends(limited_user),
):
    """Approve, reword or reject the facts proposed from one question.
    Nothing is saved until this is called; items left out are rejected."""

    if not FACT_ID_PATTERN.fullmatch(thread_id):
        raise HTTPException(status_code=404, detail="Proposal not found.")

    try:
        result = await chat_client.resolve_fact_proposal(
            user.id, thread_id,
            [_decision(d) for d in data.decisions],
        )
    except ChatServiceError as error:
        if error.code == grpc.StatusCode.NOT_FOUND:
            raise HTTPException(status_code=404, detail="Proposal not found.")

        raise _fact_error(error)

    return result
