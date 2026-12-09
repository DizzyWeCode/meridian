-- MERIDIAN 003 — deterministic development seed
-- Safe to re-run: every insert is ON CONFLICT DO NOTHING with fixed UUIDs.

BEGIN;

INSERT INTO workspace (id, slug, name, timezone, profile)
VALUES ('00000000-0000-0000-0000-000000000001'::uuid, 'demo', 'MERIDIAN Demo Workspace', 'UTC', 'lite')
ON CONFLICT (slug) DO NOTHING;

INSERT INTO app_user (id, workspace_id, email, display_name, role)
VALUES ('00000000-0000-0000-0000-000000000002'::uuid,
        '00000000-0000-0000-0000-000000000001'::uuid,
        'analyst@example.org', 'Demo Analyst', 'owner')
ON CONFLICT DO NOTHING;

INSERT INTO investigation_case (
    id, workspace_id, code, title, status, classification,
    client_ref, legal_basis, auth_reference, jurisdiction,
    retention_class, scope_note, owner_id, accepted_by, accepted_at
) VALUES (
    '00000000-0000-0000-0000-000000000003'::uuid,
    '00000000-0000-0000-0000-000000000001'::uuid,
    'MRD-2026-0001',
    'Demo: ransomware exposure check',
    'active',
    'confidential',
    'DEMO-001',
    'Authorized investigation — sample data only',
    'AUTH-DEMO-001',
    'GB',
    'standard',
    'Demonstration case seeded for local development. No real subjects.',
    '00000000-0000-0000-0000-000000000002'::uuid,
    '00000000-0000-0000-0000-000000000002'::uuid,
    now()
)
ON CONFLICT (workspace_id, code) DO NOTHING;

INSERT INTO tool (workspace_id, name, kind, version, manifest, taint_max, enabled, health)
VALUES
    ('00000000-0000-0000-0000-000000000001'::uuid, 'ransomware_live', 'http_api', '1.0.0',
     '{"name":"ransomware_live","taint_max":"A","kind":"http_api"}'::jsonb, 'A', true, 'unknown'),
    ('00000000-0000-0000-0000-000000000001'::uuid, 'ransomwatch', 'http_api', '1.0.0',
     '{"name":"ransomwatch","taint_max":"A","kind":"http_api"}'::jsonb, 'A', true, 'unknown')
ON CONFLICT (workspace_id, name) DO NOTHING;

INSERT INTO watch_rule (id, workspace_id, case_id, name, predicate, severity, channels, enabled)
VALUES (
    '00000000-0000-0000-0000-000000000004'::uuid,
    '00000000-0000-0000-0000-000000000001'::uuid,
    '00000000-0000-0000-0000-000000000003'::uuid,
    'GB legal & finance claims',
    '{"all":[{"field":"victim_country","op":"eq","value":"GB"},
             {"field":"victim_sector","op":"in","value":["legal","finance"]}]}'::jsonb,
    'high',
    ARRAY['in_app'],
    true
)
ON CONFLICT DO NOTHING;

INSERT INTO audit_log (workspace_id, actor_label, action, resource_type, resource_id, detail)
VALUES ('00000000-0000-0000-0000-000000000001'::uuid, 'system', 'seed', 'workspace', 'demo',
        '{"note":"deterministic development seed"}'::jsonb);

COMMIT;
