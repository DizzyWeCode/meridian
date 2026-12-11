'use client';

import * as React from 'react';
import Link from 'next/link';
import { GraphCanvas, type GraphLayoutName } from '@/components/graph/GraphCanvas';
import { ERQueuePanel } from '@/components/er/ERQueuePanel';
import { EmptyState } from '@/components/ui/EmptyState';
import { TaintBadge } from '@/components/ui/TaintBadge';
import { ConfidenceBar } from '@/components/ui/ConfidenceBar';
import { ProvenancePopover } from '@/components/ui/ProvenancePopover';
import {
  useCaseRows,
  useExpandGraphNeighbors,
  useGraphPath,
  useGraphSubgraph,
  useGraphViews,
  useSaveGraphView,
} from '@/lib/queries';
import { shortHash } from '@/lib/format';
import type { GraphEdge, GraphNode, ObservationRow, SavedGraphView } from '@/lib/types';

const ENTITY_TYPES = [
  'person',
  'organization',
  'domain',
  'email',
  'phone',
  'username',
  'ip',
  'wallet',
  'document',
  'location',
  'social_account',
  'other',
] as const;

const PREDICATES = [
  'owns',
  'registered',
  'resolves_to',
  'employed_by',
  'member_of',
  'claimed_victim',
  'uses_wallet',
  'mirrors',
  'contact_of',
  'mentioned_in',
  'same_as',
] as const;

const SLIDER_DAYS = 365;

function isoDateDaysAgo(daysAgo: number): string {
  const d = new Date();
  d.setUTCDate(d.getUTCDate() - daysAgo);
  return d.toISOString().slice(0, 10);
}

function daysAgoFromIsoDate(iso: string): number {
  if (!iso) return 0;
  const parsed = Date.parse(`${iso}T00:00:00Z`);
  if (!Number.isFinite(parsed)) return 0;
  const now = new Date();
  const todayUtc = Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate());
  const diff = Math.round((todayUtc - parsed) / 86_400_000);
  return Math.min(SLIDER_DAYS, Math.max(0, diff));
}

function entityHref(node: GraphNode): string {
  const kind = node.kind ?? node.type ?? 'other';
  const val = node.value_norm ?? node.canonical_name ?? node.id;
  return `/entities/${encodeURIComponent(kind)}/${encodeURIComponent(val)}`;
}

