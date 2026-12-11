-- MERIDIAN 002 — ransomware data-leak-site (DLS) monitoring schema
--
-- Tier policy is encoded structurally:
--   A = aggregated public feeds (ransomware.live, ransomlook, ransomwatch)
--   B = isolated Tor passive enumeration, metadata only
--   C = victim payloads / stolen data — NEVER stored anywhere in this schema
--
-- dls_claim_file stores the *names* published in a leak-site file tree, never the
-- file bytes. There is no column, and no companion table, for payload content.

BEGIN;

CREATE TABLE IF NOT EXISTS dls_group (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id    uuid NOT NULL REFERENCES workspace(id) ON DELETE CASCADE,
    slug            text NOT NULL,
    name            text NOT NULL,
    status          text NOT NULL DEFAULT 'active'
                    CHECK (status IN ('active','dormant','seized','rebranded','unknown')),
    first_seen      timestamptz,
    last_seen       timestamptz,
    sector_focus    text[] NOT NULL DEFAULT '{}',
    country_focus   text[] NOT NULL DEFAULT '{}',
    notes_md        text,
    watched         boolean NOT NULL DEFAULT false,
    created_at      timestamptz NOT NULL DEFAULT now(),
    updated_at      timestamptz NOT NULL DEFAULT now(),
    UNIQUE (workspace_id, slug)
);
CREATE INDEX IF NOT EXISTS dls_group_watched_ix
    ON dls_group (workspace_id) WHERE watched;

CREATE TABLE IF NOT EXISTS dls_group_alias (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    group_id        uuid NOT NULL REFERENCES dls_group(id) ON DELETE CASCADE,
    alias           text NOT NULL,
    alias_norm      text NOT NULL,
    source          text,
    UNIQUE (group_id, alias_norm)
);

CREATE TABLE IF NOT EXISTS dls_mirror (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    group_id        uuid NOT NULL REFERENCES dls_group(id) ON DELETE CASCADE,
    url             text NOT NULL,
    host            text NOT NULL,
    is_onion        boolean NOT NULL DEFAULT false,
    status          text NOT NULL DEFAULT 'unknown'
                    CHECK (status IN ('unknown','up','down','captive','seized')),
    taint           char(1) NOT NULL DEFAULT 'A' CHECK (taint IN ('A','B','C')),
    last_checked_at timestamptz,
    last_http_status integer,
    UNIQUE (group_id, url)
);
CREATE INDEX IF NOT EXISTS dls_mirror_onion_ix
    ON dls_mirror (group_id) WHERE is_onion;

CREATE TABLE IF NOT EXISTS dls_claim (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id    uuid NOT NULL REFERENCES workspace(id) ON DELETE CASCADE,
    group_id        uuid NOT NULL REFERENCES dls_group(id) ON DELETE CASCADE,
    case_id         uuid REFERENCES investigation_case(id) ON DELETE SET NULL,
    observation_id  uuid REFERENCES observation(id) ON DELETE SET NULL,
    victim_name     text NOT NULL,
    victim_domain   text,
    victim_sector   text,
    victim_country  char(2),
    status          text NOT NULL DEFAULT 'listed'
                    CHECK (status IN ('listed','countdown','published','removed','denied','unknown')),
    claim_text      text,
    post_url        text,
    published_at    timestamptz,
    discovered_at   timestamptz NOT NULL DEFAULT now(),
    -- A = aggregated feed, B = direct Tor observation, C = breach content.
    taint           char(1) NOT NULL DEFAULT 'A' CHECK (taint IN ('A','B','C')),
    -- Stable cross-source identity so the same victim is not double-counted.
    dedupe_key      text NOT NULL,
    source          text NOT NULL,
    source_hash     text NOT NULL,
    raw             jsonb NOT NULL DEFAULT '{}'::jsonb,
    created_at      timestamptz NOT NULL DEFAULT now(),
    updated_at      timestamptz NOT NULL DEFAULT now(),
    UNIQUE (workspace_id, dedupe_key)
);
CREATE INDEX IF NOT EXISTS dls_claim_group_ix ON dls_claim (group_id, published_at DESC);
CREATE INDEX IF NOT EXISTS dls_claim_country_ix ON dls_claim (workspace_id, victim_country);
CREATE INDEX IF NOT EXISTS dls_claim_sector_ix ON dls_claim (workspace_id, victim_sector);
CREATE INDEX IF NOT EXISTS dls_claim_discovered_ix ON dls_claim (workspace_id, discovered_at DESC);
CREATE INDEX IF NOT EXISTS dls_claim_raw_gin ON dls_claim USING gin (raw jsonb_path_ops);

-- File TREE metadata only. `path` is a published name; content is never fetched.
CREATE TABLE IF NOT EXISTS dls_claim_file (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    claim_id        uuid NOT NULL REFERENCES dls_claim(id) ON DELETE CASCADE,
    path            text NOT NULL,
    size_bytes      bigint CHECK (size_bytes IS NULL OR size_bytes >= 0),
    is_directory    boolean NOT NULL DEFAULT false,
    UNIQUE (claim_id, path)
);

CREATE TABLE IF NOT EXISTS dls_wallet (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    group_id        uuid NOT NULL REFERENCES dls_group(id) ON DELETE CASCADE,
    chain           text NOT NULL DEFAULT 'btc'
                    CHECK (chain IN ('btc','xmr','eth','trx','other')),
    address         text NOT NULL,
    first_seen      timestamptz,
    last_seen       timestamptz,
    UNIQUE (chain, address)
);

CREATE TABLE IF NOT EXISTS dls_contact (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    group_id        uuid NOT NULL REFERENCES dls_group(id) ON DELETE CASCADE,
    kind            text NOT NULL
                    CHECK (kind IN ('email','tox','jabber','session','telegram','other')),
    handle          text NOT NULL,
    first_seen      timestamptz,
    last_seen       timestamptz,
    UNIQUE (group_id, kind, handle)
);

-- DLS claims and mirrors classify taint, they do not gate retention: all three
-- tiers persist. The CHECK constraints above are the authoritative guard.

DROP TRIGGER IF EXISTS dls_group_touch ON dls_group;
CREATE TRIGGER dls_group_touch BEFORE UPDATE ON dls_group
    FOR EACH ROW EXECUTE FUNCTION touch_updated_at();

DROP TRIGGER IF EXISTS dls_claim_touch ON dls_claim;
CREATE TRIGGER dls_claim_touch BEFORE UPDATE ON dls_claim
    FOR EACH ROW EXECUTE FUNCTION touch_updated_at();

-- Convenience view: claims joined to their group, used by the DLS Watch table.
CREATE OR REPLACE VIEW dls_claim_v AS
SELECT c.id,
       c.workspace_id,
       c.case_id,
       g.slug   AS group_slug,
       g.name   AS group_name,
       c.victim_name,
       c.victim_domain,
       c.victim_sector,
       c.victim_country,
       c.status,
       c.taint,
       c.published_at,
       c.discovered_at,
       c.post_url,
       c.source,
       (SELECT count(*) FROM dls_claim_file f WHERE f.claim_id = c.id) AS file_count
FROM dls_claim c
JOIN dls_group g ON g.id = c.group_id;

COMMIT;
