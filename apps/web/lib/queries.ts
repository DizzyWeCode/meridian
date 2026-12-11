'use client';

/**
 * Every backend read/write the console performs lives here. Components never
 * call fetch directly (docs/03 §13) — they call these hooks so caching,
 * retry policy and honest-empty handling stay in one place.
 */

import * as React from 'react';
import {
  useMutation,
  useQuery,
  useQueryClient,
  type UseQueryOptions,
} from '@tanstack/react-query';
import { api, ApiError } from '@/lib/api';
import type {
  ApprovalListResponse,
  ApprovalRow,
  AuditEntry,
  AuditListResponse,
  CaseListResponse,
  CaseRow,
  ERCandidate,
  ERCandidatesResponse,
  EntityHit,
  EntityListResponse,
  EntityMergeRecord,
  EntityRow,
  GraphEdge,
  GraphFilterConfig,
  GraphNeighborsResponse,
  GraphNode,
  GraphPathResponse,
  GraphSubgraphResponse,
  GraphViewsResponse,
  HealthzResponse,
  LoginResponse,
  LogoutResponse,
  MeResponse,
  MergeEntityInput,
  NeighborRow,
  ObservationHit,
  ObservationListResponse,
  ObservationRow,
  SavedGraphView,
  SearchResponse,
  SplitEntityInput,
  StatsResponse,
  ToolListResponse,
  ToolRow,
} from '@/lib/types';

/** Pull a list out of whichever envelope key the backend used. */
export function pickArray<T>(data: unknown, keys: string[]): T[] {
  if (Array.isArray(data)) return data as T[];
  if (data && typeof data === 'object') {
    for (const key of keys) {
      const value = (data as Record<string, unknown>)[key];
      if (Array.isArray(value)) return value as T[];
    }
  }
  return [];
}

/** Accept both the nested stats object and the flat contract variant. */
export function countOf(value: unknown): number | null {
  if (typeof value === 'number' && Number.isFinite(value)) return value;
  if (value && typeof value === 'object') {
    const obj = value as Record<string, unknown>;
    for (const key of ['total', 'count', 'value']) {
      const inner = obj[key];
      if (typeof inner === 'number' && Number.isFinite(inner)) return inner;
    }
  }
  return null;
}

const RETRY = (failureCount: number, error: unknown): boolean => {
  if (error instanceof ApiError && (error.isNotFound || error.isUnauthorized)) return false;
  return failureCount < 1;
};

// -- health ------------------------------------------------------------------

export function useHealthz() {
  return useQuery<HealthzResponse>({
    queryKey: ['healthz'],
    queryFn: () => api.get<HealthzResponse>('/healthz'),
    refetchInterval: 30_000,
    retry: RETRY,
  });
}

// -- stats + derived badges --------------------------------------------------

export interface StatsSnapshot {
  available: boolean;
  cases: number | null;
  casesByStatus: Record<string, number>;
  entities: number | null;
  observations: number | null;
  edges: number | null;
  evidence: number | null;
  evidenceBytes: number | null;
  evidenceByTaint: Record<string, number>;
  approvals: number | null;
  runs: number | null;
  alerts24h: number | null;
  claims24h: number | null;
  groupsMonitored: number | null;
}

export function useStats() {
  return useQuery<StatsResponse>({
    queryKey: ['stats'],
    queryFn: () => api.get<StatsResponse>('/v1/stats'),
    retry: RETRY,
    staleTime: 15_000,
  });
}

export function useStatsSnapshot(): StatsSnapshot {
  const { data, isSuccess } = useStats();
  if (!data || !isSuccess) {
    return {
      available: false,
      cases: null,
      casesByStatus: {},
      entities: null,
      observations: null,
      edges: null,
      evidence: null,
      evidenceBytes: null,
      evidenceByTaint: {},
      approvals: null,
      runs: null,
      alerts24h: null,
      claims24h: null,
      groupsMonitored: null,
    };
  }
  const casesByStatus =
    data.cases && typeof data.cases === 'object' ? (data.cases.by_status ?? {}) : {};
  const evidenceObj =
    data.evidence && typeof data.evidence === 'object' ? data.evidence : null;
  return {
    available: true,
    cases: countOf(data.cases),
    casesByStatus,
    entities: countOf(data.entities),
    observations: countOf(data.observations),
    edges: countOf(data.edges),
    evidence: countOf(data.evidence),
    evidenceBytes: evidenceObj?.bytes ?? null,
    evidenceByTaint: evidenceObj?.by_taint ?? {},
    approvals: countOf(data.approvals_pending ?? data.pending_approvals),
    runs: countOf(data.runs_active),
    alerts24h: countOf(data.alerts_24h),
    claims24h: countOf(data.claims_24h),
    groupsMonitored: countOf(data.groups_monitored),
  };
}

