"""Which space a chat belongs to: its row says it, its indexed messages carry a copy for the memory search.

The row is always changed first, and `sync` then writes the row's space on the messages. A call that fails
in between is put right by making it again. `sync` reads the row once more after writing, so two moves at
the same moment cannot leave the older space on the messages. A message being indexed during a move is
handled by turn.memory._store, which looks at the row again after storing it.
"""

import qdrant_store
import repository


def sync(user_id: str, conversation_id: str) -> None:
    """Give every indexed message of the chat the space its row names."""

    space_id = repository.conversation_space(user_id, conversation_id)

    while space_id is not None:
        qdrant_store.set_conversation_space(user_id, conversation_id, space_id)
        after = repository.conversation_space(user_id, conversation_id)

        if after == space_id:
            return

        space_id = after


def move(user_id: str, conversation_id: str, space_id: str) -> bool:
    """Put a chat in a space ("" = in none). False when it is missing or not the user's."""

    if not repository.set_conversation_space(user_id, conversation_id, space_id):
        return False

    sync(user_id, conversation_id)

    return True


def clear(user_id: str, space_id: str) -> None:
    """Take every chat of the user out of a space that is about to be deleted. Safe to repeat: the messages
    are found by their own tag, so a clear that stopped halfway is finished by the next."""

    repository.clear_space(user_id, space_id)
    qdrant_store.clear_space(user_id, space_id)
