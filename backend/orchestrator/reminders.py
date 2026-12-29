"""The reminder endpoints, and what happens when one goes off (timed_work.py calls `send_due` each minute).

Reminders live in the records service. The user id is always the session's. Nothing here logs a reminder's text.
"""

import asyncio
import logging
import uuid
from datetime import date, datetime, timezone
from typing import Annotated, Literal

import grpc
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, StringConstraints, field_validator
from sqlalchemy.orm import Session

import database
import email_checks
import mailer
import records_client
import records_pb2
import websocket
from auth import get_current_user, is_blocked
from database import get_db
from models import User
from rate_limit import reminders_limiter, too_many

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/reminders", tags=["reminders"])

NOT_FOUND = "Reminder not found."
UNAVAILABLE = "Reminders are unavailable. Please try again."
NO_MAIL = "Reminders by email are not available for this account."

# What records says no to that the user can put right: its own fixed text is shown
_REFUSED = {
    grpc.StatusCode.RESOURCE_EXHAUSTED: 409,
    grpc.StatusCode.FAILED_PRECONDITION: 422,
    grpc.StatusCode.INVALID_ARGUMENT: 422,
}


class ReminderBody(BaseModel):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
    day: date
    time: Annotated[str, StringConstraints(pattern=r"^([01][0-9]|2[0-3]):[0-5][0-9]$")]  # \d takes digits of any script
    zone: Annotated[str, StringConstraints(max_length=64)]
    repeat: Literal["none", "daily", "weekly", "monthly"] = "none"
    email: bool = False


class SeenBody(BaseModel):
    due_at: datetime  # the time the user saw: one that went off again since stays in the bell

    @field_validator("due_at")
    @classmethod
    def _a_time_that_can_be(cls, value: datetime) -> datetime:
        # At the very ends of the calendar a change of time zone overflows
        if not 2000 <= value.year <= 2200:
            raise ValueError("not a time a reminder can have")

        return value


def reminders_user(user: User = Depends(get_current_user)) -> User:
    allowed, retry_after = reminders_limiter.allow(user.id)

    if not allowed:
        raise too_many(retry_after, "reminder requests")

    return user


def may_mail(db: Session, user_id: str) -> bool:
    """Only to an address its owner has confirmed: else anyone could sign up with a stranger's address and have
    this app write to them, in their own words and every day."""

    return mailer.configured() and email_checks.enabled() and not email_checks.pending(db, user_id)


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


def _when(item, name: str) -> str | None:
    return getattr(item, name).ToDatetime(tzinfo=timezone.utc).isoformat() if item.HasField(name) else None


def _reminder(item) -> dict:
    return {
        "id": item.id, "text": item.text, "day": item.day, "time": item.time, "zone": item.zone, "repeat": item.repeat,
        "email": item.email, "next_at": _when(item, "next_at"), "due_at": _when(item, "due_at"),
        "late": item.late, "seen": item.seen,
    }


@router.get("")
async def list_reminders(user: User = Depends(reminders_user), db: Session = Depends(get_db)):
    found = await _ask("ListReminders", records_pb2.UserRequest(), user.id)

    return {
        "reminders": [_reminder(item) for item in found.reminders],
        "email_available": await asyncio.to_thread(may_mail, db, user.id),
    }


@router.put("/{reminder_id}")
async def save_reminder(
    reminder_id: uuid.UUID, body: ReminderBody, user: User = Depends(reminders_user), db: Session = Depends(get_db),
):
    if body.email and not await asyncio.to_thread(may_mail, db, user.id):
        raise HTTPException(status_code=422, detail=NO_MAIL)

    saved = await _ask("SaveReminder", records_pb2.SaveReminderRequest(
        id=str(reminder_id), text=body.text, day=body.day.isoformat(), time=body.time, zone=body.zone,
        repeat=body.repeat, email=body.email,
    ), user.id)
    websocket.tell_user(user.id, {"type": "reminders_changed"})

    return _reminder(saved)


@router.delete("/{reminder_id}", status_code=204)
async def delete_reminder(reminder_id: uuid.UUID, user: User = Depends(reminders_user)):
    if not (await _ask("DeleteReminder", records_pb2.RecordIdRequest(id=str(reminder_id)), user.id)).deleted:
        raise HTTPException(status_code=404, detail=NOT_FOUND)

    websocket.tell_user(user.id, {"type": "reminders_changed"})

    return Response(status_code=204)


@router.post("/{reminder_id}/seen", status_code=204)
async def see_reminder(reminder_id: uuid.UUID, body: SeenBody, user: User = Depends(reminders_user)):
    message = records_pb2.SeeReminderRequest(id=str(reminder_id))
    # A time with no zone would be read as this computer's
    message.due_at.FromDatetime(body.due_at if body.due_at.tzinfo else body.due_at.replace(tzinfo=timezone.utc))
    await _ask("SeeReminder", message, user.id)
    websocket.tell_user(user.id, {"type": "reminders_changed"})

    return Response(status_code=204)


# ---------- When a reminder goes off ----------

def _mail(user_id: str, text: str, late: bool) -> None:
    """Checked again now: since it was saved the account may have been blocked, or be on its way out."""

    with database.SessionLocal() as db:
        user = db.get(User, user_id)

        if user is None or is_blocked(db, user_id) or not may_mail(db, user_id):
            return

        address = user.email

    mailer.send_reminder(address, text, late)


MAX_ROUNDS = 50  # of a small batch each; what is left waits for the next minute


async def send_due() -> int:
    """Claim what is due and tell its users. A claimed one is never sent again: if this process ends right here
    it is still in the bell, which reads the records service. Returns how many went off."""

    count = 0

    for _ in range(MAX_ROUNDS):
        due = (await records_client.ask("ClaimDueReminders", records_pb2.ClaimDueRequest(), "")).reminders

        if not due:
            break

        await _tell(due)
        count += len(due)

    return count


async def _tell(due) -> None:
    # Without the text: the page reads the list again, over the route that checks who is asking
    for user_id in {item.user_id for item in due}:
        websocket.tell_user(user_id, {"type": "reminders_changed"})

    for item in due:
        if item.email and item.text:
            try:
                await asyncio.to_thread(_mail, item.user_id, item.text, item.late)
            except Exception:  # one user's mail must not cost the others theirs
                logger.exception("A reminder mail could not be prepared")