/** Sidebar live badges from /v1/stats (docs/03 §1). */
export function badgesFromStats(s: StatsSnapshot) {
  return {
    approvals: s.approvals ?? 0,
    runs: s.runs ?? 0,
    dls: s.claims24h ?? 0,
    dlsReported: s.claims24h !== null,
  };
}

// -- cases -------------------------------------------------------------------

export function useCases(options?: Partial<UseQueryOptions<CaseListResponse>>) {
  return useQuery<CaseListResponse>({
    queryKey: ['cases'],
    queryFn: () => api.get<CaseListResponse>('/v1/cases', { limit: 500 }),
    retry: RETRY,
    ...options,
  });
}

/** Case rows with the console's `ref` alias (code, else id) filled in. */
export function useCaseRows(): CaseRow[] {
  const { data } = useCases();
  return React.useMemo(
    () =>
      pickArray<CaseRow>(data, ['items', 'cases']).map((c) => ({
        ...c,
        ref: c.code ?? c.id,
      })),
    [data],
  );
}

export function useCase(ref: string | undefined) {
  return useQuery<CaseRow>({
    queryKey: ['case', ref],
    queryFn: () => api.get<CaseRow>(`/v1/cases/${encodeURIComponent(ref as string)}`),
    enabled: Boolean(ref),
    retry: RETRY,
  });
}

export interface CreateCaseInput {
  code: string;
  title: string;
  legal_basis: string;
  auth_reference: string;
  client_ref?: string;
  jurisdiction?: string;
  classification?: string;
  scope_note?: string;
}

export function useCreateCase() {
  const qc = useQueryClient();
  return useMutation<CaseRow, ApiError, CreateCaseInput>({
    mutationFn: (input) =>
      api.post<CaseRow>(
        '/v1/cases',
        Object.fromEntries(Object.entries(input).filter(([, v]) => v !== '')),
      ),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['cases'] });
      void qc.invalidateQueries({ queryKey: ['stats'] });
    },
  });
}

export function useCaseObservations(ref: string | undefined, limit = 500) {
  return useQuery<ObservationListResponse>({
    queryKey: ['case-observations', ref, limit],
    queryFn: () =>
      api.get<ObservationListResponse>(
        `/v1/cases/${encodeURIComponent(ref as string)}/observations`,
        { limit },
      ),
    enabled: Boolean(ref),
    retry: RETRY,
  });
}

// -- entities ----------------------------------------------------------------

function useEntityQuery(kind?: string, value?: string, path = '') {
  return useQuery<EntityRow | EntityListResponse | ObservationListResponse>({
    queryKey: ['entity', kind, value, path],
    queryFn: () =>
      api.get<EntityRow | EntityListResponse | ObservationListResponse>(
        `/v1/entities/${encodeURIComponent(kind as string)}/${encodeURIComponent(
          value as string,
        )}${path}`,
      ),
    enabled: Boolean(kind && value),
    retry: RETRY,
  });
}

export function useEntity(kind?: string, value?: string) {
  return useEntityQuery(kind, value) as ReturnType<typeof useQuery<EntityRow>>;
}

export function useEntityObservations(kind?: string, value?: string, limit = 200) {
  const query = useEntityQuery(kind, value, '/observations', );
  const items = React.useMemo(
    () => pickArray<ObservationRow>(query.data, ['items']),
    [query.data],
  );
  return { ...query, observations: items };
}

export function useEntityNeighbors(kind?: string, value?: string, limit = 200) {
  const query = useEntityQuery(kind, value, '/neighbors');
  const neighbors = React.useMemo(
    () => pickArray<NeighborRow>(query.data, ['items']),
    [query.data],
  );
  return { ...query, neighbors };
}