export default function GraphPage() {
  const cases = useCaseRows();

  // Filter state
  const [caseId, setCaseId] = React.useState('');
  const [entityType, setEntityType] = React.useState('');
  const [predicate, setPredicate] = React.useState('');
  const [minConfidence, setMinConfidence] = React.useState(0);
  const [asOf, setAsOf] = React.useState('');
  const [hideIsolates, setHideIsolates] = React.useState(false);
  const [layout, setLayout] = React.useState<GraphLayoutName>('cose');

  // Saved view state
  const [viewName, setViewName] = React.useState('');
  const { views } = useGraphViews();
  const saveView = useSaveGraphView();

  // Graph query
  const subgraph = useGraphSubgraph({
    case_id: caseId || undefined,
    entity_type: entityType || undefined,
    predicate: predicate || undefined,
    min_confidence: minConfidence > 0 ? minConfidence : undefined,
    as_of: asOf || undefined,
    hide_isolates: hideIsolates,
    limit: 2000,
  });

  // Locally expanded neighbors merged with subgraph
  const [extraNodes, setExtraNodes] = React.useState<GraphNode[]>([]);
  const [extraEdges, setExtraEdges] = React.useState<
    Array<GraphEdge & { source: string; target: string }>
  >([]);
  const expandNeighbors = useExpandGraphNeighbors();
  const [expandingId, setExpandingId] = React.useState<string | null>(null);

  // Reset expansions whenever base filters change
  React.useEffect(() => {
    setExtraNodes([]);
    setExtraEdges([]);
  }, [caseId, entityType, predicate, minConfidence, asOf, hideIsolates]);

  const mergedNodes = React.useMemo(() => {
    const map = new Map<string, GraphNode>();
    for (const n of subgraph.data?.nodes ?? []) map.set(n.id, n);
    for (const n of extraNodes) if (!map.has(n.id)) map.set(n.id, n);
    return Array.from(map.values());
  }, [subgraph.data?.nodes, extraNodes]);

  const mergedEdges = React.useMemo(() => {
    const map = new Map<string, GraphEdge & { source: string; target: string }>();
    for (const e of subgraph.data?.edges ?? []) map.set(e.id, e);
    for (const e of extraEdges) if (!map.has(e.id)) map.set(e.id, e);
    return Array.from(map.values());
  }, [subgraph.data?.edges, extraEdges]);

  // Selection, path, inspector tab
  const [selectedNode, setSelectedNode] = React.useState<GraphNode | null>(null);
  const [pathSrc, setPathSrc] = React.useState<string | null>(null);
  const [pathDst, setPathDst] = React.useState<string | null>(null);
  const [boxSelected, setBoxSelected] = React.useState<GraphNode[]>([]);
  const [inspectorTab, setInspectorTab] = React.useState<'inspector' | 'er'>('inspector');

  const pathQuery = useGraphPath(pathSrc, pathDst, asOf || undefined);

  const pathNodeIds = React.useMemo(() => {
    if (!pathSrc || !pathDst || !pathQuery.data) return [];
    if (pathQuery.data.node_ids && pathQuery.data.node_ids.length > 0) {
      return pathQuery.data.node_ids;
    }
    return (pathQuery.data.nodes ?? []).map((n) => n.id);
  }, [pathSrc, pathDst, pathQuery.data]);

  const pathEdgeIds = React.useMemo(() => {
    if (!pathSrc || !pathDst || !pathQuery.data) return [];
    if (pathQuery.data.edge_ids && pathQuery.data.edge_ids.length > 0) {
      return pathQuery.data.edge_ids;
    }
    return (pathQuery.data.edges ?? []).map((e) => e.id);
  }, [pathSrc, pathDst, pathQuery.data]);

  function handleSelectNode(node: GraphNode | null) {
    setSelectedNode(node);
    if (node) {
      setInspectorTab('inspector');
    }
  }

  function handleShiftSelectNode(node: GraphNode) {
    if (!selectedNode) {
      setSelectedNode(node);
      return;
    }
    if (selectedNode.id === node.id) return;
    setPathSrc(selectedNode.id);
    setPathDst(node.id);
    setInspectorTab('inspector');
  }

  async function handleExpandNode(node: GraphNode) {
    setExpandingId(node.id);
    try {
      const res = await expandNeighbors.mutateAsync({
        entity_id: node.id,
        as_of: asOf || undefined,
      });
      setExtraNodes((prev) => [...prev, ...res.nodes]);
      setExtraEdges((prev) => [...prev, ...res.edges]);
    } finally {
      setExpandingId(null);
    }
  }

  function clearPath() {
    setPathSrc(null);
    setPathDst(null);
  }

  function resetFilters() {
    setCaseId('');
    setEntityType('');
    setPredicate('');
    setMinConfidence(0);
    setAsOf('');
    setHideIsolates(false);
    clearPath();
  }

  function applySavedView(view: SavedGraphView) {
    const cfg = view.config ?? {};
    setCaseId(cfg.case_id ?? '');
    setEntityType(cfg.entity_type ?? '');
    setPredicate(cfg.predicate ?? '');
    setMinConfidence(typeof cfg.min_confidence === 'number' ? cfg.min_confidence : 0);
    setAsOf(cfg.as_of ?? '');
    setHideIsolates(Boolean(cfg.hide_isolates));
    if (
      cfg.layout === 'cose' ||
      cfg.layout === 'concentric' ||
      cfg.layout === 'breadthfirst' ||
      cfg.layout === 'grid'
    ) {
      setLayout(cfg.layout);
    }
  }

  async function handleSaveView(e: React.FormEvent) {
    e.preventDefault();
    const trimmed = viewName.trim();
    if (!trimmed) return;
    await saveView.mutateAsync({
      name: trimmed,
      config: {
        case_id: caseId || undefined,
        entity_type: entityType || undefined,
        predicate: predicate || undefined,
        min_confidence: minConfidence > 0 ? minConfidence : undefined,
        as_of: asOf || undefined,
        hide_isolates: hideIsolates,
        layout,
      },
    });
    setViewName('');
  }

  const nodeById = React.useMemo(() => new Map(mergedNodes.map((n) => [n.id, n])), [mergedNodes]);

  const selectedEdges = React.useMemo(() => {
    if (!selectedNode) return [];
    return mergedEdges.filter((e) => e.source === selectedNode.id || e.target === selectedNode.id);
  }, [selectedNode, mergedEdges]);

  const whyConnectedObservations = React.useMemo(() => {
    const obs: ObservationRow[] = [];
    const seen = new Set<string>();
    for (const o of pathQuery.data?.observations ?? []) {
      if (o.id && !seen.has(o.id)) {
        seen.add(o.id);
        obs.push(o);
      }
    }
    for (const e of selectedEdges) {
      if (e.observation && e.observation.id && !seen.has(e.observation.id)) {
        seen.add(e.observation.id);
        obs.push(e.observation);
      }
    }
    return obs;
  }, [pathQuery.data?.observations, selectedEdges]);

  const sliderValue = asOf ? SLIDER_DAYS - daysAgoFromIsoDate(asOf) : SLIDER_DAYS;

  return (
    <div className="flex flex-col gap-3">
      {/* Header bar */}
      <header className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-[20px] font-semibold text-ink-1">Link Graph</h1>
          <p className="mt-0.5 text-xs text-ink-3">
            Bitemporal entity-relationship canvas, shortest path analysis, and entity resolution.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-3 font-mono text-xs text-ink-3">
          <span>
            <strong className="tnum text-ink-1">{mergedNodes.length}</strong> nodes
          </span>
          <span>
            <strong className="tnum text-ink-1">{mergedEdges.length}</strong> edges
          </span>
          {subgraph.data?.truncated ? (
            <span className="rounded border border-amber/40 bg-[#211a0f] px-2 py-0.5 text-[11px] text-amber">
              Capped at 2,000 nodes by degree
            </span>
          ) : null}
          {boxSelected.length > 0 ? (
            <span className="rounded border border-cyan/40 bg-cyan/10 px-2 py-0.5 text-[11px] text-cyan">
              {boxSelected.length} selected
            </span>
          ) : null}
          {pathSrc && pathDst ? (
            <button
              type="button"
              onClick={clearPath}
              className="rounded border border-amber/50 bg-[#211a0f] px-2 py-0.5 text-[11px] text-amber hover:border-amber"
            >
              Clear path ({pathNodeIds.length} hops) ×
            </button>
          ) : null}
        </div>
      </header>

      {/* Split 3-pane workspace: Left filter rail | Center GraphCanvas | Right Inspector */}
      <div className="grid min-h-[640px] grid-cols-1 gap-3 lg:grid-cols-12">
        {/* Left filter rail */}
        <aside
          aria-label="Graph filters"
          className="space-y-4 rounded-md border border-line bg-surface p-3 lg:col-span-3 xl:col-span-2"
        >
          <div className="flex items-center justify-between border-b border-line pb-2">
            <h2 className="text-xs font-semibold text-ink-1">Filters</h2>
            <button
              type="button"
              onClick={resetFilters}
              className="text-[11px] text-cyan hover:underline"
            >
              Reset
            </button>
          </div>

          <div className="space-y-3 text-xs">
            <div>
              <label htmlFor="gf-case" className="block text-[11px] text-ink-3">
                Case
              </label>
              <select
                id="gf-case"
                value={caseId}
                onChange={(e) => setCaseId(e.target.value)}
                className="mt-1 w-full rounded border border-line bg-surface-2 px-2 py-1.5 text-xs text-ink-1 focus:border-cyan focus:outline-none"
              >
                <option value="">All workspace cases</option>
                {cases.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.code ?? shortHash(c.id)} — {c.title ?? 'Untitled'}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label htmlFor="gf-type" className="block text-[11px] text-ink-3">
                Entity type
              </label>
              <select
                id="gf-type"
                value={entityType}
                onChange={(e) => setEntityType(e.target.value)}
                className="mt-1 w-full rounded border border-line bg-surface-2 px-2 py-1.5 text-xs text-ink-1 focus:border-cyan focus:outline-none"
              >
                <option value="">All entity types</option>
                {ENTITY_TYPES.map((t) => (
                  <option key={t} value={t}>
                    {t}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label htmlFor="gf-pred" className="block text-[11px] text-ink-3">
                Predicate
              </label>
              <select
                id="gf-pred"
                value={predicate}
                onChange={(e) => setPredicate(e.target.value)}
                className="mt-1 w-full rounded border border-line bg-surface-2 px-2 py-1.5 text-xs text-ink-1 focus:border-cyan focus:outline-none"
              >
                <option value="">All predicates</option>
                {PREDICATES.map((p) => (
                  <option key={p} value={p}>
                    {p}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <div className="flex items-center justify-between text-[11px]">
                <label htmlFor="gf-conf" className="text-ink-3">
                  Min confidence
                </label>
                <span className="font-mono tnum text-ink-1">{minConfidence.toFixed(2)}</span>
              </div>
              <input
                id="gf-conf"
                type="range"
                min={0}
                max={1}
                step={0.05}
                value={minConfidence}
                onChange={(e) => setMinConfidence(Number(e.target.value))}
                className="mt-1 w-full accent-amber"
              />
            </div>

            {/* Bitemporal as_of slider & date input */}
            <div className="space-y-1.5 border-t border-line pt-2.5">
              <div className="flex items-center justify-between text-[11px]">
                <label htmlFor="gf-asof-date" className="text-ink-3">
                  Bitemporal as-of
                </label>
                {asOf ? (
                  <button
                    type="button"
                    onClick={() => setAsOf('')}
                    className="text-cyan hover:underline"
                  >
                    Live
                  </button>
                ) : (
                  <span className="font-mono text-ink-4">Live</span>
                )}
              </div>
              <input
                id="gf-asof-slider"
                type="range"
                min={0}
                max={SLIDER_DAYS}
                step={1}
                value={sliderValue}
                aria-label="As-of date slider (past 365 days)"
                onChange={(e) => {
                  const v = Number(e.target.value);
                  setAsOf(v >= SLIDER_DAYS ? '' : isoDateDaysAgo(SLIDER_DAYS - v));
                }}
                className="w-full accent-cyan"
              />
              <input
                id="gf-asof-date"
                type="date"
                value={asOf}
                onChange={(e) => setAsOf(e.target.value)}
                className="w-full rounded border border-line bg-surface-2 px-2 py-1 font-mono text-xs text-ink-1 focus:border-cyan focus:outline-none"
              />
            </div>

            <label className="flex items-center gap-2 pt-1 text-xs text-ink-2">
              <input
                type="checkbox"
                checked={hideIsolates}
                onChange={(e) => setHideIsolates(e.target.checked)}
                className="accent-amber"
              />
              Hide isolated nodes
            </label>
          </div>

          {/* Saved views */}
          <div className="space-y-2 border-t border-line pt-3">
            <h2 className="text-xs font-semibold text-ink-1">Saved views</h2>
            <form onSubmit={(e) => void handleSaveView(e)} className="flex gap-1.5">
              <input
                type="text"
                value={viewName}
                onChange={(e) => setViewName(e.target.value)}
                placeholder="View name"
                aria-label="Saved view name"
                className="min-w-0 flex-1 rounded border border-line bg-surface-2 px-2 py-1 text-xs text-ink-1 placeholder:text-ink-4 focus:border-cyan focus:outline-none"
              />
              <button
                type="submit"
                disabled={saveView.isPending || !viewName.trim()}
                className="rounded border border-line-strong bg-surface-2 px-2 py-1 text-xs font-medium text-ink-1 hover:border-amber hover:text-amber disabled:opacity-50"
              >
                Save
              </button>
            </form>
            {views.length > 0 ? (
              <ul className="space-y-1">
                {views.map((v) => (
                  <li key={v.id}>
                    <button
                      type="button"
                      onClick={() => applySavedView(v)}
                      className="w-full truncate rounded border border-line bg-canvas px-2 py-1 text-left text-xs text-ink-2 hover:border-cyan hover:text-cyan"
                    >
                      {v.name}
                    </button>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-[11px] text-ink-4">No saved views yet.</p>
            )}
          </div>
        </aside>

        {/* Center GraphCanvas */}
        <section className="min-h-[540px] lg:col-span-5 xl:col-span-7">
          {subgraph.isLoading ? (
            <div className="flex h-full min-h-[540px] items-center justify-center rounded-md border border-line bg-canvas text-xs text-ink-4">
              Loading graph subgraph…
            </div>
          ) : subgraph.isError ? (
            <EmptyState
              title="Graph query failed"
              body={
                subgraph.error instanceof Error
                  ? subgraph.error.message
                  : 'GET /v1/graph/subgraph returned an error.'
              }
              action={
                <button
                  type="button"
                  onClick={() => void subgraph.refetch()}
                  className="rounded border border-line-strong bg-surface-2 px-3 py-1.5 text-xs text-cyan hover:border-cyan"
                >
                  Retry
                </button>
              }
            />
          ) : mergedNodes.length === 0 ? (
            <EmptyState
              title="No graph nodes match these filters"
              body="No fake nodes or sample graphs are rendered. Adjust the filters above or ingest observations linking entities."
              action={
                <div className="flex flex-wrap gap-2">
                  <button
                    type="button"
                    onClick={resetFilters}
                    className="rounded border border-line-strong bg-surface-2 px-3 py-1.5 text-xs text-ink-1 hover:border-amber"
                  >
                    Reset filters
                  </button>
                  <Link
                    href="/search"
                    className="rounded border border-line-strong bg-surface-2 px-3 py-1.5 text-xs text-cyan hover:border-cyan"
                  >
                    Search entities
                  </Link>
                </div>
              }
            />
          ) : (
            <GraphCanvas
              nodes={mergedNodes}
              edges={mergedEdges}
              selectedNodeId={selectedNode?.id ?? null}
              pathNodeIds={pathNodeIds}
              pathEdgeIds={pathEdgeIds}
              layoutName={layout}
              onLayoutChange={setLayout}
              onSelectNode={handleSelectNode}
              onShiftSelectNode={handleShiftSelectNode}
              onExpandNode={(n) => void handleExpandNode(n)}
              onBoxSelect={setBoxSelected}
              expandingNodeId={expandingId}
            />
          )}
        </section>

        {/* Right Inspector & ER Queue */}
        <aside
          aria-label="Graph inspector and entity resolution"
          className="flex flex-col rounded-md border border-line bg-surface lg:col-span-4 xl:col-span-3"
        >
          <div role="tablist" className="flex border-b border-line px-2 pt-2">
            <button
              type="button"
              role="tab"
              aria-selected={inspectorTab === 'inspector'}
              onClick={() => setInspectorTab('inspector')}
              className={`border-b-2 px-3 py-1.5 text-xs font-medium transition-colors ${
                inspectorTab === 'inspector'
                  ? 'border-amber text-amber'
                  : 'border-transparent text-ink-4 hover:text-ink-2'
              }`}
            >
              Inspector
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={inspectorTab === 'er'}
              onClick={() => setInspectorTab('er')}
              className={`border-b-2 px-3 py-1.5 text-xs font-medium transition-colors ${
                inspectorTab === 'er'
                  ? 'border-amber text-amber'
                  : 'border-transparent text-ink-4 hover:text-ink-2'
              }`}
            >
              ER Queue
            </button>
          </div>

          <div className="flex-1 space-y-4 overflow-y-auto p-3">
            {inspectorTab === 'er' ? (
              <ERQueuePanel focusEntityId={selectedNode?.id} />
            ) : (
              <>
                {/* Shortest path panel */}
                {pathSrc && pathDst ? (
                  <section className="space-y-2 rounded border border-amber/40 bg-[#1a150b] p-2.5 text-xs">
                    <div className="flex items-center justify-between">
                      <h3 className="font-semibold text-amber">Shortest path</h3>
                      <button
                        type="button"
                        onClick={clearPath}
                        className="text-[11px] text-ink-3 hover:text-ink-1"
                      >
                        Clear
                      </button>
                    </div>
                    <p className="text-[11px] text-ink-2">
                      {nodeById.get(pathSrc)?.canonical_name ?? shortHash(pathSrc)} →{' '}
                      {nodeById.get(pathDst)?.canonical_name ?? shortHash(pathDst)}
                    </p>
                    {pathQuery.isLoading ? (
                      <p className="text-[11px] text-ink-4">Computing path…</p>
                    ) : pathQuery.isError ? (
                      <p className="text-[11px] text-red">Path query failed.</p>
                    ) : pathQuery.data?.found === false || pathNodeIds.length === 0 ? (
                      <p className="text-[11px] text-ink-3">No path found between these nodes.</p>
                    ) : (
                      <ol className="space-y-1 pl-4 text-[11px] text-ink-2 list-decimal">
                        {pathNodeIds.map((nid) => (
                          <li key={nid} className="truncate">
                            {nodeById.get(nid)?.canonical_name ?? shortHash(nid)}
                          </li>
                        ))}
                      </ol>
                    )}
                  </section>
                ) : null}

                {selectedNode ? (
                  <>
                    {/* Entity summary */}
                    <section className="space-y-2 border-b border-line pb-3">
                      <div className="flex items-start justify-between gap-2">
                        <div className="min-w-0">
                          <span className="rounded border border-line bg-surface-2 px-1.5 py-0.5 font-mono text-[11px] text-ink-3">
                            {selectedNode.type ?? 'other'}
                          </span>
                          <h2 className="mt-1.5 break-words text-sm font-semibold text-ink-1">
                            {selectedNode.canonical_name ?? selectedNode.value_norm ?? selectedNode.id}
                          </h2>
                          <p className="font-mono text-[11px] text-ink-4">
                            {shortHash(selectedNode.id)}
                          </p>
                        </div>
                        <TaintBadge taint={selectedNode.taint} size="sm" />
                      </div>

                      <div className="flex flex-wrap items-center gap-3 text-xs">
                        {selectedNode.confidence !== undefined &&
                        selectedNode.confidence !== null &&
                        Number.isFinite(Number(selectedNode.confidence)) ? (
                          <ConfidenceBar value={Number(selectedNode.confidence)} />
                        ) : null}
                        {selectedNode.risk ? (
                          <span className="rounded border border-line px-1.5 py-0.5 text-[11px] text-ink-2">
                            risk: {selectedNode.risk}
                          </span>
                        ) : null}
                      </div>

                      <div className="flex flex-wrap gap-2 pt-1">
                        <Link
                          href={entityHref(selectedNode)}
                          className="rounded border border-line-strong bg-surface-2 px-2.5 py-1 text-xs text-cyan hover:border-cyan"
                        >
                          Open Entity 360
                        </Link>
                        <button
                          type="button"
                          onClick={() => void handleExpandNode(selectedNode)}
                          disabled={expandingId === selectedNode.id}
                          className="rounded border border-line-strong bg-surface-2 px-2.5 py-1 text-xs text-ink-1 hover:border-amber disabled:opacity-50"
                        >
                          {expandingId === selectedNode.id ? 'Expanding…' : 'Expand neighbors'}
                        </button>
                      </div>
                    </section>

                    {/* Top edges */}
                    <section className="space-y-2">
                      <h3 className="text-xs font-semibold text-ink-2">
                        Connected edges ({selectedEdges.length})
                      </h3>
                      {selectedEdges.length === 0 ? (
                        <p className="text-xs text-ink-4">
                          No edges in current subgraph. Double-click node to expand neighbors.
                        </p>
                      ) : (
                        <ul className="space-y-1.5">
                          {selectedEdges.slice(0, 20).map((e) => {
                            const isOut = e.source === selectedNode.id;
                            const otherId = isOut ? e.target : e.source;
                            const other = nodeById.get(otherId);
                            return (
                              <li
                                key={e.id}
                                className="flex items-center justify-between gap-2 rounded border border-line bg-canvas px-2 py-1.5 text-xs"
                              >
                                <div className="min-w-0">
                                  <span className="font-mono text-[11px] text-amber">
                                    {isOut ? '→' : '←'} {e.predicate ?? 'related'}
                                  </span>
                                  <button
                                    type="button"
                                    onClick={() => {
                                      if (other) handleSelectNode(other);
                                    }}
                                    className="block truncate text-left text-xs text-cyan hover:underline"
                                  >
                                    {other?.canonical_name ?? shortHash(otherId)}
                                  </button>
                                </div>
                                {e.confidence !== undefined && e.confidence !== null ? (
                                  <span className="shrink-0 font-mono text-[11px] tnum text-ink-4">
                                    {Number(e.confidence).toFixed(2)}
                                  </span>
                                ) : null}
                              </li>
                            );
                          })}
                        </ul>
                      )}
                    </section>

                    {/* Why connected observations */}
                    <section className="space-y-2 border-t border-line pt-3">
                      <h3 className="text-xs font-semibold text-ink-2">
                        Why connected ({whyConnectedObservations.length})
                      </h3>
                      {whyConnectedObservations.length === 0 ? (
                        <p className="text-xs text-ink-4">
                          Select an edge or compute a shortest path to inspect backing observations.
                        </p>
                      ) : (
                        <ul className="space-y-2">
                          {whyConnectedObservations.map((obs) => (
                            <li
                              key={obs.id}
                              className="space-y-1 rounded border border-line bg-canvas p-2 text-xs"
                            >
                              <div className="flex items-center justify-between gap-2">
                                <span className="font-mono text-[11px] text-ink-2">
                                  {obs.adapter ?? 'observation'} · {shortHash(obs.id)}
                                </span>
                                <ProvenancePopover observation={obs} />
                              </div>
                              {obs.source_uri ? (
                                <p className="truncate font-mono text-[11px] text-ink-4">
                                  {obs.source_uri}
                                </p>
                              ) : null}
                            </li>
                          ))}
                        </ul>
                      )}
                    </section>
                  </>
                ) : (
                  <div className="space-y-2 text-xs text-ink-3">
                    <p className="font-medium text-ink-1">No node selected</p>
                    <ul className="space-y-1 text-[11px] text-ink-4">
                      <li>• Click any node to inspect summary and edges.</li>
                      <li>• Shift+click a second node to highlight the shortest path.</li>
                      <li>• Double-click a node to expand 1-hop neighbors.</li>
                      <li>• Switch to ER Queue to review and merge duplicate entities.</li>
                    </ul>
                  </div>
                )}
              </>
            )}
          </div>
        </aside>
      </div>
    </div>
  );
}
