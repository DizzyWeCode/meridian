/**
 * Response shapes for every endpoint the console reads.
 *
 * These mirror the backend as it exists in packages/api/app.py and
 * packages/fabric/queries.py. Fields the API may not send yet stay optional so
 * the UI renders "—" instead of crashing; fields that exist only in older or
 * planned contract variants are accepted too, because the console must survive
 * the backend landing its Phase 3 routes in either order.
 */

// -- taint -------------------------------------------------------------------

export type Taint = 'A' | 'B' | 'C';

export const MAX_PAYLOAD_BYTES = 262_144;

// -- health ------------------------------------------------------------------

export interface HealthzResponse {
  status?: string; // "ok" | "degraded"
  db?: boolean;
  workspace_id?: string | null;
  counts?: {
    observations?: number;
    entities?: number;
    edges?: number;
    cases?: number;
    evidence?: number;
  } | null;
  /** SearchRouter().status() — an object in the current backend. */
  search?: { postgres?: boolean; meilisearch?: boolean; fallback?: string } | string | null;
  startup_error?: string | null;
}

// -- cases -------------------------------------------------------------------

export interface CaseRow {
  id: string;
  /** Console route key: the API resolves `code` or `id` in GET /v1/cases/{ref}. */
  code?: string;
  /** Convenience alias computed client-side (code, falling back to id). */
  ref?: string;
  title?: string;
  status?: string; // intake | triage | active | closed | archived
  classification?: string;
  client_ref?: string | null;
  jurisdiction?: string | null;
  legal_basis?: string;
  auth_reference?: string;
  scope_note?: string | null;
  created_at?: string | null;
  updated_at?: string | null;
  closed_at?: string | null;
  observation_count?: number;
}

export interface CaseListResponse {
  items?: CaseRow[];
  /** Legacy/contract variant. */
  cases?: CaseRow[];
  count?: number;
}

// -- observations ------------------------------------------------------------

export interface ObservationEntityRef {
  entity_id: string;
  role?: string | null;
  type?: string | null;
  canonical_name?: string | null;
  kind?: string | null;
  value_norm?: string | null;
}

export interface ObservationRow {
  id: string;
  case_id?: string | null;
  case_ref?: string | null;
  case_code?: string | null;
  adapter?: string | null;
  adapter_version?: string | null;
  schema_version?: number | null;
  source_uri?: string | null;
  source_hash?: string | null;
  collected_at?: string | null;
  observed_at?: string | null;
  ingested_at?: string | null;
  taint?: string | null;
  legal_basis?: string | null;
  auth_reference?: string | null;
  confidence?: number | null;
  payload?: Record<string, unknown> | null;
  created_at?: string | null;
  evidence_sha256?: string | null;
  evidence_size?: number | null;
  // NOTE: the backend also returns `evidence_path` on this row. It is a storage
  // pointer and is deliberately absent from this type so the console physically
  // cannot render it (docs/03 §8: no payload path anywhere).
  role?: string | null;
  /** FTS rank, present on postgres search rows only. */
  rank?: number;
  /** Populated by GET /v1/observations/{id}. */
  entities?: ObservationEntityRef[];
}

export interface ObservationListResponse {
  case_id?: string;
  entity_id?: string;
  items?: ObservationRow[];
  count?: number;
}

// -- entities ----------------------------------------------------------------

export interface EntityKeyRow {
  kind?: string;
  value_norm?: string;
  value_raw?: string;
  confidence?: number | null;
}

export interface EntityRow {
  id: string;
  workspace_id?: string;
  type?: string;
  canonical_name?: string;
  confidence?: number | string | null;
  risk?: string | null;
  taint?: string | null;
  summary_md?: string | null;
  created_at?: string | null;
  updated_at?: string | null;
  kind?: string;
  value_norm?: string;
  keys?: EntityKeyRow[];
  observation_count?: number;
}

export interface NeighborRow {
  id: string;
  predicate?: string | null;
  confidence?: number | string | null;
  taint?: string | null;
  valid_from?: string | null;
  valid_to?: string | null;
  recorded_at?: string | null;
  observation_id?: string | null;
  subject_id: string;
  subject_name?: string | null;
  subject_type?: string | null;
  object_id: string;
  object_name?: string | null;
  object_type?: string | null;
  direction?: 'out' | 'in' | string;
}