// -- observations ------------------------------------------------------------

export function useObservation(id: string | undefined) {
  return useQuery<ObservationRow>({
    queryKey: ['observation', id],
    queryFn: () => api.get<ObservationRow>(`/v1/observations/${encodeURIComponent(id as string)}`),
    enabled: Boolean(id),
    retry: RETRY,
  });
}

export interface ObservationEnvelopeInput {
  adapter: string;
  adapter_version: string;
  /** Optional provenance pointer; the console's manual sheet omits it. */
  source_uri?: string;
  /** Lowercase sha256 hex of the canonical payload JSON (computed in-browser). */
  source_hash: string;
  taint: 'A' | 'B' | 'C';
  legal_basis?: string;
  observed_at?: string;
  case_id?: string | null;
  payload: Record<string, unknown>;
}

/** POST /v1/observations response (packages/api/app.py `ingest`). */
export interface IngestResponse {
  /** Number of envelopes submitted in this request. */
  count?: number;
  /** How many were skipped as (adapter, source_hash) duplicates. */
  deduplicated?: number;
  items?: unknown[];
}

export function useIngestObservation() {
  const qc = useQueryClient();
  return useMutation<IngestResponse, ApiError, ObservationEnvelopeInput>({
    mutationFn: (envelope) => api.post<IngestResponse>('/v1/observations', envelope),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['stats'] });
      void qc.invalidateQueries({ queryKey: ['audit'] });
      void qc.invalidateQueries({ queryKey: ['cases'] });
      void qc.invalidateQueries({ queryKey: ['case-observations'] });
      void qc.invalidateQueries({ queryKey: ['entity'] });
      void qc.invalidateQueries({ queryKey: ['search'] });
    },
  });
}

// -- search ------------------------------------------------------------------

export interface SearchView {
  backend?: string;
  entities: EntityHit[];
  observations: ObservationHit[];
}

export function useSearch(q: string, limit = 30) {
  const query = q.trim();
  return useQuery<SearchView>({
    queryKey: ['search', query, limit],
    queryFn: async () => {
      const data = await api.get<SearchResponse>('/v1/search', { q: query, limit });
      const legacy = pickArray<Partial<EntityHit> & Partial<ObservationHit>>(data, ['results']);
      return {
        backend: data.backend,
        entities: pickArray<EntityHit>(data, ['entities']),
        observations: pickArray<ObservationHit>(data, ['observations', 'items']),
        // Contract variant: a single combined list.
        ...(legacy.length > 0 && !data.entities && !data.observations
          ? {
              entities: legacy.filter((r) => 'canonical_name' in r) as EntityHit[],
              observations: legacy.filter((r) => 'payload' in r || 'text' in r) as ObservationHit[],
            }
          : {}),
      };
    },
    enabled: query.length >= 2,
    retry: RETRY,
    staleTime: 10_000,
  });
}

// -- audit -------------------------------------------------------------------

export function useAudit(params: { limit?: number; action?: string; actor?: string } = {}) {
  const { limit = 100, action = '', actor = '' } = params;
  return useQuery<AuditListResponse>({
    queryKey: ['audit', limit, action, actor],
    queryFn: () =>
      api.get<AuditListResponse>('/v1/audit', {
        limit,
        ...(action ? { action } : {}),
        ...(actor ? { actor } : {}),
      }),
    retry: RETRY,
    staleTime: 10_000,
  });
}

export function useAuditEntries(params: { limit?: number; action?: string; actor?: string } = {}) {
  const query = useAudit(params);
  const entries = React.useMemo(
    () => pickArray<AuditEntry>(query.data, ['entries', 'items', 'results', 'rows']),
    [query.data],
  );
  return { ...query, entries };
}

// -- evidence ----------------------------------------------------------------

export interface EvidenceListResponse {
  items?: import('@/lib/types').EvidenceRow[];
  count?: number;
}

export function useEvidence(params: { case?: string; taint?: string; limit?: number } = {}) {
  const { case: caseRef = '', taint = '', limit = 200 } = params;
  return useQuery<EvidenceListResponse>({
    queryKey: ['evidence', caseRef, taint, limit],
    queryFn: () =>
      api.get<EvidenceListResponse>('/v1/evidence', {
        limit,
        ...(caseRef ? { case: caseRef } : {}),
        ...(taint ? { taint } : {}),
      }),
    retry: RETRY,
  });
}

