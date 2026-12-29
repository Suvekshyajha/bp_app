"""Deleting an account, for good.

At once, in one transaction: a mark in account_deletions, the name and address in `users` replaced, and every other
row of the user here removed. Nobody can log in to it from that moment, and the address is free again.

Then, in the background: the other three services erase the user (each call is safe to repeat). RESWEEP later they do
it once more, for what was still being written when the first pass ran (an answer, an upload), and only then the
user row and the mark go. A service that is down is tried again every CHECK_SECONDS, also after a restart: the mark
is what remembers it. Nothing here logs a name or an address.
"""

import asyncio
import logging
from datetime import timedelta

from sqlalchemy.orm import Session

import chat_client
import ingest_client
import login_cache
import records_client
import records_pb2
import tickets
import websocket
from auth import DUMMY_PASSWORD_HASH, _now
from database import Base, SessionLocal
from models import AccountDeletion, AdminUser, User

logger = logging.getLogger(__name__)

CHECK_SECONDS = 60
RESWEEP = timedelta(minutes=15)  # longer than a request, a relay ticket (12 minutes) or an upload lives


class OnlyAdministrator(Exception):
    """Nobody could manage the accounts any more."""


def owned_tables() -> list:
    """(model, column that names the user) of every table here except `users` and the mark itself."""

    return [
        (mapper.class_, mapper.columns.get("user_id") if "user_id" in mapper.columns else mapper.columns["admin_id"])
        for mapper in Base.registry.mappers if mapper.class_ not in (User, AccountDeletion)
    ]


def _remove_rows(db: Session, user_id: str) -> None:
    for model, owner in owned_tables():
        db.query(model).filter(owner == user_id).delete(synchronize_session=False)


def begin(db: Session, user: User) -> None:
    """The part that must not half happen. Raises OnlyAdministrator, and then nothing has changed."""

    admins = {row[0] for row in db.query(AdminUser.user_id).all()}

    if admins == {user.id}:
        raise OnlyAdministrator

    user_id = user.id

    if db.get(AccountDeletion, user_id) is None:
        db.add(AccountDeletion(user_id=user_id, requested_at=_now()))

    user.username = "Deleted account"
    user.email = f"{user_id}@deleted.invalid"  # ".invalid" can never be a real address
    user.password_hash = DUMMY_PASSWORD_HASH
    db.flush()
    _remove_rows(db, user_id)
    db.commit()
    login_cache.end_user(user_id)
    logger.info("Account deletion started: user=%s", user_id)


def stop_running(user_id: str) -> None:
    """End what the user still has going on. On the event loop."""

    websocket.stop_answers(user_id)
    tickets.drop_user(user_id)
    _wake.set()


async def erase_everywhere(user_id: str) -> bool:
    """Ask all three services; one that is down does not keep the others from doing it. True when all did."""

    results = await asyncio.gather(
        ingest_client.erase_user(user_id),
        chat_client.erase_user(user_id),
        records_client.ask("EraseUser", records_pb2.UserRequest(), user_id),
        return_exceptions=True,
    )
    failed = [
        name for name, result in zip(("documents", "chats", "records"), results) if isinstance(result, BaseException)
    ]

    if failed:
        logger.warning("Account deletion: %s not reachable, it will be tried again: user=%s", ", ".join(failed), user_id)

    return not failed


def _waiting() -> list[tuple]:
    with SessionLocal() as db:
        return [(row.user_id, row.erased_at) for row in db.query(AccountDeletion).order_by(AccountDeletion.requested_at)]


def _erased_once(user_id: str) -> None:
    with SessionLocal() as db:
        db.get(AccountDeletion, user_id).erased_at = _now()
        db.commit()


def _finish(user_id: str) -> None:
    with SessionLocal() as db:
        _remove_rows(db, user_id)
        db.query(AccountDeletion).filter(AccountDeletion.user_id == user_id).delete()
        db.query(User).filter(User.id == user_id).delete()
        db.commit()

    logger.info("Account deletion finished: user=%s", user_id)


async def step() -> None:
    """Take every deletion that is waiting as far as it can go now."""

    for user_id, erased_at in await asyncio.to_thread(_waiting):
        try:
            if erased_at is None:
                if await erase_everywhere(user_id):
                    await asyncio.to_thread(_erased_once, user_id)
            elif _now() - erased_at >= RESWEEP and await erase_everywhere(user_id):
                await asyncio.to_thread(_finish, user_id)
        except Exception:  # one account must not keep the others waiting
            logger.exception("Account deletion failed, it will be tried again: user=%s", user_id)


_wake = asyncio.Event()
_task: asyncio.Task | None = None


async def _work() -> None:
    while True:
        _wake.clear()

        try:
            await step()
        except Exception:
            logger.exception("Account deletions could not be read")

        try:
            await asyncio.wait_for(_wake.wait(), CHECK_SECONDS)
        except TimeoutError:
            pass


def start() -> None:
    global _task, _wake
    _wake = asyncio.Event()  # belongs to the loop that is running now
    _task = asyncio.create_task(_work())


async def stop() -> None:
    global _task

    if _task is not None:
        _task.cancel()
        await asyncio.gather(_task, return_exceptions=True)
        _task = None
