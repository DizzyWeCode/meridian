package meridian.authz_test

import rego.v1

import data.meridian.authz

# --- helpers ---------------------------------------------------------------

base := {
	"actor": {"id": "u1", "role": "analyst"},
	"resource": {},
	"tool": {"name": "x", "taint_max": "B"},
	"case": {"id": "c1", "auth_reference": "AUTH-1", "classification": "confidential",
		"authorized_targets": ["example.org"]},
	"context": {},
}

with_action(a) := object.union(base, {"action": a})

merged(over) := object.union(base, over)

# --- fetch_url -------------------------------------------------------------

test_tier_a_fetch_allowed if {
	authz.allow with input as merged({
		"action": "fetch_url",
		"resource": {"taint": "A", "url": "https://api.ransomware.live/recentvictims"},
	})
}

test_tier_b_without_approval_denied if {
	not authz.allow with input as merged({
		"action": "fetch_url",
		"resource": {"taint": "B", "url": "http://abc.onion/"},
		"context": {"egress_mode": "tor"},
	})
}

test_tier_b_direct_egress_denied if {
	not authz.allow with input as merged({
		"action": "fetch_url",
		"resource": {"taint": "B", "url": "http://abc.onion/"},
		"context": {"egress_mode": "direct", "approval_id": "ap1"},
	})
}

test_tier_b_clearnet_denied if {
	not authz.allow with input as merged({
		"action": "fetch_url",
		"resource": {"taint": "B", "url": "https://example.org/x"},
		"context": {"egress_mode": "tor", "approval_id": "ap1"},
	})
}

test_tier_b_onion_with_approval_allowed if {
	authz.allow with input as merged({
		"action": "fetch_url",
		"resource": {"taint": "B", "url": "http://abc.onion/"},
		"context": {"egress_mode": "tor", "approval_id": "ap1"},
	})
}

test_payload_archive_denied if {
	not authz.allow with input as merged({
		"action": "fetch_url",
		"resource": {"taint": "A", "url": "https://example.org/leak.zip"},
	})
}

test_oversize_denied if {
	not authz.allow with input as merged({
		"action": "fetch_url",
		"resource": {"taint": "A", "url": "https://example.org/x", "size_bytes": 999999999},
	})
}

test_unknown_action_denied if {
	not authz.allow with input as with_action("teleport")
}

# --- evidence --------------------------------------------------------------

test_tier_c_store_allowed if {
	authz.allow with input as merged({
		"action": "store_evidence",
		"resource": {"taint": "C", "sha256": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
			"size_bytes": 10},
	})
}

test_tier_c_store_allowed_with_approval if {
	authz.allow with input as merged({
		"action": "store_evidence",
		"resource": {"taint": "C", "sha256": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
			"size_bytes": 10},
		"context": {"approval_id": "ap1"},
	})
}

test_unknown_taint_store_denied if {
	not authz.allow with input as merged({
		"action": "store_evidence",
		"resource": {"taint": "Z", "sha256": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
			"size_bytes": 10},
	})
}

test_tier_a_store_allowed if {
	authz.allow with input as merged({
		"action": "store_evidence",
		"resource": {"taint": "A", "sha256": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
			"size_bytes": 10},
	})
}

test_bad_hash_denied if {
	not authz.allow with input as merged({
		"action": "store_evidence",
		"resource": {"taint": "A", "sha256": "not-a-hash", "size_bytes": 10},
	})
}

# --- export / share / delete ----------------------------------------------

test_readonly_export_denied if {
	not authz.allow with input as merged({
		"action": "export_evidence",
		"actor": {"id": "u2", "role": "readonly"},
		"resource": {"taint": "A"},
	})
}

test_reviewer_export_allowed if {
	authz.allow with input as merged({
		"action": "export_evidence",
		"actor": {"id": "u2", "role": "reviewer"},
		"resource": {"taint": "A"},
	})
}

test_external_share_requires_approval if {
	not authz.allow with input as merged({
		"action": "external_share",
		"actor": {"id": "u1", "role": "owner"},
		"resource": {"taint": "A"},
	})
}

test_delete_requires_owner if {
	not authz.allow with input as merged({
		"action": "delete_evidence",
		"actor": {"id": "u2", "role": "analyst"},
		"resource": {"taint": "A"},
		"context": {"approval_id": "ap1"},
	})
}

# --- merge / scan / llm ----------------------------------------------------

test_person_merge_without_approval_denied if {
	not authz.allow with input as merged({
		"action": "merge_person",
		"resource": {"taint": "A"},
	})
}

test_person_merge_with_approval_and_confirmation_allowed if {
	authz.allow with input as merged({
		"action": "merge_person",
		"resource": {"taint": "A"},
		"context": {"approval_id": "ap1", "human_confirmed": true},
	})
}

test_port_scan_unauthorized_denied if {
	not authz.allow with input as merged({
		"action": "port_scan",
		"resource": {"host": "evil.example", "taint": "A"},
	})
}

test_port_scan_authorized_allowed if {
	authz.allow with input as merged({
		"action": "port_scan",
		"resource": {"host": "example.org", "taint": "A"},
	})
}

test_cloud_llm_tier_b_denied if {
	not authz.allow with input as merged({
		"action": "cloud_llm",
		"resource": {"taint": "B", "classification": "internal"},
		"context": {"approval_id": "ap1"},
	})
}

test_budget_exceeded_denied if {
	not authz.allow with input as merged({
		"action": "run_play",
		"resource": {"spend_usd": 100, "taint": "A"},
		"context": {"budget_usd": 25},
	})
}

