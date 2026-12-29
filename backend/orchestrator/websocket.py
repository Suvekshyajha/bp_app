import asyncio
import logging
import math
import os
import re
import uuid

import grpc

from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect
from sqlalchemy.orm import Session

import chat_client
from chat_client import ChatServiceError
from rate_limit import (
    chat_daily_limiter,
    chat_limiter,
    client_ip,
    global_chat_limiter,
    ping_limiter,
    ws_connect_limiter,
    ws_frame_limiter,
)

import login_cache
from database import SessionLocal
from models import User
from email_checks import VERIFY_FIRST, pending
from auth import (
    ALLOWED_ORIGINS,
    SESSION_COOKIE_NAME,
    _hash_token,
    extend_session,
    get_session_user_id,
    must_change_password,
)
from common.log import set_request_id
from spaces import NOT_FOUND as SPACE_NOT_FOUND, owned_space
import time


logger = logging.getLogger(__name__)

router = APIRouter()

# Custom close codes the frontend understands
WS_AUTH_FAILED = 4401      # no valid session: log in again
WS_ORIGIN_BLOCKED = 4403   # request came from a website we do not allow

WS_TOO_MANY = 4429         # too many connections or heartbeats: wait, then retry
DROPPED_CODES = (1006, 1012, 4001)  # 4001: WS_HEARTBEAT_TIMEOUT in chatSocket.ts

# A conversation id sent by the frontend (a UUID like "3f2a...-...")
CONVERSATION_ID_PATTERN = re.compile(r"^[A-Za-z0-9-]{8,64}$")


# Most answers one user may have in progress at once, over all connections
MAX_ACTIVE_TURNS = 3

# Most connections one user may hold open (one per browser tab)
MAX_SOCKETS_PER_USER = int(os.getenv("MAX_SOCKETS_PER_USER", "10"))


class ChatTurn:
    """One question being answered. Lets the receive loop cancel it."""

    def __init__(self):
        self.task: asyncio.Task | None = None
        self.streaming = False  # cancel only applies while tokens are flowing
        # The answer is complete and the browser has it. The turn may still
        # be working out which facts to propose, but the chat is free again.
        self.answered = False

    @property
    def running(self) -> bool:
        return self.task is not None and not self.task.done()


# The open connections of each user, each with its answers (conversation id to
# turn). Kept in this process's memory, like the rate limits, and only touched
# from the event loop.
_connections: dict[str, list[dict[str, ChatTurn]]] = {}


# An IANA zone name such as "Asia/Kathmandu"; anything else is ignored (UTC)
TIME_ZONE_PATTERN = re.compile(r"^[A-Za-z][A-Za-z0-9_+\-]*(?:/[A-Za-z0-9_+\-]+){0,2}$")


def _time_zone(value) -> str:
    return value if isinstance(value, str) and len(value) <= 64 and TIME_ZONE_PATTERN.fullmatch(value) else ""


def _answers_in_progress(user_id: str) -> int:
    return sum(
        1
        for turns in _connections.get(user_id, [])
        for turn in turns.values()
        if turn.running and not turn.answered
    )


def stop_answers(user_id: str) -> None:
    """Cancel every answer this user has running: the account is being deleted."""

    for turns in _connections.get(user_id, []):
        for turn in turns.values():
            if turn.running:
                turn.task.cancel()


# How to reach each open connection of a user, and the sends that are still on their way
_senders: dict[str, list] = {}
_telling: set[asyncio.Task] = set()


def tell_user(user_id: str, payload: dict) -> None:
    """Send this to every open chat page of the user, without waiting. On the event loop. A page that has just gone
    misses it, so it may only ever say "read again", never hold something that is nowhere else."""

    async def quietly(send) -> None:
        try:
            await asyncio.wait_for(send(payload), 10)
        except Exception:
            pass  # the connection's own loop notices that it is gone

    for send in _senders.get(user_id, []):
        task = asyncio.get_running_loop().create_task(quietly(send))
        _telling.add(task)
        task.add_done_callback(_telling.discard)


def _forget_connection(user_id: str, turns: dict) -> None:
    remaining = [t for t in _connections.get(user_id, []) if t is not turns]

    if remaining:
        _connections[user_id] = remaining
    else:
        _connections.pop(user_id, None)


