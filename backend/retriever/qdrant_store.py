import os
import uuid
from datetime import datetime, timezone
from crypto import encrypt
from dotenv import load_dotenv
from qdrant_client import QdrantClient, models

from common.search_erase import CHAT_FAMILIES, erase_user
from common.settings import DENSE_DIM, MESSAGES_COLLECTION
from common.qdrant import make_qdrant_client
from common.search_keys import keyed_mark
from embeddings import embed_messages


load_dotenv()

COLLECTION_NAME = MESSAGES_COLLECTION

# QDRANT_URL and QDRANT_API_KEY (QDRANT__SERVICE__API_KEY on the Qdrant side).
# https:// is required in production; see common/qdrant.py.
client = make_qdrant_client(timeout=30)


def get_qdrant_client() -> QdrantClient:
    return client


def check_connection() -> bool:
    try:
        client.get_collections()
        return True
    except Exception:
        return False


def _index_space() -> None:
    client.create_payload_index(
        collection_name=COLLECTION_NAME,
        field_name="space_id",
        field_schema=models.PayloadSchemaType.KEYWORD,
    )


def create_collection() -> None:
    """Create the chat messages collection if it doesn't exist."""

    if client.collection_exists(COLLECTION_NAME):
        print(f"Collection '{COLLECTION_NAME}' already exists.")

        # Added after the first release: a collection from before it has no index for it
        if "space_id" not in (client.get_collection(COLLECTION_NAME).payload_schema or {}):
            _index_space()

        return

    client.create_collection(
        collection_name=COLLECTION_NAME,
        vectors_config={
            "dense": models.VectorParams(
                size=DENSE_DIM,
                distance=models.Distance.COSINE,
            )
        },
        sparse_vectors_config={
            "sparse": models.SparseVectorParams(
                index=models.SparseIndexParams(
                    on_disk=False,
                ),
                # BM25 needs Qdrant to apply IDF at query time
                modifier=models.Modifier.IDF,
            )
        },
    )

    # Create indexes for filtering messages
    client.create_payload_index(
        collection_name=COLLECTION_NAME,
        field_name="user_id",
        field_schema=models.PayloadSchemaType.KEYWORD,
    )

    client.create_payload_index(
        collection_name=COLLECTION_NAME,
        field_name="conversation_id",
        field_schema=models.PayloadSchemaType.KEYWORD,
    )

    _index_space()

    print(f"Collection '{COLLECTION_NAME}' created successfully.")


def store_message(
    user_id: str,
    conversation_id: str,
    role: str,
    content: str,
    message_id: str | None = None,
    timestamp: datetime | None = None,
    space_id: str = "",
) -> str:
    """Generate embeddings and store a chat message in Qdrant.

    Pass the id the message has in SQLite, so both stores use the same id.
    `timestamp` is when it was written (default: now). `space_id` is the
    space its chat is in ("" = none: the key is left out).
    """

    message_id = message_id or str(uuid.uuid4())

    vectors = embed_messages([content])[0]

    client.upsert(
        collection_name=COLLECTION_NAME,
        points=[
            models.PointStruct(
                id=message_id,
                vector={
                    "dense": vectors["dense"],
                    "sparse": models.SparseVector(
                        indices=vectors["sparse"]["indices"],
                        values=vectors["sparse"]["values"],
                    ),
                },
                payload={
                    "message_id": message_id,
                    **keyed_mark(),
                    "user_id": user_id,
                    "conversation_id": conversation_id,
                    "role": role,
                    "content": encrypt(content),
                    "timestamp": (timestamp or datetime.now(timezone.utc)).isoformat(),
                    **({"space_id": space_id} if space_id else {}),
                },
            )
        ],
    )

    return message_id

def delete_message_points(message_ids: list[str]) -> None:
    """Remove these messages from the search index. Safe to run twice, and
    ids that were never indexed are simply ignored."""

    if not message_ids:
        return

    client.delete(
        collection_name=COLLECTION_NAME,
        points_selector=models.PointIdsList(points=message_ids),
        wait=True,
    )
    
def _match(**values: str) -> models.Filter:
    return models.Filter(must=[
        models.FieldCondition(key=key, match=models.MatchValue(value=value)) for key, value in values.items()
    ])


def set_conversation_space(user_id: str, conversation_id: str, space_id: str) -> None:
    """Write a space on every indexed message of one chat, or with "" take it off."""

    messages = _match(user_id=user_id, conversation_id=conversation_id)

    if space_id:
        client.set_payload(
            collection_name=COLLECTION_NAME, payload={"space_id": space_id}, points=messages, wait=True,
        )
    else:
        client.delete_payload(collection_name=COLLECTION_NAME, keys=["space_id"], points=messages, wait=True)


def clear_space(user_id: str, space_id: str) -> None:
    """Take a space off every indexed message of the user that carries it."""

    client.delete_payload(
        collection_name=COLLECTION_NAME, keys=["space_id"],
        points=_match(user_id=user_id, space_id=space_id), wait=True,
    )


def delete_user_points(user_id: str) -> None:
    """Remove everything of the user this service put in the index: messages and facts. Safe to run twice."""

    erase_user(client, CHAT_FAMILIES, user_id)


def delete_conversation_points(user_id: str, conversation_id: str) -> None:
    """Remove every indexed message of one chat. Safe to run twice."""

    client.delete(
        collection_name=COLLECTION_NAME,
        points_selector=models.FilterSelector(
            filter=models.Filter(
                must=[
                    models.FieldCondition(
                        key="user_id",
                        match=models.MatchValue(value=user_id),
                    ),
                    models.FieldCondition(
                        key="conversation_id",
                        match=models.MatchValue(value=conversation_id),
                    ),
                ]
            )
        ),
        wait=True,
    )
