"""The Tracker endpoints. The records live in the chat service; these
check who is asking (the session cookie) and pass the request on. The user id
is always the session's. Totals are added up by the chat service, from the
saved records."""

import asyncio
import uuid
from datetime import date

import grpc
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from typing import Literal

from pydantic import BaseModel, Field, StrictBool, model_validator

import chat_client
from email_checks import verified_only
from auth import get_current_user
from chat_client import ChatServiceError
from models import User
from rate_limit import records_limiter, spending_types_limiter, too_many, use_shared_ai
from spaces import SpaceChoice, move_item, within

router = APIRouter(prefix="/records", tags=["records"])


class Record(BaseModel):
    # A plain positive number as text, up to 2 decimals: the chat service checks it again
    amount: str = Field(pattern=r"^\d{1,10}(\.\d{1,2})?$")
    unit: str = Field("", max_length=20)
    category: str = Field(min_length=1, max_length=40)
    entry_date: date
    list_id: uuid.UUID | None = None  # one of the user's lists; none = the default list
    # Workout lists only: the chat service checks them again
    sets: int | None = Field(None, ge=1, le=999)
    reps: int | None = Field(None, ge=1, le=9999)
    weight: str | None = Field(None, pattern=r"^\d{1,4}(\.\d{1,2})?$")
    weight_unit: str | None = Field(None, max_length=10)
    minutes: int | None = Field(None, ge=1, le=1440)


class NewList(BaseModel):
    name: str = Field(min_length=1, max_length=40)
    kind: Literal["spending", "workout", "habit", "total", "average", "reading"]
    checklist: bool = False  # spending lists only: items are ticked off as bought
    space_id: str = ""  # the space it is made in

    @model_validator(mode="after")
    def _checklist_is_for_spending(self):
        if self.checklist and self.kind != "spending":
            raise ValueError("Only a spending list can be a checklist.")

        return self


class Done(BaseModel):
    done: StrictBool


class ListName(BaseModel):
    name: str = Field(min_length=1, max_length=40)


def records_user(user: User = Depends(get_current_user)) -> User:
    allowed, retry_after = records_limiter.allow(user.id)

    if not allowed:
        raise too_many(retry_after, "record requests")

    return user


def _error(error: ChatServiceError) -> HTTPException:
    if error.code == grpc.StatusCode.NOT_FOUND:
        return HTTPException(status_code=404, detail="List not found." if (error.message or "").startswith("List") else "Record not found.")
    if error.code == grpc.StatusCode.INVALID_ARGUMENT:
        return HTTPException(status_code=400, detail="The record or its date is not valid.")
    if error.code == grpc.StatusCode.RESOURCE_EXHAUSTED:
        return HTTPException(status_code=409, detail=error.message or "The record list is full.")
    if error.code == grpc.StatusCode.ALREADY_EXISTS:
        return HTTPException(status_code=409, detail=error.message or "That is already saved.")
    if error.code == grpc.StatusCode.FAILED_PRECONDITION:
        return HTTPException(status_code=400, detail=error.message or "That record does not fit this list.")
    return HTTPException(status_code=503, detail="Records are unavailable. Please try again.")


def _list_error(error: ChatServiceError) -> HTTPException:
    if error.code == grpc.StatusCode.NOT_FOUND:
        return HTTPException(status_code=404, detail="List not found.")
    if error.code == grpc.StatusCode.ALREADY_EXISTS:
        return HTTPException(status_code=409, detail="You already have a list with that name.")
    if error.code == grpc.StatusCode.RESOURCE_EXHAUSTED:
        return HTTPException(status_code=409, detail=error.message or "You have the most lists allowed.")
    if error.code == grpc.StatusCode.INVALID_ARGUMENT:
        return HTTPException(status_code=400, detail=error.message or "The list is not valid.")
    if error.code == grpc.StatusCode.FAILED_PRECONDITION:
        return HTTPException(status_code=409, detail="These list types are switched off.")
    return HTTPException(status_code=503, detail="Lists are unavailable. Please try again.")


def _range(date_from: date | None, date_to: date | None) -> None:
    if date_from and date_to and date_from > date_to:
        raise HTTPException(status_code=400, detail="The start date is after the end date.")


@router.get("")
async def list_records(
    date_from: date | None = Query(None, alias="from"),
    date_to: date | None = Query(None, alias="to"),
    category: str = Query("", max_length=40),
    limit: int = Query(50, ge=1, le=1000),
    list_id: uuid.UUID | None = Query(None),
    user: User = Depends(records_user),
):
    _range(date_from, date_to)
    more = {"list_id": str(list_id)} if list_id else {}  # passed only when given

    try:
        return await chat_client.list_records(
            user.id, date_from.isoformat() if date_from else "", date_to.isoformat() if date_to else "",
            category, limit, **more,
        )
    except ChatServiceError as error:
        raise _error(error) from None


# The longest stretch Insights reads at once is 90 days
MAX_TYPES_SPAN = 100


