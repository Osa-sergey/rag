-- Initial indexes and constraints for the RAG graph store.
-- Executed automatically on first container start.

CREATE INDEX IF NOT EXISTS FOR (a:Article) ON (a.id);
CREATE INDEX IF NOT EXISTS FOR (k:Keyword) ON (k.word);
CREATE INDEX IF NOT EXISTS FOR (c:Concept) ON (c.id);
