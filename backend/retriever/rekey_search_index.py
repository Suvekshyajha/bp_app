"""Move the stored keyword vectors to SEARCH_HASH_KEY (common/search_keys.py).

Run once, with the services stopped, after setting the key:

    python rekey_search_index.py

It rewrites only the sparse vectors: no text is decrypted and nothing is
embedded again. Points are marked, so running it twice is safe. Changing from
one key to another is not possible this way: use reembed_collections.py or
upload the data again.
"""

from dotenv import load_dotenv
from qdrant_client import models

from common.qdrant import make_qdrant_client
from common.search_keys import keyed_sparse, search_key
from common.settings import CHUNKS_COLLECTION, MESSAGES_COLLECTION

MARK = "sparse_keyed"
BATCH = 128


def rekey(client, collection: str) -> int:
    done = 0
    offset = None

    while True:
        points, offset = client.scroll(
            collection_name=collection, limit=BATCH, offset=offset,
            with_payload=[MARK], with_vectors=["sparse"],
        )
        todo = [p for p in points if not (p.payload or {}).get(MARK)]

        if todo:
            changed = []

            for point in todo:
                sparse = (point.vector or {}).get("sparse")

                # A text with no keywords (an emoji, only common words): nothing to
                # hash, and Qdrant refuses an update with an empty vector
                if sparse is None or not sparse.indices:
                    continue

                hashed = keyed_sparse(
                    {"indices": list(sparse.indices), "values": list(sparse.values)}
                )
                changed.append(models.PointVectors(
                    id=point.id,
                    vector={"sparse": models.SparseVector(**hashed)},
                ))

            if changed:
                client.update_vectors(collection_name=collection, points=changed, wait=True)

            client.set_payload(
                collection_name=collection, payload={MARK: True},
                points=[p.id for p in todo], wait=True,
            )
            done += len(todo)

        if offset is None:
            return done


def main() -> None:
    load_dotenv()

    if search_key() is None:
        raise SystemExit("SEARCH_HASH_KEY is not set: nothing to do.")

    client = make_qdrant_client(timeout=60)

    for name in (MESSAGES_COLLECTION, CHUNKS_COLLECTION):
        if client.collection_exists(name):
            print(f"{name}: rekeyed {rekey(client, name)} point(s)")


if __name__ == "__main__":
    main()