# --- obligations -----------------------------------------------------------

test_tier_b_has_isolation_obligation if {
	obs := authz.obligations with input as merged({
		"action": "fetch_url",
		"resource": {"taint": "B", "url": "http://abc.onion/"},
		"context": {"egress_mode": "tor", "approval_id": "ap1"},
	})
	obs["isolate_egress"]
}

# --- Phase 4: merge safety & graph export ----------------------------------

test_person_merge_without_human_confirmation_denied if {
	reasons := authz.deny with input as merged({
		"action": "merge_person",
		"resource": {"taint": "A"},
		"context": {"approval_id": "ap1"},
	})
	reasons["person_merge_requires_human_confirmation"]
	not authz.allow with input as merged({
		"action": "merge_person",
		"resource": {"taint": "A"},
		"context": {"approval_id": "ap1"},
	})
}

test_person_merge_owner_reversible_allowed if {
	authz.allow with input as merged({
		"action": "merge_person",
		"actor": {"id": "u_owner", "role": "owner"},
		"resource": {"taint": "A"},
		"context": {"approval_id": "ap1", "human_confirmed": true, "reversible": true},
	})
}

test_person_merge_reviewer_denied if {
	reasons := authz.deny with input as merged({
		"action": "merge_person",
		"actor": {"id": "u_rev", "role": "reviewer"},
		"resource": {"taint": "A"},
		"context": {"approval_id": "ap1", "human_confirmed": true, "reversible": true},
	})
	reasons["person_merge_role_insufficient"]
}

test_person_merge_readonly_denied if {
	reasons := authz.deny with input as merged({
		"action": "merge_person",
		"actor": {"id": "u_ro", "role": "readonly"},
		"resource": {"taint": "A"},
		"context": {"approval_id": "ap1", "human_confirmed": true, "reversible": true},
	})
	reasons["person_merge_role_insufficient"]
}

test_person_merge_non_reversible_denied if {
	reasons := authz.deny with input as merged({
		"action": "merge_person",
		"actor": {"id": "u_owner", "role": "owner"},
		"resource": {"taint": "A"},
		"context": {"approval_id": "ap1", "human_confirmed": true, "reversible": false},
	})
	reasons["merge_must_be_reversible"]
}

test_graph_export_as_of_future_leak_denied if {
	reasons := authz.deny with input as merged({
		"action": "graph_export",
		"actor": {"id": "u_owner", "role": "owner"},
		"resource": {"taint": "A", "recorded_at": "2026-12-11T00:00:01Z"},
		"context": {"as_of": "2026-12-11T00:00:00Z"},
	})
	reasons["as_of_future_leak"]
}

test_export_evidence_as_of_future_leak_denied if {
	reasons := authz.deny with input as merged({
		"action": "export_evidence",
		"actor": {"id": "u_rev", "role": "reviewer"},
		"resource": {"taint": "A", "recorded_at": "2026-12-12T00:00:00Z"},
		"context": {"as_of": "2026-12-11T00:00:00Z"},
	})
	reasons["as_of_future_leak"]
}

test_graph_export_as_of_past_allowed if {
	authz.allow with input as merged({
		"action": "graph_export",
		"actor": {"id": "u_rev", "role": "reviewer"},
		"resource": {"taint": "A", "recorded_at": "2026-12-10T23:59:59Z"},
		"context": {"as_of": "2026-12-11T00:00:00Z"},
	})
}

test_graph_export_as_of_exact_boundary_allowed if {
	authz.allow with input as merged({
		"action": "graph_export",
		"actor": {"id": "u_owner", "role": "owner"},
		"resource": {"taint": "A", "recorded_at": "2026-12-11T00:00:00Z"},
		"context": {"as_of": "2026-12-11T00:00:00Z"},
	})
}

test_graph_export_tier_c_without_approval_denied if {
	reasons := authz.deny with input as merged({
		"action": "graph_export",
		"actor": {"id": "u_owner", "role": "owner"},
		"resource": {"taint": "C"},
	})
	reasons["tier_c_graph_export_requires_approval"]
}

test_graph_export_tier_c_with_approval_owner_allowed if {
	authz.allow with input as merged({
		"action": "graph_export",
		"actor": {"id": "u_owner", "role": "owner"},
		"resource": {"taint": "C"},
		"context": {"approval_id": "ap1"},
	})
}

test_graph_export_tier_c_with_approval_reviewer_allowed if {
	authz.allow with input as merged({
		"action": "graph_export",
		"actor": {"id": "u_rev", "role": "reviewer"},
		"resource": {"taint": "C"},
		"context": {"approval_id": "ap1"},
	})
}

test_graph_export_readonly_denied if {
	reasons := authz.deny with input as merged({
		"action": "graph_export",
		"actor": {"id": "u_ro", "role": "readonly"},
		"resource": {"taint": "A"},
		"context": {"approval_id": "ap1"},
	})
	reasons["export_role_insufficient"]
}

test_graph_export_analyst_denied if {
	reasons := authz.deny with input as merged({
		"action": "graph_export",
		"actor": {"id": "u1", "role": "analyst"},
		"resource": {"taint": "A"},
		"context": {"approval_id": "ap1"},
	})
	reasons["export_role_insufficient"]
}

test_graph_export_tier_b_without_approval_denied if {
	reasons := authz.deny with input as merged({
		"action": "graph_export",
		"actor": {"id": "u_owner", "role": "owner"},
		"resource": {"taint": "B"},
	})
	reasons["tier_b_export_requires_approval"]
}
