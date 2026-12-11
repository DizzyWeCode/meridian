-- MERIDIAN 001 — core canonical schema
-- Applied once on a clean database (docker-entrypoint-initdb.d or `make migrate`).
-- Every statement is idempotent so re-running is safe during development.
--
-- Invariants enforced here, not in application code:
--   * taint is a closed vocabulary A|B|C; all three are storable (see 005)
--   * every artifact carries provenance (observation FK / source hash)
--   * audit_log is append-only and hash-chained
--   * edges are bitemporal (valid_from/valid_to + recorded_at)

BEGIN;

CREATE EXTENSION IF NOT EXISTS pgcrypto;
CREATE EXTENSION IF NOT EXISTS pg_trgm;
CREATE EXTENSION IF NOT EXISTS citext;

-- ---------------------------------------------------------------------------
-- Identity & tenancy
-- ---------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS workspace (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    slug            text NOT NULL UNIQUE,
    name            text NOT NULL,
    timezone        text NOT NULL DEFAULT 'UTC',
    profile         text NOT NULL DEFAULT 'lite' CHECK (profile IN ('lite','full')),
    created_at      timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS app_user (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id    uuid NOT NULL REFERENCES workspace(id) ON DELETE CASCADE,
    email           citext,
    display_name    text NOT NULL,
    role            text NOT NULL DEFAULT 'analyst'
                    CHECK (role IN ('owner','analyst','reviewer','readonly')),
    password_hash   text,
    is_active       boolean NOT NULL DEFAULT true,
    created_at      timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX IF NOT EXISTS app_user_email_uq
    ON app_user (workspace_id, lower(email)) WHERE email IS NOT NULL;

-- ---------------------------------------------------------------------------
-- Cases
-- ---------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS investigation_case (
    id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id      uuid NOT NULL REFERENCES workspace(id) ON DELETE CASCADE,
    code              text NOT NULL,
    title             text NOT NULL,
    status            text NOT NULL DEFAULT 'intake'
                      CHECK (status IN ('intake','active','review','closed','archived')),
    classification    text NOT NULL DEFAULT 'internal'
                      CHECK (classification IN ('public','internal','confidential','restricted')),
    client_ref        text,
    -- Authorization gate: a case without these cannot run case-bound adapters.
    legal_basis       text,
    auth_reference    text,
    jurisdiction      text,
    retention_class   text NOT NULL DEFAULT 'standard'
                      CHECK (retention_class IN ('ephemeral','standard','litigation_hold','client_delivery')),
    scope_note        text,
    summary_md        text,
    owner_id          uuid REFERENCES app_user(id),
    accepted_by       uuid REFERENCES app_user(id),
    accepted_at       timestamptz,
    created_at        timestamptz NOT NULL DEFAULT now(),
    updated_at        timestamptz NOT NULL DEFAULT now(),
    closed_at         timestamptz,
    UNIQUE (workspace_id, code)
);
CREATE INDEX IF NOT EXISTS investigation_case_status_ix
    ON investigation_case (workspace_id, status);

-- ---------------------------------------------------------------------------
-- Entities & resolution
-- ---------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS entity (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id    uuid NOT NULL REFERENCES workspace(id) ON DELETE CASCADE,
    type            text NOT NULL
                    CHECK (type IN ('person','organization','domain','email','phone',
                                    'username','ip','wallet','document','location',
                                    'social_account','other')),
    canonical_name  text NOT NULL,
    confidence      numeric(4,3) NOT NULL DEFAULT 0.500
                    CHECK (confidence >= 0 AND confidence <= 1),
    risk            text NOT NULL DEFAULT 'unknown'
                    CHECK (risk IN ('unknown','low','medium','high','critical')),
    taint           char(1) NOT NULL DEFAULT 'A' CHECK (taint IN ('A','B','C')),
    summary_md      text,
    merged_into     uuid REFERENCES entity(id),
    created_at      timestamptz NOT NULL DEFAULT now(),
    updated_at      timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS entity_ws_type_ix ON entity (workspace_id, type);
CREATE INDEX IF NOT EXISTS entity_name_trgm_ix
    ON entity USING gin (canonical_name gin_trgm_ops);

-- Strong identifiers. A normalized, type-scoped key resolves to at most one entity.
CREATE TABLE IF NOT EXISTS entity_key (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    entity_id       uuid NOT NULL REFERENCES entity(id) ON DELETE CASCADE,
    kind            text NOT NULL,
    value_norm      text NOT NULL,
    value_raw       text,
    confidence      numeric(4,3) NOT NULL DEFAULT 0.800
                    CHECK (confidence >= 0 AND confidence <= 1),
    created_at      timestamptz NOT NULL DEFAULT now(),
    UNIQUE (kind, value_norm)
);
CREATE INDEX IF NOT EXISTS entity_key_entity_ix ON entity_key (entity_id);

CREATE TABLE IF NOT EXISTS entity_merge (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id    uuid NOT NULL REFERENCES workspace(id) ON DELETE CASCADE,
    source_entity   uuid NOT NULL REFERENCES entity(id),
    target_entity   uuid NOT NULL REFERENCES entity(id),
    moved_keys      jsonb NOT NULL DEFAULT '[]'::jsonb,
    moved_edges     jsonb NOT NULL DEFAULT '[]'::jsonb,
    rationale       text,
    actor_id        uuid REFERENCES app_user(id),
    approval_id     uuid,
    reversed_at     timestamptz,
    created_at      timestamptz NOT NULL DEFAULT now(),
    CHECK (source_entity <> target_entity)
);

-- Bitemporal edges: valid_* is when the relationship is true in the world,
-- recorded_* is when we learned it. "as-of" queries use both.
CREATE TABLE IF NOT EXISTS entity_edge (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id    uuid NOT NULL REFERENCES workspace(id) ON DELETE CASCADE,
    subject_id      uuid NOT NULL REFERENCES entity(id) ON DELETE CASCADE,
    predicate       text NOT NULL,
    object_id       uuid NOT NULL REFERENCES entity(id) ON DELETE CASCADE,
    confidence      numeric(4,3) NOT NULL DEFAULT 0.500
                    CHECK (confidence >= 0 AND confidence <= 1),
    taint           char(1) NOT NULL DEFAULT 'A' CHECK (taint IN ('A','B','C')),
    observation_id  uuid,
    valid_from      timestamptz,
    valid_to        timestamptz,
    recorded_at     timestamptz NOT NULL DEFAULT now(),
    recorded_to     timestamptz,
    CHECK (subject_id <> object_id),
    CHECK (valid_to IS NULL OR valid_from IS NULL OR valid_to >= valid_from)
);
CREATE INDEX IF NOT EXISTS entity_edge_subject_ix ON entity_edge (subject_id, predicate);
CREATE INDEX IF NOT EXISTS entity_edge_object_ix ON entity_edge (object_id, predicate);

-- ---------------------------------------------------------------------------
-- Observations — the canonical ingestion envelope
-- ---------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS observation (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id    uuid NOT NULL REFERENCES workspace(id) ON DELETE CASCADE,
    case_id         uuid REFERENCES investigation_case(id) ON DELETE SET NULL,
    adapter         text NOT NULL,               -- manifest name
    adapter_version text NOT NULL,
    schema_version  text NOT NULL DEFAULT 'observation/1',
    source_uri      text,
    source_hash     text NOT NULL,               -- sha256 of raw payload
    collected_at    timestamptz NOT NULL DEFAULT now(),
    observed_at     timestamptz,
    taint           char(1) NOT NULL DEFAULT 'A' CHECK (taint IN ('A','B','C')),
    legal_basis     text,
    payload         jsonb NOT NULL,
    raw_evidence_id uuid,                        -- FK added after evidence exists
    run_id          uuid,
    created_at      timestamptz NOT NULL DEFAULT now(),
    UNIQUE (adapter, source_hash)
);
CREATE INDEX IF NOT EXISTS observation_case_ix ON observation (case_id, collected_at DESC);
CREATE INDEX IF NOT EXISTS observation_ws_ix ON observation (workspace_id, collected_at DESC);
CREATE INDEX IF NOT EXISTS observation_payload_gin ON observation USING gin (payload jsonb_path_ops);

-- ---------------------------------------------------------------------------
-- Evidence (content-addressed store index)
-- ---------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS evidence (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id    uuid NOT NULL REFERENCES workspace(id) ON DELETE CASCADE,
    case_id         uuid REFERENCES investigation_case(id) ON DELETE SET NULL,
    observation_id  uuid REFERENCES observation(id) ON DELETE SET NULL,
    sha256          text NOT NULL CHECK (sha256 ~ '^[a-f0-9]{64}$'),
    size_bytes      bigint NOT NULL CHECK (size_bytes >= 0),
    mime            text,
    original_name   text,
    origin_uri      text,
    -- Taint is a classification, not a retention gate: all three tiers persist
    -- so credential findings are kept rather than dropped.
    taint           char(1) NOT NULL DEFAULT 'A' CHECK (taint IN ('A','B','C')),
    storage_path    text NOT NULL,
    verified_at     timestamptz,
    custody_count   integer NOT NULL DEFAULT 0,
    created_at      timestamptz NOT NULL DEFAULT now(),
    UNIQUE (workspace_id, sha256)
);
CREATE INDEX IF NOT EXISTS evidence_case_ix ON evidence (case_id);

ALTER TABLE observation
    DROP CONSTRAINT IF EXISTS observation_raw_evidence_fk;
ALTER TABLE observation
    ADD CONSTRAINT observation_raw_evidence_fk
    FOREIGN KEY (raw_evidence_id) REFERENCES evidence(id) ON DELETE SET NULL;

-- Append-only chain of custody.
CREATE TABLE IF NOT EXISTS evidence_custody (
    id              bigserial PRIMARY KEY,
    evidence_id     uuid NOT NULL REFERENCES evidence(id) ON DELETE CASCADE,
    action          text NOT NULL
                    CHECK (action IN ('acquired','verified','transferred','exported','quarantined','deleted')),
    actor_id        uuid REFERENCES app_user(id),
    note            text,
    sha256_at_event text,
    at              timestamptz NOT NULL DEFAULT now()
);

-- ---------------------------------------------------------------------------
-- Tools, runs, approvals
-- ---------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS tool (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id    uuid NOT NULL REFERENCES workspace(id) ON DELETE CASCADE,
    name            text NOT NULL,
    kind            text NOT NULL
                    CHECK (kind IN ('http_api','cli','browser','local','service')),
    version         text,
    manifest        jsonb NOT NULL,
    taint_max       char(1) NOT NULL DEFAULT 'A' CHECK (taint_max IN ('A','B','C')),
    enabled         boolean NOT NULL DEFAULT true,
    health          text NOT NULL DEFAULT 'unknown'
                    CHECK (health IN ('unknown','ok','degraded','blocked','missing')),
    last_checked_at timestamptz,
    UNIQUE (workspace_id, name)
);

CREATE TABLE IF NOT EXISTS run (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id    uuid NOT NULL REFERENCES workspace(id) ON DELETE CASCADE,
    case_id         uuid REFERENCES investigation_case(id) ON DELETE SET NULL,
    play_name       text NOT NULL,
    play_version    text NOT NULL,
    params          jsonb NOT NULL DEFAULT '{}'::jsonb,
    status          text NOT NULL DEFAULT 'queued'
                    CHECK (status IN ('queued','running','awaiting_approval',
                                      'succeeded','failed','cancelled','blocked')),
    started_at      timestamptz,
    finished_at     timestamptz,
    created_by      uuid REFERENCES app_user(id),
    created_at      timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS run_status_ix ON run (workspace_id, status);

CREATE TABLE IF NOT EXISTS run_step (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    run_id          uuid NOT NULL REFERENCES run(id) ON DELETE CASCADE,
    seq             integer NOT NULL,
    name            text NOT NULL,
    tool_name       text,
    status          text NOT NULL DEFAULT 'pending'
                    CHECK (status IN ('pending','running','awaiting_approval',
                                      'succeeded','failed','skipped','blocked')),
    params          jsonb NOT NULL DEFAULT '{}'::jsonb,
    result          jsonb,
    observation_count integer NOT NULL DEFAULT 0,
    log             text,
    started_at      timestamptz,
    finished_at     timestamptz,
    UNIQUE (run_id, seq)
);

CREATE TABLE IF NOT EXISTS approval (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id    uuid NOT NULL REFERENCES workspace(id) ON DELETE CASCADE,
    case_id         uuid REFERENCES investigation_case(id) ON DELETE SET NULL,
    run_id          uuid REFERENCES run(id) ON DELETE SET NULL,
    step_id         uuid REFERENCES run_step(id) ON DELETE SET NULL,
    action          text NOT NULL,
    resource        jsonb NOT NULL DEFAULT '{}'::jsonb,
    reason          text,
    status          text NOT NULL DEFAULT 'pending'
                    CHECK (status IN ('pending','approved','denied','expired')),
    decided_by      uuid REFERENCES app_user(id),
    decided_at      timestamptz,
    decision_note   text,
    expires_at      timestamptz,
    created_at      timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS approval_pending_ix
    ON approval (workspace_id, status) WHERE status = 'pending';

-- ---------------------------------------------------------------------------
-- Caseworking surfaces
-- ---------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS case_entity (
    case_id         uuid NOT NULL REFERENCES investigation_case(id) ON DELETE CASCADE,
    entity_id       uuid NOT NULL REFERENCES entity(id) ON DELETE CASCADE,
    role            text,
    added_at        timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (case_id, entity_id)
);

CREATE TABLE IF NOT EXISTS case_task (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    case_id         uuid NOT NULL REFERENCES investigation_case(id) ON DELETE CASCADE,
    title           text NOT NULL,
    status          text NOT NULL DEFAULT 'todo'
                    CHECK (status IN ('todo','doing','blocked','done')),
    assignee_id     uuid REFERENCES app_user(id),
    due_at          timestamptz,
    linked_entity   uuid REFERENCES entity(id) ON DELETE SET NULL,
    created_at      timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS case_note (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    case_id         uuid NOT NULL REFERENCES investigation_case(id) ON DELETE CASCADE,
    body_md         text NOT NULL,
    author_id       uuid REFERENCES app_user(id),
    created_at      timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS saved_view (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id    uuid NOT NULL REFERENCES workspace(id) ON DELETE CASCADE,
    name            text NOT NULL,
    surface         text NOT NULL,
    config          jsonb NOT NULL,
    created_by      uuid REFERENCES app_user(id),
    created_at      timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS watch_rule (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id    uuid NOT NULL REFERENCES workspace(id) ON DELETE CASCADE,
    case_id         uuid REFERENCES investigation_case(id) ON DELETE CASCADE,
    name            text NOT NULL,
    predicate       jsonb NOT NULL,
    severity        text NOT NULL DEFAULT 'medium'
                    CHECK (severity IN ('low','medium','high','critical')),
    channels        text[] NOT NULL DEFAULT ARRAY['in_app'],
    enabled         boolean NOT NULL DEFAULT true,
    created_at      timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS alert (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id    uuid NOT NULL REFERENCES workspace(id) ON DELETE CASCADE,
    watch_rule_id   uuid REFERENCES watch_rule(id) ON DELETE SET NULL,
    severity        text NOT NULL DEFAULT 'medium',
    title           text NOT NULL,
    body            text,
    resource        jsonb NOT NULL DEFAULT '{}'::jsonb,
    acknowledged_by uuid REFERENCES app_user(id),
    acknowledged_at timestamptz,
    created_at      timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS alert_open_ix
    ON alert (workspace_id, created_at DESC) WHERE acknowledged_at IS NULL;

-- ---------------------------------------------------------------------------
-- Audit log — append-only, hash-chained
-- ---------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS audit_log (
    id              bigserial PRIMARY KEY,
    workspace_id    uuid NOT NULL REFERENCES workspace(id) ON DELETE CASCADE,
    actor_id        uuid REFERENCES app_user(id),
    actor_label     text NOT NULL DEFAULT 'system',
    action          text NOT NULL,
    resource_type   text,
    resource_id     text,
    detail          jsonb NOT NULL DEFAULT '{}'::jsonb,
    prev_hash       text,
    entry_hash      text NOT NULL,
    at              timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS audit_log_ws_at_ix ON audit_log (workspace_id, at DESC);

-- Reject any UPDATE/DELETE on audit_log: the record is evidence.
CREATE OR REPLACE FUNCTION audit_log_immutable() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'audit_log is append-only';
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS audit_log_no_update ON audit_log;
CREATE TRIGGER audit_log_no_update
    BEFORE UPDATE OR DELETE ON audit_log
    FOR EACH ROW EXECUTE FUNCTION audit_log_immutable();

-- Hash-chain on insert. Serialize per workspace to keep prev_hash deterministic.
CREATE OR REPLACE FUNCTION audit_log_chain() RETURNS trigger AS $$
DECLARE
    prev text;
BEGIN
    PERFORM pg_advisory_xact_lock(hashtext('audit_chain:' || NEW.workspace_id::text));

    SELECT entry_hash INTO prev
      FROM audit_log
     WHERE workspace_id = NEW.workspace_id
     ORDER BY id DESC
     LIMIT 1;

    NEW.prev_hash := prev;
    NEW.entry_hash := encode(
        digest(
            coalesce(prev,'') || '|' ||
            NEW.workspace_id::text || '|' ||
            coalesce(NEW.actor_label,'') || '|' ||
            NEW.action || '|' ||
            coalesce(NEW.resource_type,'') || '|' ||
            coalesce(NEW.resource_id,'') || '|' ||
            NEW.detail::text || '|' ||
            NEW.at::text,
            'sha256'
        ),
        'hex'
    );
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS audit_log_chain_trg ON audit_log;
CREATE TRIGGER audit_log_chain_trg
    BEFORE INSERT ON audit_log
    FOR EACH ROW EXECUTE FUNCTION audit_log_chain();

-- ---------------------------------------------------------------------------
-- updated_at maintenance
-- ---------------------------------------------------------------------------

CREATE OR REPLACE FUNCTION touch_updated_at() RETURNS trigger AS $$
BEGIN
    NEW.updated_at := now();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS entity_touch ON entity;
CREATE TRIGGER entity_touch BEFORE UPDATE ON entity
    FOR EACH ROW EXECUTE FUNCTION touch_updated_at();

DROP TRIGGER IF EXISTS case_touch ON investigation_case;
CREATE TRIGGER case_touch BEFORE UPDATE ON investigation_case
    FOR EACH ROW EXECUTE FUNCTION touch_updated_at();

COMMIT;