# What the browser is told when the chat service reports a problem
SERVICE_ERROR_MESSAGES = {
    grpc.StatusCode.NOT_FOUND: "Conversation not found.",
    grpc.StatusCode.RESOURCE_EXHAUSTED: (
        "The assistant is busy right now. Please try again in a moment."
    ),
    grpc.StatusCode.DEADLINE_EXCEEDED: (
        "The assistant took too long to answer. Please try again."
    ),
        grpc.StatusCode.ABORTED: (
        "This message is already being answered. Please wait a moment."
    ),
    grpc.StatusCode.UNAVAILABLE: (
        "The chat service is unavailable. Please try again shortly."
    ),
    grpc.StatusCode.FAILED_PRECONDITION: (
        "A selected document is still being processed. Try again in a moment."
    ),
}

GENERIC_ERROR = "Something went wrong. Please try again."

DOCUMENT_NOT_FOUND_MESSAGE = "A selected document was not found."

# Most documents one question may search (the chat service checks this too)
MAX_DOCUMENT_IDS = 5


def service_error_text(error: ChatServiceError) -> str:
    """What the browser is told. A missing DOCUMENT is not a missing chat: the
    chat service tells them apart by the text, which starts with "Document"."""

    if error.code == grpc.StatusCode.NOT_FOUND and error.message.startswith("Document"):
        return DOCUMENT_NOT_FOUND_MESSAGE

    return SERVICE_ERROR_MESSAGES.get(error.code, GENERIC_ERROR)


def parse_document_ids(raw) -> list[str] | None:
    """The `document_ids` of a browser message: a list of at most 5 different
    UUIDs. Returns them in one canonical form with duplicates removed (nothing
    sent gives an empty list), or None if anything is wrong."""

    if raw is None:
        return []

    # A cheap cap before looping, so a huge list costs nothing
    if not isinstance(raw, list) or len(raw) > 50:
        return None

    ids: list[str] = []

    for value in raw:
        if not isinstance(value, str):
            return None

        try:
            canonical = str(uuid.UUID(value))
        except ValueError:
            return None

        if canonical not in ids:
            ids.append(canonical)

    return ids if len(ids) <= MAX_DOCUMENT_IDS else None


async def answer_question(
    send,
    turn: ChatTurn,
    user_id: str,
    conversation_id: str,
    query: str,
    user_message_id: str | None = None,
    regenerate: bool = False,
    document_ids: list[str] = (),
    web_mode: str = "",
    time_zone: str = "",
    space_id: str = "",
    temporary: bool = False,
) -> None:
    """Ask the chat service and pass what it says on to the browser.

    The service does the real work: it searches, saves, calls the model and
    saves the answer. This function only relays its events.

    Runs as its own task, so the connection keeps reading client messages
    (like "cancel") while the answer is being written. Cancelling this task
    cancels the gRPC call, and the service stops writing.
    """

    set_request_id()
    _started = time.monotonic()
    logger.info("Question started: conversation=%s documents=%d regenerate=%s", conversation_id, len(document_ids or ()), regenerate)
    results: list[dict] = []
    parts: list[str] = []
    final_answer: str | None = None
    cancelled = False

     # The idempotency key. Only passed when the browser sent one.
    extra = {"user_message_id": user_message_id} if user_message_id else {}

    if user_message_id and regenerate:
        extra["regenerate"] = True

    # Only passed when documents were chosen
    if document_ids:
        extra["document_ids"] = list(document_ids)

    # Only passed when the user switched web search on
    if web_mode:
        extra["web_mode"] = web_mode

    # Dates journal entries offered from this question
    if time_zone:
        extra["time_zone"] = time_zone

    # The space a new chat is made in, already checked to be the user's
    if space_id:
        extra["space_id"] = space_id

    if temporary:
        extra["temporary"] = True

    events = chat_client.chat(user_id, conversation_id, query, **extra)

    try:
        async for kind, value in events:

            if kind == "context":
                results = value
                turn.streaming = True  # from here on, "cancel" is allowed

            elif kind == "token":
                parts.append(value)
                await send({
                    "type": "token",
                    "content": value,
                    "conversation_id": conversation_id,
                })

            elif kind == "done":
                final_answer = value["answer"]

                # Sent at once: the facts proposal (if any) comes after it
                turn.streaming = False
                turn.answered = True
                await send({
                    "type": "done",
                    "query": query,
                    "answer": final_answer,
                    "conversation_id": conversation_id,
                    "results": results,
                    "cancelled": False,
                    "user_message_id": value.get("user_message_id"),
                    "assistant_message_id": value.get("assistant_message_id"),
                })

            elif kind == "facts_proposed":
                await send({
                    "type": "facts_proposed",
                    "conversation_id": conversation_id,
                    "proposal": value,
                })

            elif kind == "budget_card":
                await send({
                    "type": "budget_card",
                    "conversation_id": conversation_id,
                    "assistant_message_id": value["assistant_message_id"],
                    "card": value["card"],
                })

    except asyncio.CancelledError:
        if not turn.streaming:
            raise  # the connection closed before anything started

        # The user pressed stop. The service saves what was written.
        cancelled = True

    except ChatServiceError as error:
        logger.warning("Chat service error %s: %s", error.code.name, error.message)

        if turn.answered:
            return  # the answer is already shown; only the proposal failed

        await send({
            "error": service_error_text(error),
            "conversation_id": conversation_id,
        })
        return

    except Exception:
        logger.exception("Chat request failed")

        if turn.answered:
            return

        try:
            await send({"error": GENERIC_ERROR, "conversation_id": conversation_id})
        except Exception:
            pass  # the connection is gone

        return

    finally:
        turn.streaming = False
        await events.aclose()

    if turn.answered:
        return  # "done" was already sent

    answer = final_answer if final_answer is not None else "".join(parts)
    logger.info("Question answered: conversation=%s cancelled=%s chars=%d ms=%d", conversation_id, cancelled, len(final_answer or "".join(parts)), int((time.monotonic() - _started) * 1000))

    await send({
        "type": "done",
        "query": query,
        "answer": answer,
        "conversation_id": conversation_id,
        "results": results,
        "cancelled": cancelled,
    })