export interface EntityListResponse {
  entity_id?: string;
  items?: NeighborRow[] | ObservationRow[];
  count?: number;
}

// -- search ------------------------------------------------------------------
// GET /v1/search returns TWO arrays (entities + observations), not one list.

export interface EntityHit {
  id: string;
  type?: string | null;
  canonical_name?: string | null;
  confidence?: number | string | null;
  score?: number | null;
}

/** Postgres rows carry payload/legal_basis/rank; Meilisearch hits carry text/victim_name. */
export interface ObservationHit extends ObservationRow {
  text?: string | null;
  victim_name?: string | null;
  group_name?: string | null;
}

export interface SearchResponse {
  query?: string;
  backend?: string; // "meilisearch" | "postgres-fts" | "postgres-ilike"
  entities?: EntityHit[];
  observations?: ObservationHit[];
  /** Single-list contract variant, accepted defensively. */
  results?: Array<Partial<EntityHit> & Partial<ObservationHit>>;
}

// -- stats -------------------------------------------------------------------
// Current backend nests cases/evidence objects; older contract used flat ints.

export interface StatsResponse {
  cases?: { total?: number; by_status?: Record<string, number> } | number;
  entities?: number | { total?: number };
  observations?: number;
  edges?: number;
  evidence?: { count?: number; bytes?: number; by_taint?: Record<string, number> } | number;
  approvals_pending?: number;
  pending_approvals?: number;
  runs_active?: number;
  alerts_24h?: number;
  claims_24h?: number;
  groups_monitored?: number;
}

// -- audit -------------------------------------------------------------------

export interface AuditEntry {
  id?: string;
  /** Current backend column. */
  at?: string | null;
  /** Contract variant. */
  created_at?: string | null;
  actor_id?: string | null;
  actor_label?: string | null;
  actor?: string | null;
  action?: string;
  resource_type?: string | null;
  entity_type?: string | null;
  resource_id?: string | null;
  entity_id?: string | null;
  detail?: Record<string, unknown> | string | null;
  prev_hash?: string | null;
  entry_hash?: string;
}

export interface AuditListResponse {
  entries?: AuditEntry[];
  items?: AuditEntry[];
  results?: AuditEntry[];
  rows?: AuditEntry[];
  count?: number;
}

// -- evidence ----------------------------------------------------------------

export interface CustodyEvent {
  action?: string | null;
  actor_id?: string | null;
  actor_label?: string | null;
  note?: string | null;
  sha256_at_event?: string | null;
  at?: string | null;
}

export interface EvidenceRow {
  id: string;
  case_id?: string | null;
  case_code?: string | null;
  sha256?: string | null;
  size_bytes?: number | null;
  mime?: string | null;
  original_name?: string | null;
  origin_uri?: string | null;
  taint?: string | null;
  verified_at?: string | null;
  custody_count?: number | null;
  created_at?: string | null;
  /** Only on GET /v1/evidence/{id}. */
  custody?: CustodyEvent[];
  /** Contract variant used by some writers. */
  entry_hash?: string | null;
}

// -- approvals ---------------------------------------------------------------

export interface ApprovalRow {
  id: string;
  case_id?: string | null;
  case_code?: string | null;
  run_id?: string | null;
  step_id?: string | null;
  action?: string | null;
  resource?: string | null;
  reason?: string | null;
  status?: string | null; // pending | approved | denied
  decided_by?: string | null;
  decided_by_name?: string | null;
  decided_at?: string | null;
  decision_note?: string | null;
  expires_at?: string | null;
  created_at?: string | null;
  title?: string | null;
}

export interface ApprovalListResponse {
  items?: ApprovalRow[];
  approvals?: ApprovalRow[];
  count?: number;
}

// -- tools -------------------------------------------------------------------

export interface ToolRow {
  name?: string;
  kind?: string | null;
  version?: string | null;
  taint_max?: string | null;
  enabled?: boolean | null;
  health?: string | null;
  manifest?: Record<string, unknown> | string | null;
}

