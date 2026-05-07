"""Neo4j graph store — concrete implementation of BaseGraphStore.

Port of ``old_code/stores/graph_store.py`` adapted to the new ABC signatures.
Constructor accepts ``Neo4jGraphConfig`` (Pydantic model).

Graph schema::

    (:Article {id, title, author, reading_time, complexity, labels, tags, hubs})
    (:Keyword  {word, category})
    (:Concept  {id, label, description})
    (:Article)-[:HAS_KEYWORD {confidence, chunk_id}]->(:Keyword)
    (:Keyword)-[:RELATED_TO  {predicate, confidence, chunk_id}]->(:Keyword)
    (:Concept)-[:CROSS_RELATED_TO {predicate}]->(:Concept)
    (:Keyword)-[:INSTANCE_OF]->(:Concept)
"""
from __future__ import annotations

from typing import Any

from pydantic import Field

from common.impl._base import _AdapterConfig
from common.interfaces.stores import BaseGraphStore
from common.logging import get_logger

log = get_logger("common.impl.graph.neo4j")


class Neo4jGraphConfig(_AdapterConfig):
    """Config for Neo4j graph store.

    Fields:
        uri:      Bolt URI (e.g. ``"bolt://localhost:7687"``).
        user:     Neo4j username.
        password: Neo4j password.
        database: Neo4j database name.
    """

    _adapter_dotted = "common.impl.graph.neo4j_store.Neo4jGraphStore"
    _base_class = BaseGraphStore

    provider: str = "neo4j"
    uri: str = "bolt://localhost:7687"
    user: str = "neo4j"
    password: str = ""
    database: str = "neo4j"


