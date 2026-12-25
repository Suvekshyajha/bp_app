"""Which space a document belongs to: the row says it, its chunks carry a copy for the search.

The row is always changed first, and `sync` then writes the row's space on the chunks. A call that fails
in between is put right by making it again. Nobody but `sync` and `clear` writes the chunks' tag, and
`sync` reads the row once more after writing, so a move that happens at the same moment (the worker is
finishing the document, or a second move) cannot leave the older space on the chunks.
"""

import qdrant_docs
import repository


def sync(user_id: str, document_id: str) -> dict | None:
    """Give every stored chunk the space its row names. The document, or None when it is gone."""

    document = repository.get_document(user_id, document_id)

    while document is not None:
        qdrant_docs.set_space(user_id, document_id, document["space_id"])
        after = repository.get_document(user_id, document_id)

        if after is None or after["space_id"] == document["space_id"]:
            return after

        document = after

    return None


def move(user_id: str, document_id: str, space_id: str) -> dict | None:
    """Put a document in a space ("" = in none). None when it is missing or not the user's."""

    if not repository.set_space(user_id, document_id, space_id):
        return None

    return sync(user_id, document_id)


def clear(user_id: str, space_id: str) -> None:
    """Take everything of the user out of a space that is about to be deleted. Safe to repeat: the chunks
    are found by their own tag, so a clear that stopped halfway is finished by the next."""

    repository.clear_space(user_id, space_id)
    qdrant_docs.clear_space(user_id, space_id)