@router.get("/types", dependencies=[Depends(verified_only)])
async def types(
    date_from: date = Query(alias="from"), date_to: date = Query(alias="to"), user: User = Depends(records_user),
):
    """What type of spending each item in these dates is. It asks the model, so it has its own, tighter limit."""

    _range(date_from, date_to)

    if (date_to - date_from).days > MAX_TYPES_SPAN:
        raise HTTPException(status_code=400, detail="Choose a shorter time.")

    allowed, retry_after = await asyncio.to_thread(spending_types_limiter.allow, user.id)

    if not allowed:
        raise too_many(retry_after, "spending requests")

    await asyncio.to_thread(use_shared_ai)

    try:
        return {"types": await chat_client.spending_types(user.id, date_from.isoformat(), date_to.isoformat())}
    except ChatServiceError as error:
        raise _error(error) from None


@router.get("/lists")
async def lists(space_id: str = "", user: User = Depends(records_user)):
    """The lists of one space, or all of them."""

    space = await within(space_id, user)

    try:
        return {"lists": await chat_client.tracker_lists(user.id, **space)}
    except ChatServiceError as error:
        raise _list_error(error) from None


@router.post("/lists", status_code=201)
async def create_list(body: NewList, user: User = Depends(records_user)):
    more = {"checklist": True} if body.checklist else {}  # passed only when asked
    more.update(await within(body.space_id, user))

    try:
        return await chat_client.create_tracker_list(user.id, body.name, body.kind, **more)
    except ChatServiceError as error:
        raise _list_error(error) from None


@router.patch("/lists/{list_id}")
async def rename_list(list_id: uuid.UUID, body: ListName, user: User = Depends(records_user)):
    try:
        return await chat_client.rename_tracker_list(user.id, str(list_id), body.name)
    except ChatServiceError as error:
        raise _list_error(error) from None


@router.put("/lists/{list_id}/space")
async def move_list(list_id: uuid.UUID, body: SpaceChoice, user: User = Depends(records_user)):
    """Put a list, with its records, in one of the user's spaces, or in none."""

    return await move_item("MoveTrackerList", str(list_id), body, user)


@router.delete("/lists/{list_id}", status_code=204)
async def delete_list(list_id: uuid.UUID, user: User = Depends(records_user)):
    """Delete a list and its records."""

    try:
        deleted = await chat_client.delete_tracker_list(user.id, str(list_id))
    except ChatServiceError as error:
        raise _list_error(error) from None

    if not deleted:
        raise HTTPException(status_code=404, detail="List not found.")

    return Response(status_code=204)


@router.delete("/lists/{list_id}/records", status_code=204)
async def clear_list(list_id: uuid.UUID, user: User = Depends(records_user)):
    """Delete every record of a list; the list stays."""

    try:
        await chat_client.clear_tracker_list(user.id, str(list_id))
    except ChatServiceError as error:
        raise _list_error(error) from None

    return Response(status_code=204)


@router.get("/totals")
async def totals(
    date_from: date = Query(..., alias="from"),
    date_to: date = Query(..., alias="to"),
    category: str = Query("", max_length=40),
    list_id: uuid.UUID | None = Query(None),
    user: User = Depends(records_user),
):
    _range(date_from, date_to)
    more = {"list_id": str(list_id)} if list_id else {}

    try:
        return {"totals": await chat_client.record_totals(
            user.id, date_from.isoformat(), date_to.isoformat(), category, **more,
        )}
    except ChatServiceError as error:
        raise _error(error) from None


@router.get("/units")
async def units(user: User = Depends(records_user)):
    try:
        return {"units": await chat_client.record_units(user.id)}
    except ChatServiceError as error:
        raise _error(error) from None


@router.put("/{record_id}")
async def save_record(record_id: uuid.UUID, record: Record, user: User = Depends(records_user)):
    """Create or change a record. The browser chooses the id, so a repeated
    save never makes a second one."""

    more = {"list_id": str(record.list_id)} if record.list_id else {}
    more.update(record.model_dump(include={"sets", "reps", "weight", "weight_unit", "minutes"}, exclude_none=True))

    try:
        return await chat_client.save_record(
            user.id, str(record_id), record.amount, record.unit, record.category, record.entry_date.isoformat(),
            **more,
        )
    except ChatServiceError as error:
        raise _error(error) from None


@router.put("/{record_id}/done")
async def set_done(record_id: uuid.UUID, body: Done, user: User = Depends(records_user)):
    """Tick a record off (or back on) in a checklist list."""

    try:
        return await chat_client.set_record_done(user.id, str(record_id), body.done)
    except ChatServiceError as error:
        raise _error(error) from None


@router.delete("/{record_id}", status_code=204)
async def delete_record(record_id: uuid.UUID, user: User = Depends(records_user)):
    try:
        deleted = await chat_client.delete_record(user.id, str(record_id))
    except ChatServiceError as error:
        raise _error(error) from None

    if not deleted:
        raise HTTPException(status_code=404, detail="Record not found.")

    return Response(status_code=204)