export interface ToolListResponse {
  items?: ToolRow[];
  tools?: ToolRow[];
  count?: number;
}

// -- auth --------------------------------------------------------------------

export interface MeResponse {
  id?: string;
  username?: string;
  email?: string;
  display_name?: string;
  role?: string;
  workspace_id?: string;
}

export interface LoginResponse {
  ok?: boolean;
  token?: string;
  user?: MeResponse;
}

export interface LogoutResponse {
  ok?: boolean;
}


// -- graph (Phase 4) ---------------------------------------------------------

export interface GraphNode {
  id: string;
  type?: string | null;
  canonical_name?: string | null;
  kind?: string | null;
  value_norm?: string | null;
  confidence?: number | string | null;
  risk?: string | null;
  taint?: string | null;
  degree?: number | null;
  observation_count?: number | null;
  keys?: EntityKeyRow[];
}

export interface GraphEdge {
  id: string;
  source?: string;
  target?: string;
  subject_id?: string;
  object_id?: string;
  predicate?: string | null;
  confidence?: number | string | null;
  taint?: string | null;
  valid_from?: string | null;
  valid_to?: string | null;
  recorded_at?: string | null;
  observation_id?: string | null;
  observation?: ObservationRow | null;
}

export interface GraphSubgraphResponse {
  nodes?: GraphNode[];
  edges?: GraphEdge[];
  truncated?: boolean;
  total_nodes?: number;
  as_of?: string | null;
}

export interface GraphNeighborsResponse {
  entity_id?: string;
  nodes?: GraphNode[];
  edges?: GraphEdge[];
  items?: NeighborRow[];
}

export interface GraphPathResponse {
  src?: string;
  dst?: string;
  found?: boolean;
  node_ids?: string[];
  edge_ids?: string[];
  nodes?: GraphNode[];
  edges?: GraphEdge[];
  observations?: ObservationRow[];
  length?: number;
}

export interface GraphFilterConfig {
  case_id?: string;
  entity_type?: string;
  predicate?: string;
  min_confidence?: number;
  as_of?: string;
  hide_isolates?: boolean;
  layout?: string;
}

export interface SavedGraphView {
  id: string;
  name: string;
  surface?: string;
  config?: GraphFilterConfig;
  created_by?: string | null;
  created_at?: string | null;
}

export interface GraphViewsResponse {
  items?: SavedGraphView[];
  views?: SavedGraphView[];
  count?: number;
}

// -- entity resolution (Phase 4) ---------------------------------------------

export interface ERCandidateEntity {
  id: string;
  type?: string | null;
  canonical_name?: string | null;
  taint?: string | null;
  confidence?: number | string | null;
  keys?: EntityKeyRow[];
  edge_count?: number | null;
  observation_count?: number | null;
}

export interface ERCandidate {
  id?: string;
  from_id?: string;
  into_id?: string;
  source_entity?: string;
  target_entity?: string;
  from_entity?: ERCandidateEntity;
  into_entity?: ERCandidateEntity;
  score?: number | null;
  reasons?: string[];
  requires_approval?: boolean;
  entity_type?: string | null;
}

export interface EntityMergeRecord {
  id: string;
  source_entity?: string;
  target_entity?: string;
  from_id?: string;
  into_id?: string;
  source_name?: string | null;
  target_name?: string | null;
  moved_keys?: EntityKeyRow[];
  moved_edges?: Array<{ id?: string; predicate?: string; direction?: string } | string>;
  rationale?: string | null;
  reason?: string | null;
  approval_id?: string | null;
  reversed_at?: string | null;
  created_at?: string | null;
}

export interface ERCandidatesResponse {
  items?: ERCandidate[];
  candidates?: ERCandidate[];
  recent_merges?: EntityMergeRecord[];
  merges?: EntityMergeRecord[];
  count?: number;
}

export interface MergeEntityInput {
  from_id: string;
  into_id: string;
  reason: string;
  approval_id?: string;
  human_confirmed?: boolean;
}

export interface SplitEntityInput {
  merge_id: string;
  reason: string;
}
