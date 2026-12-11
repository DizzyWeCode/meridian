# MERIDIAN — authorization & taint policy (OPA / Rego v1)
#
# This bundle is the single decision point for every consequential action.
# It is deliberately fail-closed: an unknown action, an unknown taint, a missing
# approval, or a malformed resource all produce `allow == false`.
#
# Query: data.meridian.authz.allow
# Also exposes: data.meridian.authz.deny (set of reasons),
#               data.meridian.authz.obligations (set of required side-effects)
#
# Input shape (documented in docs/01-architecture.md):
# {
#   "action":   "fetch_url" | "store_evidence" | "export_evidence" |
#               "graph_export" | "external_share" | "cloud_llm" | "port_scan" |
#               "merge_person" | "delete_evidence" | "run_play",
#   "actor":    {"id": "...", "role": "owner|analyst|reviewer|readonly"},
#   "resource": {"taint": "A|B|C", "url": "...", "sha256": "...", "size_bytes": n,
#                "classification": "...", "spend_usd": n, "host": "...",
#                "recorded_at": "RFC3339"},
#   "tool":     {"name": "...", "taint_max": "A|B|C"},
#   "case":     {"id": "...", "auth_reference": "...", "classification": "...",
#                "authorized_targets": ["..."]},
#   "context":  {"approval_id": "...", "egress_mode": "direct|tor",
#                "budget_usd": n, "human_confirmed": bool,
#                "reversible": bool, "as_of": "RFC3339"}
# }

package meridian.authz

import rego.v1

# --- Vocabulary ------------------------------------------------------------

known_actions := {
	"fetch_url",
	"store_evidence",
	"export_evidence",
	"graph_export",
	"external_share",
	"cloud_llm",
	"port_scan",
	"merge_person",
	"delete_evidence",
	"run_play",
}

valid_taints := {"A", "B", "C"}

# Tiers that may be persisted. All three are storable: C (breach content,
# credentials included) is retained so credential findings are kept.
storable_taints := {"A", "B", "C"}

export_roles := {"owner", "reviewer"}

export_actions := {"export_evidence", "graph_export"}

merge_roles := {"owner", "analyst"}

payload_extensions := {
	"zip", "7z", "rar", "tar", "gz", "tgz", "bz2", "xz",
	"sql", "csv", "tsv", "dump", "bak", "db", "sqlite",
	"pst", "ost", "mbox", "eml",
	"img", "iso", "vhd", "vhdx",
	"exe", "dll", "bin",
}

default allow := false

# --- Deny reasons ----------------------------------------------------------

deny contains "unknown_action" if {
	not known_actions[input.action]
}

deny contains "actor_role_missing" if {
	not valid_role
}

valid_role if {
	input.actor.role in {"owner", "analyst", "reviewer", "readonly"}
}

deny contains "invalid_taint" if {
	not valid_taints[object.get(input, "resource", {}).taint]
}

# --- fetch_url -------------------------------------------------------------

deny contains "fetch_scheme_not_http" if {
	input.action == "fetch_url"
	u := object.get(input.resource, "url", "")
	not startswith(u, "http://")
	not startswith(u, "https://")
}

# A Tier-B (Tor) fetch is metadata-only, approval-gated, and must use Tor egress.
deny contains "tier_b_requires_approval" if {
	input.action == "fetch_url"
	input.resource.taint == "B"
	not approval_present
}

deny contains "tier_b_requires_tor" if {
	input.action == "fetch_url"
	input.resource.taint == "B"
	not input.context.egress_mode == "tor"
}

deny contains "tier_b_onion_only" if {
	input.action == "fetch_url"
	input.resource.taint == "B"
	not endswith(host_of(input.resource.url), ".onion")
}

deny contains "adapter_exceeds_taint_ceiling" if {
	input.action == "fetch_url"
	input.resource.taint == "B"
	input.tool.taint_max == "A"
}

# Payload archives are never fetched, at any tier. This is the Tier-C gate.
deny contains "payload_extension_forbidden" if {
	input.action == "fetch_url"
	ext := extension_of(object.get(input.resource, "url", ""))
	payload_extensions[ext]
}

deny contains "response_too_large" if {
	input.action == "fetch_url"
	object.get(input.resource, "size_bytes", 0) > object.get(input.context, "max_bytes", 10485760)
}

# --- store_evidence --------------------------------------------------------

deny contains "taint_not_storable" if {
	input.action == "store_evidence"
	not storable_taints[input.resource.taint]
}

deny contains "evidence_bad_hash" if {
	input.action == "store_evidence"
	not regex.match(`^[a-f0-9]{64}$`, object.get(input.resource, "sha256", ""))
}

