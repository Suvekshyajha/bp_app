"""The model clients, built from the environment on first use.

Three keys, as the retriever had them: the main one; an optional second one used only to read how a
person is doing (care); and the reader, which tries the backup key first and the main key when that one
runs out. A missing care or reader key means that role uses the main client. Every client is wrapped
with the backup key and models (groq_backup) and then guarded (groq_guard: counted, limited, retried,
cut off while the model is down).
"""

import os
from types import SimpleNamespace

from groq import AsyncGroq

import groq_backup
import groq_guard

TIMEOUT_SECONDS = 30.0

_built: SimpleNamespace | None = None


def _backup_client(key: str):
    return AsyncGroq(api_key=key, timeout=TIMEOUT_SECONDS, max_retries=0)


def build() -> SimpleNamespace:
    api_key = os.getenv("GROQ_API_KEY")

    if not api_key:
        raise ValueError("GROQ_API_KEY is not configured")

    main = AsyncGroq(api_key=api_key, timeout=TIMEOUT_SECONDS)
    care_key = os.getenv("CARE_GROQ_API_KEY")
    care = AsyncGroq(api_key=care_key, timeout=TIMEOUT_SECONDS) if care_key else None

    # Reading what a message is for happens on every message: it uses the second key first and the
    # main key only when that one runs out
    reader_key = os.getenv("GROQ_FALLBACK_API_KEY", "").strip()
    reader = (
        groq_backup.WithBackup(_backup_client(reader_key), main.with_options(max_retries=0), [])
        if reader_key
        else None
    )

    main = groq_backup.wrap(main, _backup_client)

    if care:
        care = groq_backup.wrap(care, _backup_client)

    return SimpleNamespace(main=groq_guard.wrap(main), care=groq_guard.wrap(care), reader=groq_guard.wrap(reader))


def get() -> SimpleNamespace:
    global _built

    if _built is None:
        _built = build()

    return _built


def reset() -> None:
    """Forget the built clients (tests, or a key that changed)."""

    global _built
    _built = None


def for_key(name: str):
    """The client for a key role: "main", "care" or "reader". A role without its own key uses the main one."""

    found = get()

    return getattr(found, name, None) or found.main
