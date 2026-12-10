-- MERIDIAN 004 — fabric joins & full-text search
--
-- observation_entity is the provenance hinge: "which observation mentioned which
-- entity, in what role". It is what makes entity pages show their evidence and
-- what lets a case timeline say who introduced a node.
--
-- The FTS index is the offline fallback for Meilisearch. Postgres is always the
-- source of truth; Meili is a convenience mirror that can be deleted and
-- rebuilt without losing search.

BEGIN;

CREATE TABLE IF NOT EXISTS observation_entity (
    observation_id  uuid NOT NULL REFERENCES observation(id) ON DELETE CASCADE,
    entity_id       uuid NOT NULL REFERENCES entity(id) ON DELETE CASCADE,
    entity_key_id   uuid REFERENCES entity_key(id) ON DELETE SET NULL,
    role            text NOT NULL DEFAULT 'mentioned',
    created_at      timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (observation_id, entity_id)
);

CREATE INDEX IF NOT EXISTS observation_entity_entity_ix
    ON observation_entity (entity_id, created_at DESC);
CREATE INDEX IF NOT EXISTS observation_entity_role_ix
    ON observation_entity (role);

-- Payload FTS. `simple` keeps identifiers intact (no stemming) so `acme.example`
-- is searchable; the trigram index on entities covers fuzzy name search.
CREATE INDEX IF NOT EXISTS observation_fts_ix
    ON observation
    USING gin (to_tsvector('simple', payload::text));

COMMIT;
