"""The space endpoints, and the check every other route makes before it passes a space on.

A space is a name of the user's own, kept by the records service, that lists, journal entries, documents
and chats can be grouped under. The user id is always the session's. Nothing here logs a name."""

import uuid
from typing import Annotated

import grpc
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, StringConstraints

import chat_client
import ingest_client
import records_client
import records_pb2
from auth import get_current_user
from models import User
from rate_limit import spaces_limiter, too_many

router = APIRouter(prefix="/spaces", tags=["spaces"])

NOT_FOUND = "Space not found."
UNAVAILABLE = "Spaces are unavailable. Please try again."

# What records says no to that the user can put right: its own fixed text is shown
_REFUSED = {
    grpc.StatusCode.ALREADY_EXISTS: 409,
    grpc.StatusCode.RESOURCE_EXHAUSTED: 409,
    grpc.StatusCode.INVALID_ARGUMENT: 422,
}


class SpaceBody(BaseModel):
    # Only a bound on what is sent on: the records service decides what a name may be (1 to 40 characters once cleaned)
    name: Annotated[str, StringConstraints(max_length=200)]


class SpaceChoice(BaseModel):
    space_id: str | None  # null = in no space; it must be named, so an empty body changes nothing


def spaces_user(user: User = Depends(get_current_user)) -> User:
    allowed, retry_after = spaces_limiter.allow(user.id)

    if not allowed:
        raise too_many(retry_after, "space requests")

    return user


def _checked_id(value: str) -> str:
    try:
        return str(uuid.UUID(value))
    except ValueError:
        raise HTTPException(status_code=404, detail=NOT_FOUND) from None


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


async def owned_space(space_id: str | None, user_id: str) -> str | None:
    """verified_space for a caller that knows only the id of the signed-in user (the WebSocket)."""

    if not space_id:
        return None

    space_id = _checked_id(space_id)
    await _ask("GetSpace", records_pb2.SpaceIdRequest(id=space_id), user_id)

    return space_id


async def verified_space(space_id: str | None, user: User) -> str | None:
    """The space to pass on to another service: None when none was named, a 404 when it is not this user's."""

    return await owned_space(space_id, user.id)


async def move_item(method: str, item_id: str, choice: SpaceChoice, user: User) -> dict:
    """Put a list or a journal entry in one of the user's spaces, or in none. Records keeps both and checks
    both ids, and its own fixed text says which one is missing."""

    space_id = _checked_id(choice.space_id) if choice.space_id else ""

    try:
        await records_client.ask(method, records_pb2.MoveToSpaceRequest(id=item_id, space_id=space_id), user.id)
    except records_client.RecordsRefused as error:
        if error.code == grpc.StatusCode.NOT_FOUND:
            raise HTTPException(status_code=404, detail=error.details or NOT_FOUND) from None
        raise HTTPException(status_code=503, detail=UNAVAILABLE) from None
    except records_client.RecordsDown:
        raise HTTPException(status_code=503, detail=UNAVAILABLE) from None

    return {"id": item_id, "space_id": space_id}


async def within(space_id: str | None, user: User) -> dict:
    """verified_space as the argument for a chat_client call; empty when no space was named."""

    space = await verified_space(space_id, user)

    return {"space_id": space} if space else {}


def _space(item) -> dict:
    return {"id": item.id, "name": item.name}


@router.get("")
async def list_spaces(user: User = Depends(spaces_user)):
    """The user's spaces, the oldest first."""

    found = await _ask("ListSpaces", records_pb2.UserRequest(), user.id)

    return {"spaces": [_space(item) for item in found.spaces]}


@router.post("", status_code=201)
async def create_space(body: SpaceBody, user: User = Depends(spaces_user)):
    return _space(await _ask("CreateSpace", records_pb2.SpaceRequest(id=str(uuid.uuid4()), name=body.name), user.id))


@router.patch("/{space_id}")
async def rename_space(space_id: str, body: SpaceBody, user: User = Depends(spaces_user)):
    space_id = _checked_id(space_id)

    return _space(await _ask("RenameSpace", records_pb2.SpaceRequest(id=space_id, name=body.name), user.id))


@router.delete("/{space_id}", status_code=204)
async def delete_space(space_id: str, user: User = Depends(spaces_user)):
    """Delete a space. What was in it stays, in no space.

    The other services let go of it first and the space itself goes last, so when one of them cannot be
    reached the space is still there and the delete can be tried again."""

    space_id = await verified_space(_checked_id(space_id), user)

    try:
        await ingest_client.clear_space(user.id, space_id)
        await chat_client.clear_space(user.id, space_id)
    except (ingest_client.IngestError, chat_client.ChatServiceError):
        raise HTTPException(status_code=503, detail=UNAVAILABLE) from None

    found = await _ask("DeleteSpace", records_pb2.SpaceIdRequest(id=space_id), user.id)

    if not found.deleted:
        raise HTTPException(status_code=404, detail=NOT_FOUND)

    return Response(status_code=204)