export function useEvidenceRows(
  params: { case?: string; taint?: string; limit?: number } = {},
): import('@/lib/types').EvidenceRow[] {
  const { data } = useEvidence(params);
  return React.useMemo(() => pickArray(data, ['items']), [data]);
}

export function useEvidenceDetail(id: string | undefined) {
  return useQuery<import('@/lib/types').EvidenceRow>({
    queryKey: ['evidence', id],
    queryFn: () =>
      api.get<import('@/lib/types').EvidenceRow>(
        `/v1/evidence/${encodeURIComponent(id as string)}`,
      ),
    enabled: Boolean(id),
    retry: RETRY,
  });
}

export interface RegisterEvidenceInput {
  sha256: string;
  size_bytes: number;
  taint: string;
  mime?: string;
  original_name?: string;
  origin_uri?: string;
  note?: string;
  case_id?: string | null;
}

export function useRegisterEvidence() {
  const qc = useQueryClient();
  return useMutation<import('@/lib/types').EvidenceRow, ApiError, RegisterEvidenceInput>({
    mutationFn: (input) =>
      api.post(
        '/v1/evidence',
        Object.fromEntries(Object.entries(input).filter(([, v]) => v !== undefined && v !== '')),
      ),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['evidence'] });
      void qc.invalidateQueries({ queryKey: ['stats'] });
      void qc.invalidateQueries({ queryKey: ['audit'] });
    },
  });
}

// -- approvals ---------------------------------------------------------------

export function useApprovals(status = '') {
  return useQuery<ApprovalListResponse>({
    queryKey: ['approvals', status],
    queryFn: () =>
      api.get<ApprovalListResponse>('/v1/approvals', status ? { status } : {}),
    retry: RETRY,
    staleTime: 10_000,
  });
}

export function useApprovalRows(status = ''): ApprovalRow[] {
  const { data } = useApprovals(status);
  return React.useMemo(() => pickArray<ApprovalRow>(data, ['items', 'approvals']), [data]);
}

// -- tools -------------------------------------------------------------------

export function useTools() {
  return useQuery<ToolListResponse>({
    queryKey: ['tools'],
    queryFn: () => api.get<ToolListResponse>('/v1/tools'),
    retry: RETRY,
  });
}

export function useToolRows(): ToolRow[] {
  const { data } = useTools();
  return React.useMemo(() => pickArray<ToolRow>(data, ['items', 'tools']), [data]);
}

// -- auth --------------------------------------------------------------------

export function useAuthMe() {
  return useQuery<MeResponse | null>({
    queryKey: ['auth', 'me'],
    queryFn: async () => {
      try {
        return await api.get<MeResponse>('/v1/auth/me');
      } catch (error) {
        // 404 = auth service not deployed yet, 401 = no session. Both mean
        // "no session information", not "the console is broken".
        if (error instanceof ApiError && (error.isNotFound || error.isUnauthorized)) return null;
        throw error;
      }
    },
    retry: false,
    staleTime: 60_000,
  });
}

export function useLogin() {
  const qc = useQueryClient();
  return useMutation<{ ok?: boolean }, ApiError, { username: string; password: string }>({
    mutationFn: (credentials) => api.post<LoginResponse>('/v1/auth/login', credentials),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['auth'] });
    },
  });
}

export function useLogout() {
  const qc = useQueryClient();
  return useMutation<unknown, ApiError, void>({
    mutationFn: () => api.post('/v1/auth/logout', {}),
    onSuccess: () => {
      qc.setQueryData(['auth', 'me'], null);
    },
  });
}

// -- notifications (derived from /v1/stats + /healthz) -----------------------

export interface DerivedNotification {
  tone: 'red' | 'amber' | 'cyan';
  text: string;
  href: string;
}