class Neo4jGraphStore(BaseGraphStore):
    """Neo4j integration for knowledge graph storage.

    Args:
        cfg: ``Neo4jGraphConfig`` instance.
    """

    ConfigClass = Neo4jGraphConfig

    def __init__(self, cfg: Neo4jGraphConfig) -> None:
        from neo4j import GraphDatabase

        self._driver = GraphDatabase.driver(
            cfg.uri,
            auth=(cfg.user, cfg.password),
        )
        self._database = cfg.database
        log.info("neo4j_connected", uri=cfg.uri, database=self._database)

    # ── Connection management ──────────────────────────────────

    def close(self) -> None:
        self._driver.close()
        log.info("neo4j_closed")

    # ── Schema ────────────────────────────────────────────────

    def init_schema(self) -> None:
        """Create indexes and constraints for fast lookups."""
        queries = [
            "CREATE INDEX IF NOT EXISTS FOR (a:Article) ON (a.id)",
            "CREATE INDEX IF NOT EXISTS FOR (k:Keyword) ON (k.word)",
            "CREATE INDEX IF NOT EXISTS FOR (c:Concept) ON (c.id)",
        ]
        with self._driver.session(database=self._database) as session:
            for q in queries:
                session.run(q)
        log.info("schema_initialized")

    # ── Article ──────────────────────────────────────────────

    def save_article(self, article_id: str, data: dict) -> None:
        """Create or update an Article node."""
        props = ", ".join(f"a.{k} = ${k}" for k in data)
        query = (
            f"MERGE (a:Article {{id: $article_id}}) "
            f"SET {props}, a.id = $article_id"
        )
        params = {"article_id": article_id, **data}
        self._run(query, params)
        log.debug("article_saved", article_id=article_id)

    def get_article(self, article_id: str) -> dict | None:
        query = "MATCH (a:Article {id: $article_id}) RETURN a"
        result = self._run(query, {"article_id": article_id})
        if result:
            return dict(result[0]["a"])
        return None

    # ── Keyword ──────────────────────────────────────────────

    def save_keyword(self, word: str, article_id: str, data: dict) -> None:
        """Create a Keyword node and HAS_KEYWORD edge from the article."""
        props = ", ".join(f"k.{k} = ${k}" for k in data if k not in ("word",))
        set_clause = f"SET k.word = $word{', ' + props if props else ''}"

        # Keyword node
        kw_query = f"MERGE (k:Keyword {{word: $word}}) {set_clause}"
        self._run(kw_query, {"word": word, **data})

        # HAS_KEYWORD edge
        edge_query = (
            "MATCH (a:Article {id: $article_id}), (k:Keyword {word: $word}) "
            "MERGE (a)-[r:HAS_KEYWORD]->(k) "
            "SET r.confidence = $confidence, r.chunk_id = $chunk_id"
        )
        edge_params = {
            "article_id": article_id,
            "word": word,
            "confidence": data.get("confidence", 1.0),
            "chunk_id": data.get("chunk_id", ""),
        }
        self._run(edge_query, edge_params)
        log.debug("keyword_saved", word=word, article_id=article_id)

    # ── Concept ──────────────────────────────────────────────

    def save_concept(self, concept_id: str, data: dict) -> None:
        """Create or update a Concept node."""
        props = ", ".join(f"c.{k} = ${k}" for k in data if k not in ("id",))
        query = (
            f"MERGE (c:Concept {{id: $concept_id}}) "
            f"SET {props}, c.id = $concept_id"
        )
        self._run(query, {"concept_id": concept_id, **data})
        log.debug("concept_saved", concept_id=concept_id)

    def get_concept(self, concept_id: str) -> dict | None:
        query = "MATCH (c:Concept {id: $concept_id}) RETURN c"
        result = self._run(query, {"concept_id": concept_id})
        if result:
            return dict(result[0]["c"])
        return None

    # ── Relations ────────────────────────────────────────────

    def save_relation(
        self,
        source_id: str,
        target_id: str,
        predicate: str,
        data: dict | None = None,
    ) -> None:
        """Create a CROSS_RELATED_TO edge between concepts."""
        data = data or {}
        set_parts = ["r.predicate = $predicate"]
        for k, v in data.items():
            set_parts.append(f"r.{k} = ${k}")

        query = (
            "MATCH (s:Concept {id: $source_id}), (t:Concept {id: $target_id}) "
            f"MERGE (s)-[r:CROSS_RELATED_TO]->(t) "
            f"SET {', '.join(set_parts)}"
        )
        self._run(query, {
            "source_id": source_id,
            "target_id": target_id,
            "predicate": predicate,
            **data,
        })
        log.debug("relation_saved", source_id=source_id, target_id=target_id, predicate=predicate)

    def save_instance_of(
        self,
        keyword_word: str,
        concept_id: str,
        data: dict | None = None,
    ) -> None:
        """Create INSTANCE_OF edge from Keyword to Concept."""
        data = data or {}
        set_parts = []
        for k, v in data.items():
            set_parts.append(f"r.{k} = ${k}")

        set_clause = f" SET {', '.join(set_parts)}" if set_parts else ""

        query = (
            "MATCH (k:Keyword {word: $keyword_word}), (c:Concept {id: $concept_id}) "
            f"MERGE (k)-[r:INSTANCE_OF]->(c){set_clause}"
        )
        self._run(query, {"keyword_word": keyword_word, "concept_id": concept_id, **data})
        log.debug("instance_of_saved", keyword_word=keyword_word, concept_id=concept_id)

    # ── Raw query ────────────────────────────────────────────

    def query(self, cypher: str, params: dict | None = None) -> list[dict]:
        """Execute a raw Cypher query and return records as dicts."""
        return self._run(cypher, params or {})

    # ── Extra convenience methods (not in ABC) ──────────────

    def save_keywords_batch(self, article_id: str, keywords: list[dict]) -> None:
        """Save multiple keywords for an article in a single session."""
        for kw in keywords:
            word = kw.pop("word", "")
            if word:
                self.save_keyword(word, article_id, kw)

    def save_topic(self, topic_id: str, label: str, top_keywords: list[str] | None = None) -> None:
        """Create or update a Topic node (extra method, not in ABC)."""
        query = (
            "MERGE (t:Topic {id: $topic_id}) "
            "SET t.label = $label, t.top_keywords = $top_keywords"
        )
        self._run(query, {
            "topic_id": topic_id,
            "label": label,
            "top_keywords": top_keywords or [],
        })

    def link_article_to_topic(self, article_id: str, topic_id: str, confidence: float = 1.0) -> None:
        """Create BELONGS_TO_TOPIC edge (extra method, not in ABC)."""
        query = (
            "MATCH (a:Article {id: $article_id}), (t:Topic {id: $topic_id}) "
            "MERGE (a)-[r:BELONGS_TO_TOPIC]->(t) "
            "SET r.confidence = $confidence"
        )
        self._run(query, {
            "article_id": article_id,
            "topic_id": topic_id,
            "confidence": confidence,
        })

    def get_article_keywords(self, article_id: str) -> list[dict]:
        """Get all keywords for an article (extra method, not in ABC)."""
        query = (
            "MATCH (a:Article {id: $article_id})-[:HAS_KEYWORD]->(k:Keyword) "
            "RETURN k.word AS word, k.category AS category"
        )
        return self._run(query, {"article_id": article_id})

    def get_keyword_relations(self, word: str) -> list[dict]:
        """Get all relations for a keyword (extra method, not in ABC)."""
        query = (
            "MATCH (k:Keyword {word: $word})-[r:RELATED_TO]->(k2:Keyword) "
            "RETURN k2.word AS target, r.predicate AS predicate, r.confidence AS confidence"
        )
        return self._run(query, {"word": word})

    # ── Internal helpers ────────────────────────────────────

    def _run(self, query: str, params: dict) -> list[dict]:
        """Execute a Cypher query and return records as list of dicts."""
        with self._driver.session(database=self._database) as session:
            result = session.run(query, params)
            return [record.data() for record in result]
