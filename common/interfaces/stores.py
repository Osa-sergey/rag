"""Graph store interface — Neo4j, ArangoDB, etc."""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any


class BaseGraphStore(ABC):
    """Abstract graph store for reading and writing knowledge graph data.

    Implementations: Neo4jGraphStore, ArangoGraphStore, etc.
    """

    @abstractmethod
    def save_article(self, article_id: str, data: dict) -> None:
        """Create or update an Article node."""

    @abstractmethod
    def save_keyword(self, word: str, article_id: str, data: dict) -> None:
        """Create a Keyword node and HAS_KEYWORD edge."""

    @abstractmethod
    def save_concept(self, concept_id: str, data: dict) -> None:
        """Create or update a Concept node."""

    @abstractmethod
    def save_relation(self, source_id: str, target_id: str, predicate: str,
                      data: dict | None = None) -> None:
        """Create a CROSS_RELATED_TO edge between concepts."""

    @abstractmethod
    def save_instance_of(self, keyword_word: str, concept_id: str,
                         data: dict | None = None) -> None:
        """Create INSTANCE_OF edge from Keyword to Concept."""

    @abstractmethod
    def get_article(self, article_id: str) -> dict | None:
        """Read an Article node."""

    @abstractmethod
    def get_concept(self, concept_id: str) -> dict | None:
        """Read a Concept node."""

    @abstractmethod
    def query(self, cypher: str, params: dict | None = None) -> list[dict]:
        """Execute a raw Cypher query."""

    @abstractmethod
    def init_schema(self) -> None:
        """Create indexes and constraints."""

    @abstractmethod
    def close(self) -> None:
        """Close the connection."""
