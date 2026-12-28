"""Recurring expenses: rules in the records service that add a record on their days. The user id is the session's."""

import uuid
from datetime import date
from typing import Annotated, Literal

import grpc
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, StringConstraints

import records_client
import records_pb2
import websocket
from auth import get_current_user
from models import User
from rate_limit import recurring_limiter, too_many

router = APIRouter(prefix="/recurring", tags=["recurring"])

NOT_FOUND = "Recurring expense or list not found."
UNAVAILABLE = "Recurring expenses are unavailable. Please try again."

# What the user can put right: the records service's own fixed text is shown
_REFUSED = {
    grpc.StatusCode.RESOURCE_EXHAUSTED: 409,
    grpc.StatusCode.FAILED_PRECONDITION: 422,
    grpc.StatusCode.INVALID_ARGUMENT: 422,
}


class RuleBody(BaseModel):
    list_id: uuid.UUID
    amount: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=20)]
    unit: Annotated[str, StringConstraints(max_length=20)] = ""
    category: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]
    repeat: Literal["daily", "weekly", "monthly"]
    start: date
    end: date | None = None
    zone: Annotated[str, StringConstraints(max_length=64)]
    paused: bool = False


def recurring_user(user: User = Depends(get_current_user)) -> User:
    allowed, retry_after = recurring_limiter.allow(user.id)

    if not allowed:
        raise too_many(retry_after, "requests about recurring expenses")

    return user


async def _ask(method: str, message, user_id: str):
    try:
        return await records_client.ask(method, message, user_id)
    except records_client.RecordsRefused as error:
        if error.code == grpc.StatusCode.NOT_FOUND:
            raise HTTPException(status_code=404, detail=NOT_FOUND) from None
        if error.code in _REFUSED:
            raise HTTPException(
                status_code=_REFUSED[error.code], detail=error.details or "That request is not valid.",
            ) from None
    except records_client.RecordsDown:
        pass

    raise HTTPException(status_code=503, detail=UNAVAILABLE)


def _rule(item) -> dict:
    return {
        "id": item.id, "list_id": item.list_id, "amount": item.amount, "unit": item.unit, "category": item.category,
        "repeat": item.repeat, "start": item.start, "end": item.end or None, "zone": item.zone, "paused": item.paused,
        "next": item.next or None, "stopped": item.stopped,
    }


@router.get("")
async def list_rules(user: User = Depends(recurring_user)):
    found = await _ask("ListRecurring", records_pb2.UserRequest(), user.id)

    return {"rules": [_rule(item) for item in found.rules]}


@router.put("/{rule_id}")
async def save_rule(rule_id: uuid.UUID, body: RuleBody, user: User = Depends(recurring_user)):
    saved = await _ask("SaveRecurring", records_pb2.Recurring(
        id=str(rule_id), list_id=str(body.list_id), amount=body.amount, unit=body.unit, category=body.category,
        repeat=body.repeat, start=body.start.isoformat(), end=body.end.isoformat() if body.end else "",
        zone=body.zone, paused=body.paused,
    ), user.id)

    # One that starts today is there at once, not at the next minute. The rule is saved either way
    try:
        await add_due()
    except (records_client.RecordsDown, records_client.RecordsRefused):
        pass

    return _rule(saved)


@router.delete("/{rule_id}", status_code=204)
async def delete_rule(rule_id: uuid.UUID, user: User = Depends(recurring_user)):
    if not (await _ask("DeleteRecurring", records_pb2.RecordIdRequest(id=str(rule_id)), user.id)).deleted:
        raise HTTPException(status_code=404, detail=NOT_FOUND)

    return Response(status_code=204)


async def add_due() -> int:
    """Add what is due for every user (timed_work.py calls this each minute) and tell their open pages. Returns
    how many users that were."""

    changed = (await records_client.ask("AddDueRecurring", records_pb2.ClaimDueRequest(), "")).user_ids

    for user_id in changed:
        websocket.tell_user(user_id, {"type": "tracker_changed"})

    return len(changed)
