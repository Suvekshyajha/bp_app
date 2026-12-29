"""Sending the context, saving the question, and writing and saving the
answer (the generate node)."""

import asyncio
import logging
import os
import re
import time

import chat_title
import citations
import doc_retrieval
import repository
import summary
import tracker_lists
import tracker_parse
from llm import stream_response
from turn import care, shared
from turn.jobs import _jobs, _spawn
from turn.memory import _index
from turn.replay import answer_id_for
from turn.shared import DOC_FIELDS, WEB_FIELDS, Context, Done, Token, TurnState, _logged

logger = logging.getLogger("turn")

# Token coalescing (optional, OFF by default). 0 = every token goes out the moment
# the model writes it. With a value such as 25, tokens that arrive faster than one
# per 25 ms are sent together, which lowers the message rate. The first token is
# never delayed. Turn it on only if the message rate is a measured problem.
TOKEN_COALESCE_MS = int(os.getenv("TOKEN_COALESCE_MS", "0"))


def context_for_storage(results: list[dict]) -> list[dict]:
    """The related messages and document excerpts in the shape kept with the answer."""

    saved = []

    for item in results:
        payload = item.get("payload") or {}

        entry = {
            "id": item["id"],
            "score": item["score"],
            "role": payload.get("role"),
            "content": payload.get("content", ""),
            "timestamp": payload.get("timestamp"),
        }

        # Excerpts keep their file name and place, so the sources of an old
        # answer still show after a reload
        if payload.get("document_id"):
            for key in DOC_FIELDS:
                entry[key] = payload.get(key)
        elif payload.get("url"):
            for key in WEB_FIELDS:
                entry[key] = payload.get(key)

        saved.append(entry)

    return saved



async def _save_answer(
    user_id: str,
    conversation_id: str,
    answer: str,
    results: list[dict],
    message_id: str | None = None,
) -> str:
    """Save the answer (with the context it used), then index it in the background."""

    if not answer:
        return ""

    message_id = await asyncio.to_thread(
        repository.add_message,
        conversation_id,
        "assistant",
        answer,
        context_for_storage(results),
        message_id,
    )
    _spawn(_index(user_id, conversation_id, "assistant", answer, message_id))

    return message_id


@_logged("emit_context")
async def node_emit_context(state: TurnState) -> dict:
    """Send the Context event (chat messages first, then document excerpts)."""

    results = (
        (state.get("chat_results") or [])
        + (state.get("doc_results") or [])
        + (state.get("web_results") or [])
    )

    shared._writer()(Context(results))

    return {"results": results}


async def _attachments(user_id: str, document_ids: list[str]) -> list[dict]:
    """The chosen documents with their file names, to show with the question.
    The names come from the user's own documents, never from the browser.
    A failure only means the question is shown without them."""

    if not document_ids:
        return []

    try:
        async with _jobs:
            names = await asyncio.to_thread(
                doc_retrieval.document_names, user_id, list(document_ids)
            )
    except Exception as error:
        logger.warning("Could not read the attached document names (%s)", type(error).__name__)
        return []

    return [
        {"document_id": document_id, "filename": names[document_id]}
        for document_id in document_ids
        if document_id in names
    ]


@_logged("save_question")
async def node_save_question(state: TurnState) -> dict:
    """Save the question, then index it in the background.

    Runs after both searches, so the question cannot retrieve itself.
    """

    user_message_id = state.get("user_message_id")
    extra = {"message_id": user_message_id} if user_message_id else {}

    attachments = await _attachments(state["user_id"], state.get("document_ids") or [])

    if attachments:
        extra["attachments"] = attachments

    user_message_id = await asyncio.to_thread(
        repository.add_message,
        state["conversation_id"],
        "user",
        state["query"],
        **extra,
    )
    _spawn(
        _index(
            state["user_id"],
            state["conversation_id"],
            "user",
            state["query"],
            user_message_id,
        )
    )

    return {"user_message_id": user_message_id}