deny contains "evidence_bad_size" if {
	input.action == "store_evidence"
	object.get(input.resource, "size_bytes", -1) < 0
}

# --- export / share / delete ----------------------------------------------

deny contains "export_role_insufficient" if {
	export_actions[input.action]
	not export_roles[input.actor.role]
}

deny contains "tier_b_export_requires_approval" if {
	export_actions[input.action]
	input.resource.taint == "B"
	not approval_present
}

deny contains "tier_c_graph_export_requires_approval" if {
	input.action == "graph_export"
	input.resource.taint == "C"
	not approval_present
}

deny contains "as_of_future_leak" if {
	export_actions[input.action]
	as_of := object.get(input.context, "as_of", "")
	as_of != ""
	as_of != null
	recorded_at := object.get(input.resource, "recorded_at", "")
	recorded_at != ""
	recorded_at != null
	parse_ts_ns(recorded_at) > parse_ts_ns(as_of)
}

deny contains "delete_requires_approval" if {
	input.action == "delete_evidence"
	not approval_present
}

deny contains "delete_requires_owner" if {
	input.action == "delete_evidence"
	not input.actor.role == "owner"
}

deny contains "external_share_requires_owner" if {
	input.action == "external_share"
	not input.actor.role == "owner"
}

deny contains "external_share_requires_approval" if {
	input.action == "external_share"
	not approval_present
}

deny contains "restricted_case_cannot_be_shared" if {
	input.action == "external_share"
	object.get(input.case, "classification", "") == "restricted"
}

# --- cloud LLM -------------------------------------------------------------

deny contains "cloud_llm_requires_approval" if {
	input.action == "cloud_llm"
	not approval_present
}

deny contains "cloud_llm_taint_b_forbidden" if {
	input.action == "cloud_llm"
	input.resource.taint == "B"
}

deny contains "cloud_llm_restricted_forbidden" if {
	input.action == "cloud_llm"
	input.resource.classification == "restricted"
}

# --- budget ----------------------------------------------------------------

deny contains "budget_exceeded" if {
	input.action == "run_play"
	object.get(input.resource, "spend_usd", 0) > object.get(input.context, "budget_usd", 0)
}

# --- port scanning ---------------------------------------------------------

deny contains "port_scan_requires_authorization" if {
	input.action == "port_scan"
	not authorized_target
}

deny contains "port_scan_requires_case_authorization" if {
	input.action == "port_scan"
	not object.get(input.case, "auth_reference", "")
}

authorized_target if {
	input.resource.host in object.get(input.case, "authorized_targets", [])
}

# --- person merge ----------------------------------------------------------

deny contains "person_merge_requires_approval" if {
	input.action == "merge_person"
	not approval_present
}

deny contains "person_merge_requires_human_confirmation" if {
	input.action == "merge_person"
	not object.get(input.context, "human_confirmed", false) == true
}

deny contains "person_merge_role_insufficient" if {
	input.action == "merge_person"
	not merge_roles[input.actor.role]
}

deny contains "merge_must_be_reversible" if {
	input.action == "merge_person"
	object.get(input.context, "reversible", true) != true
}

# --- helper predicates -----------------------------------------------------

parse_ts_ns(s) := ns if {
	is_string(s)
	ns := time.parse_rfc3339_ns(s)
} else := ns if {
	is_string(s)
	regex.match(`^\d{4}-\d{2}-\d{2}$`, s)
	ns := time.parse_rfc3339_ns(concat("", [s, "T00:00:00Z"]))
}

approval_present if {
	object.get(input.context, "approval_id", "") != ""
}

host_of(url) := host if {
	trimmed := trim_prefix(trim_prefix(url, "https://"), "http://")
	host := split(split(trimmed, "/")[0], ":")[0]
}

extension_of(url) := ext if {
	frag := split(url, "#")[0]
	queryless := split(frag, "?")[0]
	parts := split(queryless, ".")
	ext := lower(parts[count(parts) - 1])
}

# --- decision --------------------------------------------------------------

allow if {
	count(deny) == 0
	valid_role
}

# Obligations are side-effects the caller MUST perform when the action is allowed.
obligations contains "isolate_egress" if {
	input.action == "fetch_url"
	input.resource.taint == "B"
}

obligations contains "record_taint_b" if {
	input.resource.taint == "B"
}

obligations contains "bagit_bundle" if {
	input.action == "export_evidence"
}

obligations contains "record_approval" if {
	approval_present
}

obligations contains "audit_log" if {
	allow
}
