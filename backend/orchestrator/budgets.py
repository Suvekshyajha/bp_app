"""List budgets: where one stands, and ticking an item from its card in a chat.

The numbers are worked out by the chat service from the saved records. These
routes check who is asking (the session cookie) and pass the request on; the
user id is always the session's.
"""

import re
import uuid

import grpc
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, StrictBool

import chat_client
from chat_client import ChatServiceError
from models import User
from records import records_user

router = APIRouter(prefix="/budgets", tags=["budgets"])

# Same rule the WebSocket applies to conversation ids
CONVERSATION_ID = r"^[A-Za-z0-9-]{8,64}$"
CONVERSATION_ID_PATTERN = re.compile(CONVERSATION_ID)


class Tick(BaseModel):
    conversation_id: str = Field(pattern=CONVERSATION_ID)  # the chat the confirmation is added to
    done: StrictBool
    # What the item cost: a plain positive number as text. Needed to tick an item with no price yet.
    amount: str = Field("", pattern=r"^(\d{1,10}(\.\d{1,2})?)?$")
    unit: str = Field("", max_length=20)


def _error(error: ChatServiceError) -> HTTPException:
    if error.code == grpc.StatusCode.NOT_FOUND:
        return HTTPException(status_code=404, detail="Budget not found.")
    if error.code == grpc.StatusCode.INVALID_ARGUMENT:
        return HTTPException(status_code=400, detail="The price is not valid.")

    return HTTPException(status_code=503, detail="Budgets are unavailable. Please try again.")


@router.get("/{list_id}")
async def budget(list_id: uuid.UUID, user: User = Depends(records_user)):
    """The budget of one of the user's lists as it stands now."""

    try:
        return await chat_client.get_budget_status(user.id, str(list_id))
    except ChatServiceError as error:
        raise _error(error) from None


@router.post("/items/{record_id}")
async def tick_item(record_id: uuid.UUID, body: Tick, user: User = Depends(records_user)):
    """Tick or untick an item of a list that has a budget. The reply is the
    confirmation added to the chat and the budget as it stands now. The list is
    found from the item, so the path cannot name a list the item is not in."""

    try:
        return await chat_client.tick_budget_item(
            user.id, body.conversation_id, str(record_id), body.done, body.amount, body.unit,
        )
    except ChatServiceError as error:
        raise _error(error) from None
