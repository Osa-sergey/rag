"""Vector store interface — Qdrant, Weaviate, etc."""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any


class BaseVectorStore(ABC):
    """Abstract vector store for similarity search.

    Implementations: QdrantVectorStore, WeaviateVectorStore, etc.
    """

    @abstractmethod
    def upsert(self, collection: str, ids: list[str], vectors: list[list[float]],
               payloads: list[dict] | None = None) -> None:
        """Insert or update vectors in a collection."""

    @abstractmethod
    def search(self, collection: str, query_vector: list[float],
               limit: int = 10, filter_: dict | None = None) -> list[dict]:
        """Search for similar vectors. Returns list of {id, score, payload}."""

    @abstractmethod
    def get(self, collection: str, ids: list[str]) -> list[dict]:
        """Retrieve vectors by IDs. Returns list of {id, vector, payload}."""

    @abstractmethod
    def delete(self, collection: str, ids: list[str]) -> None:
        """Delete vectors by IDs."""

    @abstractmethod
    def create_collection(self, collection: str, vector_size: int,
                          distance: str = "Cosine") -> None:
        """Create a collection with the given vector size."""

    @abstractmethod
    def collection_exists(self, collection: str) -> bool:
        """Check if a collection exists."""

    @abstractmethod
    def close(self) -> None:
        """Close the connection."""
