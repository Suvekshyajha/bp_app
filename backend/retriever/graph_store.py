"""The checkpointer of the chat-turn graph.

Only one thing needs saved graph state: a turn paused at approve_facts,
waiting for the user to approve the proposed facts (LangGraph interrupt).
Everything else (messages, facts, summaries) already lives in SQL and Qdrant.

So the graph runs with durability="exit": the checkpointer is written once,
when a run ends or pauses, never per node or per token. While a run is live
its checkpoints sit in memory (InMemorySaver). Then run_turn either:

  - persist(thread_id): the run paused, so its checkpoints are copied into
    one encrypted SQL row (GraphThread) and dropped from memory. The pause
    survives restarts and redeploys;
  - forget(thread_id): the run finished, so its thread is deleted.

restore(thread_id) loads a paused thread back into memory to resume it.
Every question runs on its own new thread id, so no state ever carries over
from one run to the next.

The row is deleted with the question: deleting or forgetting it removes its
proposal and its thread (facts_repo.drop_sources).
"""

import base64
import json
import logging
from typing import Any

from langgraph.checkpoint.memory import InMemorySaver

from database import SessionLocal
from models import GraphThread

logger = logging.getLogger("graph_store")


# ---------- A JSON form of the saver's in-memory data ----------
# The saver keeps tuples, bytes and dicts with tuple keys, which JSON cannot
# hold directly. Each is wrapped in a one-key object; plain values stay as is.

def _encode(value: Any) -> Any:
    if isinstance(value, bytes):
        return {"b": base64.b64encode(value).decode("ascii")}

    if isinstance(value, tuple):
        return {"t": [_encode(item) for item in value]}

    if isinstance(value, list):
        return {"l": [_encode(item) for item in value]}

    if isinstance(value, dict):
        return {"d": [[_encode(k), _encode(v)] for k, v in value.items()]}

    if value is None or isinstance(value, (str, int, float, bool)):
        return value

    raise TypeError(f"Cannot store a {type(value).__name__} in a graph thread")


def _decode(value: Any) -> Any:
    if not isinstance(value, dict):
        return value

    (kind, inner), = value.items()

    if kind == "b":
        return base64.b64decode(inner)

    if kind == "t":
        return tuple(_decode(item) for item in inner)

    if kind == "l":
        return [_decode(item) for item in inner]

    if kind == "d":
        return {_decode(k): _decode(v) for k, v in inner}

    raise ValueError(f"Unknown stored value kind {kind!r}")


def mentions(value: Any, text: bytes) -> bool:
    """Whether a decoded thread holds these bytes anywhere. The state itself is packed, with its texts as they are."""

    if isinstance(value, bytes):
        return text in value

    if isinstance(value, str):
        return text in value.encode()

    if isinstance(value, dict):
        return any(mentions(key, text) or mentions(item, text) for key, item in value.items())

    return isinstance(value, (list, tuple)) and any(mentions(item, text) for item in value)


def threads_of(user_id: str) -> list[str]:
    """The stored threads whose state is of this user. The table names no user, and runs that were stopped half-way
    used to be kept without a proposal that does. Slow (it opens every thread): only for deleting an account."""

    found = []

    with SessionLocal() as db:
        for (thread_id,) in db.query(GraphThread.thread_id).all():
            try:
                raw = db.query(GraphThread.data).filter(GraphThread.thread_id == thread_id).scalar()

                if raw and mentions(_decode(json.loads(raw)), user_id.encode()):
                    found.append(thread_id)
            except Exception as error:
                # One damaged row must not stop the deletion of an account
                logger.error("A stored thread could not be read (%s)", type(error).__name__)

    return found


class TurnSaver(InMemorySaver):
    """InMemorySaver that can move one paused thread to SQL and back."""

    def _take(self, thread_id: str) -> dict:
        """This thread's data, removed from memory."""

        data = {
            "storage": self.storage.pop(thread_id, {}),
            "writes": [
                (key, self.writes.pop(key))
                for key in [k for k in self.writes if k[0] == thread_id]
            ],
            "blobs": [
                (key, self.blobs.pop(key))
                for key in [k for k in self.blobs if k[0] == thread_id]
            ],
        }

        # storage is a defaultdict of defaultdicts: store plain dicts
        data["storage"] = {ns: dict(items) for ns, items in data["storage"].items()}

        return data

    def persist(self, thread_id: str) -> None:
        """Move a paused thread from memory into SQL."""

        data = self._take(thread_id)

        with SessionLocal() as db:
            db.merge(GraphThread(thread_id=thread_id, data=json.dumps(_encode(data))))
            db.commit()

    def restore(self, thread_id: str) -> bool:
        """Load a paused thread from SQL into memory. False if it is gone."""

        with SessionLocal() as db:
            row = db.get(GraphThread, thread_id)
            raw = row.data if row is not None else None

        if raw is None:
            return False

        data = _decode(json.loads(raw))

        for ns, items in data["storage"].items():
            self.storage[thread_id][ns].update(items)

        for key, value in data["writes"]:
            self.writes[key] = value

        for key, value in data["blobs"]:
            self.blobs[key] = value

        return True

    def forget(self, thread_id: str) -> None:
        """Delete a thread everywhere (memory and SQL). Safe to run twice."""

        self.delete_thread(thread_id)

        with SessionLocal() as db:
            db.query(GraphThread).filter(GraphThread.thread_id == thread_id).delete(
                synchronize_session=False
            )
            db.commit()


saver = TurnSaver()
