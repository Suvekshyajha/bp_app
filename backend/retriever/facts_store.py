"""The search index of user facts: one Qdrant point per fact, in its own
collection. Points hold only the vector, the user id and the fact id: the
text is read from SQL (encrypted there), so nothing readable sits in Qdrant.

Every search filters by user_id, like every other search in this service.
"""

from qdrant_client import models

from common.settings import DENSE_DIM, FACTS_COLLECTION
from qdrant_store import client


def create_facts_collection() -> None:
    if client.collection_exists(FACTS_COLLECTION):
        return

    client.create_collection(
        collection_name=FACTS_COLLECTION,
        vectors_config={
            "dense": models.VectorParams(size=DENSE_DIM, distance=models.Distance.COSINE)
        },
    )
    client.create_payload_index(
        collection_name=FACTS_COLLECTION,
        field_name="user_id",
        field_schema=models.PayloadSchemaType.KEYWORD,
    )


def upsert_fact_point(fact_id: str, user_id: str, dense: list[float]) -> None:
    client.upsert(
        collection_name=FACTS_COLLECTION,
        points=[
            models.PointStruct(
                id=fact_id,
                vector={"dense": dense},
                payload={"user_id": user_id, "fact_id": fact_id},
            )
        ],
        wait=True,
    )


def delete_fact_points(fact_ids: list[str]) -> None:
    """Safe to run twice; unknown ids are ignored."""

    if not fact_ids:
        return

    if not client.collection_exists(FACTS_COLLECTION):
        return

    client.delete(
        collection_name=FACTS_COLLECTION,
        points_selector=models.PointIdsList(points=list(fact_ids)),
        wait=True,
    )


def search_fact_ids(
    user_id: str,
    dense: list[float],
    limit: int,
    min_similarity: float = 0.0,
) -> list[tuple[str, float]]:
    """(fact_id, similarity) of this user's closest facts, best first."""

    if not user_id:
        raise ValueError("user_id is required")

    if not client.collection_exists(FACTS_COLLECTION):
        return []

    result = client.query_points(
        collection_name=FACTS_COLLECTION,
        query=dense,
        using="dense",
        limit=limit,
        query_filter=models.Filter(
            must=[
                models.FieldCondition(
                    key="user_id", match=models.MatchValue(value=user_id)
                )
            ]
        ),
        with_payload=False,
    )

    return [
        (str(point.id), point.score)
        for point in result.points
        if point.score >= min_similarity
    ]
