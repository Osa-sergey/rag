"""Qdrant vector store — concrete implementation of BaseVectorStore.

Port of ``old_code/stores/vector_store.py`` adapted to the new ABC signatures.
Constructor accepts ``QdrantVectorConfig`` (Pydantic model); generic payloads (no RaptorNode dependency).
"""
from __future__ import annotations

from typing import Any

from pydantic import Field

from common.impl._base import _AdapterConfig
from common.interfaces.vectors import BaseVectorStore
from common.logging import get_logger

log = get_logger("common.impl.vectors.qdrant")


class QdrantVectorConfig(_AdapterConfig):
    """Config for Qdrant vector store.

    Fields:
        host:            Qdrant host.
        port:            Qdrant gRPC port.
        collection_name: Default collection name (used when none specified in method calls).
        vector_size:     Default vector dimensionality for collection creation.
    """

    _adapter_dotted = "common.impl.vectors.qdrant_store.QdrantVectorStore"
    _base_class = BaseVectorStore

    provider: str = "qdrant"
    host: str = "localhost"
    port: int = Field(6333, ge=1, le=65535)
    collection_name: str = "raptor_chunks"
    vector_size: int = Field(1536, ge=1)


class QdrantVectorStore(BaseVectorStore):
    """Qdrant integration for vector similarity search.

    Args:
        cfg: ``QdrantVectorConfig`` instance.
    """

    ConfigClass = QdrantVectorConfig

    def __init__(self, cfg: QdrantVectorConfig) -> None:
        from qdrant_client import QdrantClient

        self._client = QdrantClient(
            host=cfg.host,
            port=cfg.port,
        )
        self._collection = cfg.collection_name
        self._vector_size = cfg.vector_size
        log.info("qdrant_connected", host=cfg.host, port=cfg.port,
                 collection=self._collection)

    # ── Collection management ────────────────────────────────

    def create_collection(self, collection: str, vector_size: int,
                          distance: str = "Cosine") -> None:
        """Create a collection if it does not exist."""
        from qdrant_client.models import Distance, VectorParams

        distance_map = {
            "Cosine": Distance.COSINE,
            "Euclid": Distance.EUCLID,
            "Dot": Distance.DOT,
        }
        dist = distance_map.get(distance, Distance.COSINE)

        if self.collection_exists(collection):
            log.info("collection_exists", collection=collection)
            return

        self._client.create_collection(
            collection_name=collection,
            vectors_config=VectorParams(size=vector_size, distance=dist),
        )
        log.info("collection_created", collection=collection, vector_size=vector_size, distance=distance)

    def collection_exists(self, collection: str) -> bool:
        """Check if a collection exists."""
        collections = self._client.get_collections().collections
        return any(c.name == collection for c in collections)

    # ── Vector operations ────────────────────────────────────

    def upsert(
        self,
        collection: str,
        ids: list[str],
        vectors: list[list[float]],
        payloads: list[dict] | None = None,
    ) -> None:
        """Insert or update vectors in a collection."""
        from qdrant_client.models import PointStruct

        points = []
        for i, (pid, vec) in enumerate(zip(ids, vectors)):
            payload = payloads[i] if payloads and i < len(payloads) else None
            points.append(
                PointStruct(id=pid, vector=vec, payload=payload)
            )

        self._client.upsert(collection_name=collection, points=points)
        log.info("vectors_upserted", collection=collection, count=len(points))

    def search(
        self,
        collection: str,
        query_vector: list[float],
        limit: int = 10,
        filter_: dict | None = None,
    ) -> list[dict]:
        """Search for similar vectors.

        Args:
            collection:   Collection name.
            query_vector: Query embedding.
            limit:        Maximum number of results.
            filter_:      Qdrant filter dict for payload-based filtering.

        Returns:
            List of dicts with ``id``, ``score``, ``payload``.
        """
        from qdrant_client.models import Filter, FieldCondition, MatchValue

        qdrant_filter = None
        if filter_:
            conditions = []
            for key, value in filter_.items():
                conditions.append(FieldCondition(key=key, match=MatchValue(value=value)))
            qdrant_filter = Filter(must=conditions)

        hits = self._client.search(
            collection_name=collection,
            query_vector=query_vector,
            limit=limit,
            query_filter=qdrant_filter,
        )
        results = []
        for hit in hits:
            results.append({
                "id": hit.id,
                "score": hit.score,
                "payload": hit.payload or {},
            })
        log.debug("search_completed", collection=collection, limit=limit, results=len(results))
        return results

    def get(self, collection: str, ids: list[str]) -> list[dict]:
        """Retrieve vectors by IDs.

        Returns:
            List of dicts with ``id``, ``vector``, ``payload``.
        """
        points = self._client.retrieve(
            collection_name=collection,
            ids=ids,
            with_vectors=True,
            with_payload=True,
        )
        return [
            {"id": p.id, "vector": p.vector, "payload": p.payload or {}}
            for p in points
        ]

    def delete(self, collection: str, ids: list[str]) -> None:
        """Delete vectors by IDs."""
        self._client.delete(
            collection_name=collection,
            points_selector=ids,
        )
        log.info("vectors_deleted", collection=collection, count=len(ids))

    # ── Connection ───────────────────────────────────────────

    def close(self) -> None:
        self._client.close()
        log.info("qdrant_closed")