export function useNotifications(): DerivedNotification[] {
  const health = useHealthz();
  const stats = useStatsSnapshot();

  return React.useMemo(() => {
    const notes: DerivedNotification[] = [];
    if (health.isError) {
      notes.push({
        tone: 'red',
        text: 'Backend unreachable at /backend/healthz.',
        href: '/',
      });
    } else if (health.data && health.data.status !== 'ok') {
      notes.push({
        tone: 'amber',
        text: `Backend degraded (${health.data.status ?? 'unknown'}).`,
        href: '/',
      });
    }
    if ((stats.approvals ?? 0) > 0) {
      notes.push({
        tone: 'amber',
        text: `${stats.approvals} approval${stats.approvals === 1 ? '' : 's'} pending review.`,
        href: '/approvals',
      });
    }
    if ((stats.claims24h ?? 0) > 0) {
      notes.push({
        tone: 'cyan',
        text: `${stats.claims24h} DLS claim${stats.claims24h === 1 ? '' : 's'} in the last 24h.`,
        href: '/dls',
      });
    }
    return notes;
  }, [health.isError, health.data, stats.approvals, stats.claims24h]);
}


// -- graph & entity resolution (Phase 4) -------------------------------------

export interface GraphSubgraphParams {
  case_id?: string;
  entity_type?: string;
  predicate?: string;
  min_confidence?: number;
  as_of?: string;
  hide_isolates?: boolean;
  limit?: number;
}

/** Normalize edge endpoints regardless of whether the API used source/target or subject_id/object_id. */
export function normalizeGraphEdge(edge: GraphEdge): GraphEdge & { source: string; target: string } {
  return {
    ...edge,
    source: edge.source ?? edge.subject_id ?? '',
    target: edge.target ?? edge.object_id ?? '',
  };
}

export function useGraphSubgraph(params: GraphSubgraphParams, enabled = true) {
  const {
    case_id = '',
    entity_type = '',
    predicate = '',
    min_confidence,
    as_of = '',
    hide_isolates = false,
    limit = 2000,
  } = params;

  return useQuery<{
    nodes: GraphNode[];
    edges: Array<GraphEdge & { source: string; target: string }>;
    truncated: boolean;
    total_nodes?: number;
    as_of?: string | null;
  }>({
    queryKey: [
      'graph-subgraph',
      case_id,
      entity_type,
      predicate,
      min_confidence ?? null,
      as_of,
      hide_isolates,
      limit,
    ],
    queryFn: async () => {
      const data = await api.get<GraphSubgraphResponse>('/v1/graph/subgraph', {
        limit,
        ...(case_id ? { case_id } : {}),
        ...(entity_type ? { entity_type } : {}),
        ...(predicate ? { predicate } : {}),
        ...(typeof min_confidence === 'number' && min_confidence > 0
          ? { min_confidence }
          : {}),
        ...(as_of ? { as_of } : {}),
        ...(hide_isolates ? { hide_isolates: 'true' } : {}),
      });
      const nodes = pickArray<GraphNode>(data, ['nodes']);
      const edges = pickArray<GraphEdge>(data, ['edges'])
        .map(normalizeGraphEdge)
        .filter((e) => e.source && e.target);
      return {
        nodes,
        edges,
        truncated: Boolean(data.truncated),
        total_nodes: data.total_nodes,
        as_of: data.as_of,
      };
    },
    enabled,
    retry: RETRY,
    staleTime: 15_000,
  });
}

export function useExpandGraphNeighbors() {
  return useMutation<
    {
      nodes: GraphNode[];
      edges: Array<GraphEdge & { source: string; target: string }>;
    },
    ApiError,
    { entity_id: string; as_of?: string }
  >({
    mutationFn: async ({ entity_id, as_of }) => {
      const data = await api.get<GraphNeighborsResponse>(
        `/v1/graph/neighbors/${encodeURIComponent(entity_id)}`,
        as_of ? { as_of } : undefined,
      );
      const nodes = pickArray<GraphNode>(data, ['nodes']);
      const rawEdges = pickArray<GraphEdge>(data, ['edges']);
      if (rawEdges.length > 0) {
        return {
          nodes,
          edges: rawEdges.map(normalizeGraphEdge).filter((e) => e.source && e.target),
        };
      }
      // Fallback if backend returns NeighborRow[] under `items`
      const items = pickArray<NeighborRow>(data, ['items']);
      const nodeMap = new Map<string, GraphNode>();
      const edges: Array<GraphEdge & { source: string; target: string }> = [];
      for (const item of items) {
        if (item.subject_id && !nodeMap.has(item.subject_id)) {
          nodeMap.set(item.subject_id, {
            id: item.subject_id,
            canonical_name: item.subject_name ?? item.subject_id,
            type: item.subject_type ?? 'other',
          });
        }
        if (item.object_id && !nodeMap.has(item.object_id)) {
          nodeMap.set(item.object_id, {
            id: item.object_id,
            canonical_name: item.object_name ?? item.object_id,
            type: item.object_type ?? 'other',
          });
        }
        if (item.subject_id && item.object_id) {
          edges.push({
            id: item.id,
            source: item.subject_id,
            target: item.object_id,
            predicate: item.predicate,
            confidence: item.confidence,
            taint: item.taint,
            valid_from: item.valid_from,
            valid_to: item.valid_to,
            recorded_at: item.recorded_at,
            observation_id: item.observation_id,
          });
        }
      }
      return {
        nodes: nodes.length > 0 ? nodes : Array.from(nodeMap.values()),
        edges,
      };
    },
  });
}

