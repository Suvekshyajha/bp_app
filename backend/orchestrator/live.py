"""Tells the other orchestrators that something changed for a user (Redis Pub/Sub), so a page connected to any of
them hears of it.

What is sent: which process it is from, the user id and one word of KINDS, never a text. It is a hint that may get
lost: without Redis only the pages of this process hear of it, and the others see the change when they read next.
"""

import asyncio
import json
import logging

import redis.asyncio

import redis_store
import tickets
import websocket

logger = logging.getLogger(__name__)

CHANNEL = "live"
STOP = "stop"  # the account is being deleted: end what is running
KINDS = {"tracker_changed", "reminders_changed", STOP}
LONGEST_WAIT_SECONDS = 30

_task: asyncio.Task | None = None
_sending: set[asyncio.Task] = set()


def _here(user_id: str, kind: str) -> None:
    if kind == STOP:
        websocket.stop_answers(user_id)
        tickets.drop_user(user_id)
    else:
        websocket.tell_user(user_id, {"type": kind})


def tell(user_id: str, kind: str) -> None:
    """Here at once, and in the other processes a moment later. On the event loop; never waits."""

    assert kind in KINDS
    _here(user_id, kind)

    if redis_store.url():
        text = json.dumps({"from": tickets.INSTANCE, "user": user_id, "kind": kind})
        task = asyncio.get_running_loop().create_task(
            asyncio.to_thread(redis_store.call, "live_send", lambda client: client.publish(CHANNEL, text))
        )
        _sending.add(task)
        task.add_done_callback(_sending.discard)


def _heard(data) -> None:
    try:
        message = json.loads(data)
        sender, user_id, kind = message["from"], message["user"], message["kind"]
    except (ValueError, KeyError, TypeError):
        return

    if sender != tickets.INSTANCE and isinstance(user_id, str) and isinstance(kind, str) and kind in KINDS:
        _here(user_id, kind)


def _connect(address: str):
    return redis.asyncio.Redis.from_url(address, socket_connect_timeout=2, health_check_interval=30)


async def _listen(address: str, connected) -> None:
    async with _connect(address) as client, client.pubsub(ignore_subscribe_messages=True) as channel:
        await channel.subscribe(CHANNEL)
        connected()

        while True:
            # The timeout lets the client check now and then that the connection still lives
            message = await channel.get_message(timeout=15)

            if message is not None:
                _heard(message["data"])


async def run() -> None:
    wait = 1

    def connected():
        nonlocal wait
        wait = 1
        logger.info("Live updates: connected to Redis.")

    while True:
        try:
            await _listen(redis_store.url(), connected)
        except Exception as error:  # the kind only: the text can hold the address
            logger.warning("Live updates from other processes stopped (%s), next try in %d s.", type(error).__name__, wait)

        await asyncio.sleep(wait)
        wait = min(wait * 2, LONGEST_WAIT_SECONDS)


def start() -> None:
    global _task

    if redis_store.url() and _task is None:
        _task = asyncio.get_running_loop().create_task(run())


async def stop() -> None:
    global _task

    if _task is not None:
        _task.cancel()
        await asyncio.gather(_task, return_exceptions=True)
        _task = None
