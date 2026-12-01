"""Keyed keyword (BM25) vectors.

A sparse vector holds one number per word of a text, worked out from the word
alone. Anyone who can read the search index can therefore test a word list
against it, even though the text itself is encrypted.

With SEARCH_HASH_KEY set, every number is replaced by a keyed hash of it before
it is stored or searched for. The same word still matches itself, but without
the key nobody can tell which word it is. Word frequencies still show, and the
dense (meaning) vectors are unchanged.

The retriever and the ingestion worker need the same key. After setting or
changing it, run rekey_search_index.py once; old points otherwise stop
matching by keyword. Without a key nothing changes.
"""

import hashlib
import hmac
import os

MIN_KEY_CHARS = 16


def search_key() -> bytes | None:
    key = os.getenv("SEARCH_HASH_KEY", "").strip()

    if not key:
        return None

    if len(key) < MIN_KEY_CHARS:
        raise ValueError(f"SEARCH_HASH_KEY must be at least {MIN_KEY_CHARS} characters")

    return key.encode()


def keyed_mark() -> dict:
    """Payload to store with a point written while a key is set, so
    rekey_search_index.py leaves it alone."""

    return {"sparse_keyed": True} if search_key() else {}


def keyed_sparse(vector: dict) -> dict:
    """{"indices", "values"} with the word numbers hashed with the key."""

    key = search_key()

    if key is None:
        return vector

    merged: dict[int, float] = {}

    for index, value in zip(vector["indices"], vector["values"]):
        digest = hmac.new(key, str(int(index)).encode(), hashlib.sha256).digest()
        hashed = int.from_bytes(digest[:4], "big")
        merged[hashed] = merged.get(hashed, 0.0) + value

    return {"indices": list(merged), "values": list(merged.values())}
