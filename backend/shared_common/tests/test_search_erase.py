import pytest
from qdrant_client import QdrantClient, models

from common import settings
from common.search_erase import CHAT_FAMILIES, DOCUMENT_FAMILIES, belongs, erase_user


def test_every_collection_belongs_to_a_family():
    names = [value for name, value in vars(settings).items() if name.endswith("_COLLECTION")]

    assert names and all(belongs(name, CHAT_FAMILIES + DOCUMENT_FAMILIES) for name in names)


def test_only_the_user_goes_from_every_version_and_other_families_stay():
    client = QdrantClient(":memory:")
    names = ("chat_messages", "chat_messages_v2", "chat_messages_v3", "user_facts_v1", "document_chunks_v3")
    for name in names:
        client.create_collection(name, vectors_config=models.VectorParams(size=2, distance=models.Distance.COSINE))
        client.upsert(name, [models.PointStruct(id=n, vector=[1, 0], payload={"user_id": user}) for n, user in enumerate(("a", "b", "a"))])

    erase_user(client, CHAT_FAMILIES, "a")
    erase_user(client, CHAT_FAMILIES, "a")

    assert [client.count(name).count for name in names] == [1, 1, 1, 1, 3]
    with pytest.raises(ValueError):
        erase_user(client, CHAT_FAMILIES, "")
    client.close()
