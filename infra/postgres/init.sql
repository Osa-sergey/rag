-- Schemas for audit, grants, lineage tables.
-- Keycloak uses the default public schema.

CREATE SCHEMA IF NOT EXISTS audit;
CREATE SCHEMA IF NOT EXISTS lineage;

-- Audit events
CREATE TABLE IF NOT EXISTS audit.events (
    id            BIGSERIAL PRIMARY KEY,
    timestamp     TIMESTAMPTZ NOT NULL DEFAULT now(),
    principal_id  TEXT NOT NULL,
    action        TEXT NOT NULL,
    resource_type TEXT NOT NULL,
    resource_id   TEXT NOT NULL,
    details       JSONB DEFAULT '{}'
);

-- Lineage tracking
CREATE TABLE IF NOT EXISTS lineage.artifacts (
    id          TEXT PRIMARY KEY,
    source_type TEXT NOT NULL,
    source_ref  TEXT NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    metadata    JSONB DEFAULT '{}'
);