@router.websocket("/ws/chat")
async def chat(websocket: WebSocket):

    # 1. Accept first so the browser can read our close code.
    #    (Closing before accept() makes the browser see a bare HTTP 403.)
    await websocket.accept()

    # 2. Check which website opened this connection.
    #    The session cookie is sent automatically by the browser, so without
    #    this check a hostile website could use the visitor's login.
    origin = websocket.headers.get("origin")

    if origin and origin.rstrip("/") not in ALLOWED_ORIGINS:
        logger.warning("WebSocket rejected: origin not allowed: %s", origin[:200])
        await websocket.close(code=WS_ORIGIN_BLOCKED, reason="Origin not allowed")
        return

    # 3. Check the session cookie. Nobody is known yet, so attempts are counted per address first.
    session_token = websocket.cookies.get(SESSION_COOKIE_NAME)

    if not session_token:
        await websocket.close(code=WS_AUTH_FAILED, reason="Not logged in")
        return

    if not ws_connect_limiter.allow(client_ip(websocket))[0]:
        logger.warning("WebSocket rejected: too many connection attempts from one address")
        await websocket.close(code=WS_TOO_MANY, reason="Too many connections")
        return

    # The session for this chat's login checks. It takes a database connection
    # only while a check runs, so open chats do not use up the connections.
    db: Session = SessionLocal()

    # The reader and the answering task both send, so sends take turns
    send_lock = asyncio.Lock()

    async def send(payload: dict) -> None:
        async with send_lock:
            await websocket.send_json(payload)

    # One answer in progress per conversation, keyed by conversation id
    turns: dict[str, ChatTurn] = {}
    temporary_ids: set[str] = set()  # the temporary chats of this connection
    dropped = False
    user_id = None

    # Database work runs in a worker thread: a slow database must not stop
    # every other connection. This connection awaits each call, so its
    # database session is never used by two threads at once.
    def session_user() -> str | None:
        """The signed-in user, or None. As on the REST routes, an account whose password an
        administrator reset can do nothing here until its user has chosen a new one."""

        remembered = login_cache.user_of(_hash_token(session_token))

        if remembered:
            return remembered

        try:
            found = get_session_user_id(db, session_token)
            return None if found and must_change_password(db, found) else found
        finally:
            db.rollback()  # hold no connection or lock while waiting

    def must_confirm_email() -> bool:
        try:
            return pending(db, user_id)
        finally:
            db.rollback()

    def user_exists(wanted: str) -> bool:
        try:
            return db.query(User).filter(User.id == wanted).first() is not None
        finally:
            db.rollback()

    try:
        user_id = await asyncio.to_thread(session_user)

        if not user_id:
            logger.warning("WebSocket rejected: no valid session.")
            await websocket.close(code=WS_AUTH_FAILED, reason="Not logged in")
            return

        logger.info("WebSocket session verified for user: %s", user_id)

        if not await asyncio.to_thread(user_exists, user_id):
            logger.warning("WebSocket rejected: user does not exist.")
            await websocket.close(code=WS_AUTH_FAILED, reason="User not found")
            return

        if len(_connections.get(user_id, [])) >= MAX_SOCKETS_PER_USER:
            logger.warning("WebSocket rejected: too many connections: user=%s", user_id)
            await websocket.close(code=WS_TOO_MANY, reason="Too many connections")
            return

        _connections.setdefault(user_id, []).append(turns)
        _senders.setdefault(user_id, []).append(send)

        # 4. Default conversation id (used only if the frontend sends none)
        default_conversation_id = str(uuid.uuid5(
            uuid.NAMESPACE_DNS,
            f"day2-chat-{user_id}"
        ))

        logger.info("WebSocket connected for user: %s", user_id)

        # 5. Receive messages. The loop never waits for an answer to finish,
        #    so "cancel" gets through while tokens are streaming.
        while True:

            try:
                data = await websocket.receive_json()
                valid = True

            # A binary message has no text (KeyError); deeply nested JSON is a RecursionError
            except (ValueError, KeyError, RecursionError):
                valid = False

            if not ws_frame_limiter.allow(user_id)[0]:
                logger.warning("Too many messages on the chat connection: user=%s", user_id)
                await websocket.close(code=WS_TOO_MANY, reason="Too many messages")
                return

            if not valid:
                await send({"error": "Invalid JSON."})
                continue

            if not isinstance(data, dict):
                await send({"error": "Message must be a JSON object."})
                continue

            # Heartbeat from the browser: answer it and wait for the next message.
            # It checks the session, so an expired login is closed, but it does
            # NOT extend the session. Only real chat messages count as activity.
            if data.get("type") == "ping":
                if not ping_limiter.allow(user_id)[0]:
                    logger.warning("Too many heartbeats: user=%s", user_id)
                    await websocket.close(code=WS_TOO_MANY, reason="Too many heartbeats")
                    return

                if await asyncio.to_thread(session_user) != user_id:
                    await websocket.close(
                        code=WS_AUTH_FAILED,
                        reason="Session ended",
                    )
                    return

                await send({"type": "pong"})
                continue

            requested_id = data.get("conversation_id")

            # Which conversation is this message for? (one per "New chat")
            if requested_id is None:
                conversation_id = default_conversation_id
            elif (
                isinstance(requested_id, str)
                and CONVERSATION_ID_PATTERN.fullmatch(requested_id)
            ):
                conversation_id = requested_id
            else:
                await send({"error": "Invalid conversation id."})
                continue

            # Stop button: ends the answer being streamed for that conversation
            # and keeps what was written
            if data.get("type") == "cancel":
                target = turns.get(conversation_id)

                if target and target.running and target.streaming:
                    target.task.cancel()
                continue

            # Per-user rate limit. It counts this user's messages across all of
            # their open tabs, and runs before any database or AI work so a
            # flood of messages stays cheap. The error carries the conversation
            # id so the browser can tell which chat it belongs to.
            allowed, retry_after = await asyncio.to_thread(chat_limiter.allow, user_id)

            if not allowed:
                wait = max(1, math.ceil(retry_after))

                logger.warning("Rate limit reached for user: %s", user_id)

                await send({
                    "error": (
                        "You are sending messages too quickly. "
                        f"Please wait {wait} seconds and try again."
                    ),
                    "conversation_id": conversation_id,
                    "retry_after": wait,
                })
                continue

            # ...and a daily share, because the AI quotas are everyone's
            allowed, retry_after = await asyncio.to_thread(chat_daily_limiter.allow, user_id)

            if not allowed:
                wait = max(1, math.ceil(retry_after))

                logger.warning("Daily message limit reached for user: %s", user_id)

                await send({
                    "error": "You have reached today's message limit. Please try again later.",
                    "conversation_id": conversation_id,
                    "retry_after": wait,
                })
                continue

            # Logging out (or an expired session) ends the chat immediately
            if await asyncio.to_thread(session_user) != user_id:
                await websocket.close(
                    code=WS_AUTH_FAILED,
                    reason="Session ended",
                )
                return

            # The user is active: restart their 12 minutes. This commits, so it
            # also closes the transaction the session check above opened.
            await asyncio.to_thread(extend_session, db, session_token)

            if await asyncio.to_thread(must_confirm_email):
                await send({"error": VERIFY_FIRST, "conversation_id": conversation_id})
                continue

            query = data.get("query")

            if not isinstance(query, str) or not query.strip():
                await send({
                    "error": "A valid query is required.",
                    "conversation_id": conversation_id,
                })
                continue

            query = query.strip()
            # The id the browser gave this question. If the chat already has
            # it, the chat service deletes it and everything after it first.
            user_message_id = data.get("user_message_id")
            regenerate = data.get("regenerate") is True

            if user_message_id is not None:
                try:
                    if not isinstance(user_message_id, str):
                        raise ValueError
                    user_message_id = str(uuid.UUID(user_message_id))
                except ValueError:
                    await send({
                        "error": "Invalid message id.",
                        "conversation_id": conversation_id,
                    })
                    continue
            # Documents to search besides the chat (max 5, each a UUID)
            document_ids = parse_document_ids(data.get("document_ids"))

            if document_ids is None:
                await send({
                    "error": "Invalid document id.",
                    "conversation_id": conversation_id,
                })
                continue

            # Never guessed: a chat that was meant to be temporary must not be saved
            temporary = data.get("temporary", False)

            if not isinstance(temporary, bool):
                await send({"error": "Invalid temporary setting.", "conversation_id": conversation_id})
                continue

            # Web search is off unless the browser asks for one of these
            web_mode = data.get("web_mode") or "off"

            if web_mode not in ("off", "auto", "always"):
                await send({
                    "error": "Invalid web search setting.",
                    "conversation_id": conversation_id,
                })
                continue

            # The space a new chat is made in. Records says whether it is this user's, before anything is saved
            space_id = data.get("space_id") or None

            try:
                if space_id is not None and not isinstance(space_id, str):
                    raise HTTPException(status_code=404, detail=SPACE_NOT_FOUND)

                space_id = await owned_space(space_id, user_id)
            except HTTPException as error:
                await send({"error": error.detail, "conversation_id": conversation_id})
                continue

            # Forget answers that have finished. One that is only proposing
            # facts no longer blocks its chat (it finishes by itself).
            for key in [k for k, t in turns.items() if not t.running or t.answered]:
                del turns[key]

            # One answer at a time per conversation...
            if conversation_id in turns:
                await send({
                    "error": "A reply is already in progress in this chat.",
                    "conversation_id": conversation_id,
                })
                continue

            # ...but different conversations can answer at the same time
            if _answers_in_progress(user_id) >= MAX_ACTIVE_TURNS:
                await send({
                    "error": "Too many chats are answering at once. Wait for one to finish.",
                    "conversation_id": conversation_id,
                })
                continue

            # The daily limit of everyone together comes last: only a question that is really going to
            # be answered counts, so nobody can use it up with messages that cost nothing
            allowed, retry_after = await asyncio.to_thread(global_chat_limiter.allow, "all")

            if not allowed:
                logger.warning("Daily message limit of the whole app reached.")

                await send({
                    "error": "The app has reached today's message limit. Please try again tomorrow.",
                    "conversation_id": conversation_id,
                    "retry_after": max(1, math.ceil(retry_after)),
                })
                continue

            turn = ChatTurn()
            turns[conversation_id] = turn
            turn.task = asyncio.create_task(
                answer_question(
                    send,
                    turn,
                    user_id,
                    conversation_id,
                    query,
                    user_message_id,
                    regenerate,
                    document_ids,
                    "" if web_mode == "off" else web_mode,
                    _time_zone(data.get("time_zone")),
                    space_id or "",
                    temporary,
                )
            )

            if temporary:
                temporary_ids.add(conversation_id)

    except WebSocketDisconnect as gone:
        # The network failed, or the browser gave up on a silent connection: the page is still open and connects again
        dropped = gone.code in DROPPED_CODES
        logger.info("WebSocket connection closed.")

    except Exception:
        logger.exception("WebSocket connection failed.")

    finally:
        # Browser left: stop every answer still being written
        running = [t.task for t in turns.values() if t.running]

        for task in running:
            task.cancel()

        if running:
            await asyncio.gather(*running, return_exceptions=True)

        # The page was closed or left: what was said in its temporary chats goes now, not in an hour
        if temporary_ids and not dropped:
            gone_wrong = [one for one in await asyncio.gather(
                *(chat_client.forget_temporary(user_id, one) for one in temporary_ids), return_exceptions=True,
            ) if isinstance(one, Exception)]

            if gone_wrong:
                logger.warning("Could not close %d temporary chat(s); they end by themselves", len(gone_wrong))

        if user_id:
            _forget_connection(user_id, turns)
            _senders[user_id] = [one for one in _senders.get(user_id, []) if one is not send]

            if not _senders[user_id]:
                del _senders[user_id]

        db.close()