export function useGraphPath(src?: string | null, dst?: string | null, as_of?: string) {
  return useQuery<GraphPathResponse>({
    queryKey: ['graph-path', src ?? null, dst ?? null, as_of ?? ''],
    queryFn: () =>
      api.get<GraphPathResponse>('/v1/graph/path', {
        src: src as string,
        dst: dst as string,
        ...(as_of ? { as_of } : {}),
      }),
    enabled: Boolean(src && dst && src !== dst),
    retry: RETRY,
  });
}

export function useGraphViews() {
  const query = useQuery<GraphViewsResponse>({
    queryKey: ['graph-views'],
    queryFn: () => api.get<GraphViewsResponse>('/v1/graph/views'),
    retry: RETRY,
    staleTime: 30_000,
  });
  const views = React.useMemo(
    () => pickArray<SavedGraphView>(query.data, ['items', 'views']),
    [query.data],
  );
  return { ...query, views };
}

export function useSaveGraphView() {
  const qc = useQueryClient();
  return useMutation<SavedGraphView, ApiError, { name: string; config: GraphFilterConfig }>({
    mutationFn: (body) =>
      api.post<SavedGraphView>('/v1/graph/views', {
        name: body.name,
        surface: 'graph',
        config: body.config,
      }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['graph-views'] });
    },
  });
}

export function useERCandidates(enabled = true) {
  const query = useQuery<ERCandidatesResponse>({
    queryKey: ['er-candidates'],
    queryFn: () => api.get<ERCandidatesResponse>('/v1/er/candidates'),
    enabled,
    retry: RETRY,
    staleTime: 15_000,
  });
  const candidates = React.useMemo(
    () => pickArray<ERCandidate>(query.data, ['items', 'candidates']),
    [query.data],
  );
  const recentMerges = React.useMemo(
    () => pickArray<EntityMergeRecord>(query.data, ['recent_merges', 'merges']),
    [query.data],
  );
  return { ...query, candidates, recentMerges };
}

export function useMergeEntities() {
  const qc = useQueryClient();
  return useMutation<EntityMergeRecord, ApiError, MergeEntityInput>({
    mutationFn: (input) =>
      api.post<EntityMergeRecord>(
        '/v1/entities/merge',
        Object.fromEntries(Object.entries(input).filter(([, v]) => v !== undefined && v !== '')),
      ),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['er-candidates'] });
      void qc.invalidateQueries({ queryKey: ['graph-subgraph'] });
      void qc.invalidateQueries({ queryKey: ['entity'] });
      void qc.invalidateQueries({ queryKey: ['audit'] });
      void qc.invalidateQueries({ queryKey: ['stats'] });
    },
  });
}

export function useSplitEntity() {
  const qc = useQueryClient();
  return useMutation<{ ok?: boolean; reversed_at?: string }, ApiError, SplitEntityInput>({
    mutationFn: (input) => api.post('/v1/entities/split', input),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['er-candidates'] });
      void qc.invalidateQueries({ queryKey: ['graph-subgraph'] });
      void qc.invalidateQueries({ queryKey: ['entity'] });
      void qc.invalidateQueries({ queryKey: ['audit'] });
      void qc.invalidateQueries({ queryKey: ['stats'] });
    },
  });
}