class _TokenSender:
    """Sends tokens to the caller, optionally merging bursts (TOKEN_COALESCE_MS).

    Window 0 (the default): every token is written at once, exactly as before.

    Window above 0: the FIRST token, and any token that follows a quiet moment,
    goes out at once. Tokens that arrive faster than one per window are held
    and sent together. Held text never waits for the next token: a timer sends
    it when the window ends, and flush() sends it at the end of the answer, when
    the turn is stopped, or when the model fails.
    """

    def __init__(self, write, window: float, loop):
        self._write = write
        self._window = window
        self._loop = loop
        self._held = ""
        self._timer = None
        self._last = None  # when something was last sent

    def add(self, text: str) -> None:
        if self._window <= 0:
            self._write(Token(text))
            return

        now = self._loop.time()

        if not self._held and (self._last is None or now - self._last >= self._window):
            self._send(text, now)
            return

        self._held += text

        if self._timer is None:
            wait = max(0.0, self._last + self._window - now)
            self._timer = self._loop.call_later(wait, self.flush)

    def flush(self) -> None:
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None

        if self._held:
            text, self._held = self._held, ""
            self._send(text, self._loop.time())

    def _send(self, text: str, now: float) -> None:
        self._last = now
        self._write(Token(text))


def _checked(answer: str, excerpts: list[dict]) -> str:
    """The answer without citations that point at no excerpt. With no excerpts
    nothing is touched: brackets there are the user's own subject."""

    if not excerpts:
        return answer

    answer, removed = citations.remove_unreal(citations.square(answer, len(excerpts)), len(excerpts))

    if removed:
        logger.warning("Removed %d citation(s) that pointed at no excerpt", removed)

    return answer


# The model cannot save anything. When its words say it did, the app says otherwise
_CLAIM = re.compile(
    r"\b(?:confirmation|approval)\s+(?:card|box)\b[^.\n]{0,30}\b(?:will|should)\b"
    r"|\bi(?:[’']ve|[’']ll| have| will)?\s+(?:just\s+)?"
    r"(?:add(?:ed)?|saved?|updated?|deleted?|removed?|changed?|logged|log|recorded|record)\b"
    r"[^.\n]{0,80}\b(?:list|checklist|journal|tracker|expenses?|entry|record)\b",
    re.IGNORECASE,
)
NOT_DONE = (
    "Note: nothing was actually saved or changed. I could not read that as a command. "
    'Try "add milk to groceries list" or "update my journal entry: ...", or use the Tracker or Journal page.'
)


def false_claim(answer: str) -> bool:
    return bool(_CLAIM.search(answer))


async def _workout_offer(state: TurnState) -> str:
    """The fixed offer to log a workout, or "" when this message is not one."""

    if state.get("document_ids") or not tracker_parse.is_workout_visit(state["query"]):
        return ""

    try:
        names = await asyncio.to_thread(tracker_lists.workout_names, state["user_id"])
    except Exception as error:  # the offer must never break the answer
        logger.warning("Could not read the workout lists (%s)", type(error).__name__)
        return ""

    words = state["query"].casefold()
    name = next((n for n in names if n.casefold() in words), names[0] if names else "")

    return tracker_parse.workout_offer(name) if name else ""


