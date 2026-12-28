"""Removing one user from the search index, for an account that is being deleted."""

from qdrant_client import models

# The families of collections, by who erases them. A new version of the index gets a new name
# ("chat_messages_v4") and the old collection may stay: its copies of the texts must go as well.
CHAT_FAMILIES = ("chat_messages_", "user_facts_")
DOCUMENT_FAMILIES = ("document_chunks_",)


def erase_user(client, families: tuple[str, ...], user_id: str) -> None:
    """Remove every point of the user from every collection of these families. Safe to call twice."""

    if not user_id:
        raise ValueError("user_id is required")

    mine = models.Filter(must=[models.FieldCondition(key="user_id", match=models.MatchValue(value=user_id))])

    for collection in client.get_collections().collections:
        if collection.name.startswith(families):
            client.delete(collection_name=collection.name, points_selector=models.FilterSelector(filter=mine), wait=True)
