-- MERIDIAN 005 — Tier C is storable
--
-- Credential findings are kept rather than dropped, so `taint` stops being a
-- retention gate and goes back to being a pure classification. This widens the
-- seven CHECK constraints that 001_core.sql and 002_dls.sql create
-- (observation, evidence, tool, entity, entity_edge, dls_mirror, dls_claim).
--
-- Widening a CHECK can never invalidate existing rows, so no data migration is
-- needed. Idempotent: safe to re-run via `make migrate`.

-- Drop whatever check constraint currently guards each column, whatever it is
-- named, so this works against a database created by any earlier revision.
DO $$
DECLARE
    r record;
BEGIN
    FOR r IN
        SELECT c.conrelid::regclass AS tbl, c.conname
          FROM pg_constraint c
          JOIN pg_attribute a
            ON a.attrelid = c.conrelid
           AND a.attnum = ANY (c.conkey)
         WHERE c.contype = 'c'
           AND (   (c.conrelid = 'observation'::regclass AND a.attname = 'taint')
                OR (c.conrelid = 'evidence'::regclass    AND a.attname = 'taint')
                OR (c.conrelid = 'tool'::regclass        AND a.attname = 'taint_max')
                OR (c.conrelid = 'entity'::regclass      AND a.attname = 'taint')
                OR (c.conrelid = 'entity_edge'::regclass  AND a.attname = 'taint')
                OR (c.conrelid = 'dls_mirror'::regclass  AND a.attname = 'taint')
                OR (c.conrelid = 'dls_claim'::regclass   AND a.attname = 'taint'))
    LOOP
        EXECUTE format('ALTER TABLE %s DROP CONSTRAINT %I', r.tbl, r.conname);
    END LOOP;
END
$$;

ALTER TABLE observation
    ADD CONSTRAINT observation_taint_check
    CHECK (taint IN ('A','B','C'));

ALTER TABLE evidence
    ADD CONSTRAINT evidence_taint_check
    CHECK (taint IN ('A','B','C'));

ALTER TABLE tool
    ADD CONSTRAINT tool_taint_max_check
    CHECK (taint_max IN ('A','B','C'));

ALTER TABLE entity
    ADD CONSTRAINT entity_taint_check
    CHECK (taint IN ('A','B','C'));

ALTER TABLE entity_edge
    ADD CONSTRAINT entity_edge_taint_check
    CHECK (taint IN ('A','B','C'));

ALTER TABLE dls_mirror
    ADD CONSTRAINT dls_mirror_taint_check
    CHECK (taint IN ('A','B','C'));

ALTER TABLE dls_claim
    ADD CONSTRAINT dls_claim_taint_check
    CHECK (taint IN ('A','B','C'));