@_logged("generate")
async def node_generate(state: TurnState) -> dict:
    """Stream the answer, save it, send Done.

    Streaming and saving are ONE node on purpose: if the user presses stop the
    graph is cancelled, and a node placed after this one would never run. The
    save sits in `finally`, shielded, so a stop still keeps what was written.
    A failed model call saves nothing. For a "risk" message it does not end in
    an error: a fixed safety reply (with the helplines) is sent instead.
    """

    write = shared._writer()
    started = time.monotonic()  # for the first_token log line

    user_id = state["user_id"]
    conversation_id = state["conversation_id"]
    user_message_id = state["user_message_id"]
    chat_results = state.get("chat_results") or []
    doc_results = state.get("doc_results") or []
    library = state.get("library") or []
    web_results = state.get("web_results") or []

    # `documents` is only passed when there are excerpts. With no document
    # chosen the model also gets the NAMES of the user's documents.
    extra_args = {"documents": doc_results} if doc_results else {}

    if web_results:
        extra_args["web_results"] = web_results

    if library:
        extra_args["available_documents"] = [d["filename"] for d in library]

    # Only passed when the message needs a different tone
    care_level = state.get("care_level") or "normal"

    if care_level != "normal":
        extra_args["care_level"] = care_level

    if state.get("summary"):
        extra_args["summary"] = state["summary"]

    if state.get("carried_summary"):
        extra_args["carried_summary"] = state["carried_summary"]

    if state.get("facts"):
        extra_args["facts"] = state["facts"]

    if state.get("empty_parts"):
        extra_args["empty_parts"] = state["empty_parts"]

    if state.get("no_document_match"):
        extra_args["no_document_match"] = True
        extra_args["documents_chosen"] = bool(state.get("document_ids"))
    elif state.get("document_ids") and doc_results:
        # The prompt then names them as the only current documents
        extra_args["documents_chosen"] = True


    # Chat messages and document excerpts go in separate arguments
    tokens = stream_response(
        state["query"], chat_results, state.get("history") or [], **extra_args
    )

    parts: list[str] = []
    failed = False
    saving: asyncio.Future | None = None
    first_token_logged = False
    sender = _TokenSender(write, TOKEN_COALESCE_MS / 1000, asyncio.get_running_loop())

    try:
        async for text in tokens:
            if not first_token_logged:
                # Once per turn, and never any text: only how long the first word took
                first_token_logged = True
                logger.info("first_token ms=%d", (time.monotonic() - started) * 1000)

            parts.append(text)
            sender.add(text)

        # Added by the app after a complete answer, for a normal message only
        offer = await _workout_offer(state) if care_level == "normal" else ""

        if offer:
            extra = f"\n\n{offer}" if parts else offer
            parts.append(extra)
            sender.add(extra)

        if care_level == "normal" and false_claim("".join(parts)):
            logger.warning("The answer claimed a change that was not made")
            parts.append(f"\n\n{NOT_DONE}")
            sender.add(f"\n\n{NOT_DONE}")

    except Exception as error:
        # The model or the network failed: nothing half-written is saved
        failed = True

        if care_level != "risk":
            raise

        # Someone at risk must not be left with only an error. Not saved, so
        # the question can be retried for a real answer.
        logger.warning(
            "Answer failed (%s); sending the fixed reply", type(error).__name__
        )
        fallback = care._with_helplines(care.RISK_FALLBACK_TEXT)

        if parts:
            fallback = f"\n\n{fallback}"

        parts.append(fallback)
        sender.add(fallback)

    finally:
        # Added by the app, not the model; kept when the user pressed stop too
        if not failed and care_level == "risk" and care.CRISIS_HELPLINE_TEXT:
            extra = f"\n\n{care.CRISIS_HELPLINE_TEXT}" if parts else care.CRISIS_HELPLINE_TEXT
            parts.append(extra)
            sender.add(extra)

        sender.flush()  # held text (coalescing on) goes out before Done, or before the error
        await tokens.aclose()

        # Runs on normal completion AND when the caller cancelled. Shielded, so
        # a second cancel cannot interrupt the save.
        if not failed:
            saving = asyncio.ensure_future(
                _save_answer(
                    user_id,
                    conversation_id,
                    _checked("".join(parts), doc_results + web_results),
                    chat_results + doc_results + web_results,  # citations are saved with the answer
                    answer_id_for(user_message_id),
                )
            )
            await asyncio.shield(saving)

    answer = _checked("".join(parts), doc_results + web_results)
    assistant_message_id = saving.result() if saving else ""

    # Fold old turns into the chat summary, in the background (no latency)
    if assistant_message_id:
        _spawn(summary.update_summary(conversation_id))
        _spawn(chat_title.update(state["user_id"], conversation_id))

    write(
        Done(
            user_message_id=user_message_id,
            assistant_message_id=assistant_message_id,
            answer=answer,
        )
    )

    return {"answer": answer, "assistant_message_id": assistant_message_id}
