'use client';

import * as React from 'react';
import Link from 'next/link';
import { useParams } from 'next/navigation';
import { useEntity, useEntityNeighbors, useEntityObservations } from '@/lib/queries';
import type { NeighborRow, ObservationRow } from '@/lib/types';
import { fmtDate, fmtJson, shortHash, titleCase } from '@/lib/format';
import { ConfidenceBar } from '@/components/ui/ConfidenceBar';
import { CopyButton } from '@/components/ui/CopyButton';
import { DataTable, type Column } from '@/components/ui/DataTable';
import { EmptyState } from '@/components/ui/EmptyState';
import { EntityChip } from '@/components/ui/EntityChip';
import { ProvenancePopover } from '@/components/ui/ProvenancePopover';
import { SideSheet } from '@/components/ui/SideSheet';
import { ERQueuePanel } from '@/components/er/ERQueuePanel';
import { TaintBadge, taintRowClass } from '@/components/ui/TaintBadge';

type TabKey = 'overview' | 'relationships' | 'observations' | 'appearances';

export default function Entity360Page() {
  const params = useParams<{ kind: string; value: string[] }>();
  const kind = decodeURIComponent(params.kind);
  const value = (params.value ?? []).map(decodeURIComponent).join('/');

  const entityQuery = useEntity(kind, value);
  const obsQuery = useEntityObservations(kind, value);
  const neighborsQuery = useEntityNeighbors(kind, value);

  const [tab, setTab] = React.useState<TabKey>('overview');
  const [compareIds, setCompareIds] = React.useState<string[]>([]);
  const [compareOpen, setCompareOpen] = React.useState(false);
  const [erOpen, setErOpen] = React.useState(false);

  const entity = entityQuery.data;
  const observations = obsQuery.observations;
  const neighbors = neighborsQuery.neighbors;

  const numConfidence =
    typeof entity?.confidence === 'number'
      ? entity.confidence
      : typeof entity?.confidence === 'string'
        ? Number(entity.confidence)
        : null;

  function toggleCompare(id: string) {
    setCompareIds((prev) => {
      if (prev.includes(id)) return prev.filter((x) => x !== id);
      if (prev.length >= 2) return [prev[1], id];
      return [...prev, id];
    });
  }

  const comparedObs = React.useMemo(
    () =>
      compareIds
        .map((id) => observations.find((o) => o.id === id))
        .filter((o): o is ObservationRow => Boolean(o)),
    [compareIds, observations],
  );

  const obsColumns: Column<ObservationRow>[] = [
    {
      key: 'select',
      header: 'Cmp',
      cell: (r) => (
        <input
          type="checkbox"
          aria-label={`Compare observation ${shortHash(r.id)}`}
          checked={compareIds.includes(r.id)}
          onChange={() => toggleCompare(r.id)}
          className="accent-amber"
        />
      ),
    },
    {
      key: 'observed',
      header: 'Observed',
      sortValue: (r) => r.observed_at ?? r.created_at ?? '',
      cell: (r) => (
        <span className="font-mono text-xs text-ink-4">
          {fmtDate(r.observed_at ?? r.created_at)}
        </span>
      ),
    },
    {
      key: 'adapter',
      header: 'Adapter',
      sortValue: (r) => r.adapter ?? '',
      cell: (r) => <span className="font-mono text-xs text-ink-2">{r.adapter ?? '—'}</span>,
    },
    {
      key: 'taint',
      header: 'Taint',
      sortValue: (r) => r.taint ?? '',
      cell: (r) => <TaintBadge taint={r.taint} />,
    },
    {
      key: 'confidence',
      header: 'Confidence',
      sortValue: (r) => r.confidence ?? -1,
      cell: (r) => <ConfidenceBar value={r.confidence} />,
    },
    {
      key: 'hash',
      header: 'Source hash',
      cell: (r) =>
        r.source_hash ? (
          <span className="inline-flex items-center gap-1 font-mono text-xs text-ink-3">
            {shortHash(r.source_hash)}
            <CopyButton value={r.source_hash} label="copy" />
          </span>
        ) : (
          <span className="text-xs text-ink-4">—</span>
        ),
    },
    {
      key: 'prov',
      header: 'Provenance',
      cell: (r) => <ProvenancePopover observation={r} />,
    },
  ];

  const neighborColumns: Column<NeighborRow>[] = [
    {
      key: 'direction',
      header: 'Dir',
      cell: (r) => (
        <span className="font-mono text-xs text-ink-4">{r.direction ?? '—'}</span>
      ),
    },
    {
      key: 'predicate',
      header: 'Predicate',
      sortValue: (r) => r.predicate ?? '',
      cell: (r) => (
        <span className="font-mono text-xs text-amber">{r.predicate ?? 'related_to'}</span>
      ),
    },
    {
      key: 'other',
      header: 'Connected entity',
      cell: (r) => {
        const isOut = r.direction === 'out';
        const otherKind = (isOut ? r.object_type : r.subject_type) ?? 'entity';
        const otherName = (isOut ? r.object_name : r.subject_name) ?? (isOut ? r.object_id : r.subject_id);
        return <EntityChip kind={otherKind} value={otherName} />;
      },
    },
    {
      key: 'taint',
      header: 'Taint',
      cell: (r) => <TaintBadge taint={r.taint} />,
    },
    {
      key: 'confidence',
      header: 'Confidence',
      cell: (r) => (
        <ConfidenceBar
          value={
            typeof r.confidence === 'number'
              ? r.confidence
              : typeof r.confidence === 'string'
                ? Number(r.confidence)
                : null
          }
        />
      ),
    },
  ];

  const caseRefs = React.useMemo(() => {
    const set = new Set<string>();
    for (const obs of observations) {
      const ref = obs.case_ref ?? obs.case_code ?? obs.case_id;
      if (ref) set.add(ref);
    }
    return Array.from(set);
  }, [observations]);

  return (
    <div className="space-y-5">
      <header className="space-y-4 rounded-md border border-line bg-surface p-4">
        <div className="flex flex-wrap items-center gap-2 text-xs text-ink-4">
          <Link href="/search" className="text-cyan hover:underline">
            Search
          </Link>
          <span>/</span>
          <span className="font-mono uppercase">{kind}</span>
        </div>

        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="space-y-1.5">
            <div className="flex flex-wrap items-center gap-2.5">
              <span className="rounded border border-line bg-surface-2 px-2 py-0.5 font-mono text-xs uppercase text-ink-3">
                {entity?.type ?? kind}
              </span>
              <h1 className="font-mono text-[20px] font-semibold text-ink-1">
                {entity?.canonical_name ?? value}
              </h1>
              <ConfidenceBar value={Number.isFinite(numConfidence) ? numConfidence : null} />
              {entity?.taint ? <TaintBadge taint={entity.taint} showWord /> : null}
            </div>
            <p className="font-mono text-xs text-ink-4">
              key: {kind}:{value} · first seen {fmtDate(entity?.created_at)}
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => setErOpen(true)}
              className="rounded-md border border-line-strong bg-surface-2 px-3 py-1.5 text-xs font-medium text-amber hover:border-amber"
            >
              Merge / Split (ER)
            </button>
            {compareIds.length === 2 ? (
              <button
                type="button"
                onClick={() => setCompareOpen(true)}
                className="rounded-md bg-amber px-3 py-1.5 text-xs font-semibold text-canvas hover:bg-amber-dim"
              >
                Compare selected (2)
              </button>
            ) : (
              <span className="text-xs text-ink-4">
                Select 2 observations to compare in sheet
              </span>
            )}
          </div>
        </div>

        <nav aria-label="Entity sections" className="flex flex-wrap gap-1 border-t border-line pt-2">
          {(['overview', 'relationships', 'observations', 'appearances'] as TabKey[]).map((t) => (
            <button
              key={t}
              type="button"
              onClick={() => setTab(t)}
              className={`border-b-2 px-3 py-1.5 text-xs font-medium transition-colors ${
                tab === t
                  ? 'border-amber text-amber'
                  : 'border-transparent text-ink-4 hover:text-ink-2'
              }`}
            >
              {titleCase(t)}
            </button>
          ))}
        </nav>
      </header>

      {entityQuery.isError ? (
        <EmptyState
          title="Entity not found"
          body={`GET /v1/entities/${kind}/${value} returned an error.`}
          action={
            <Link
              href="/search"
              className="rounded-md border border-line-strong bg-surface-2 px-3 py-1.5 text-xs text-cyan"
            >
              Back to Search
            </Link>
          }
        />
      ) : null}

      {tab === 'overview' ? (
        <div className="grid gap-4 lg:grid-cols-3">
          <section className="space-y-3 rounded-md border border-line bg-surface p-4 lg:col-span-2">
            <h2 className="text-sm font-semibold text-ink-1">Identifiers & summary</h2>
            <p className="text-sm text-ink-2">
              {entity?.summary_md || 'No narrative summary recorded for this entity.'}
            </p>
            {entity?.keys && entity.keys.length > 0 ? (
              <ul className="divide-y divide-line border-t border-line pt-2">
                {entity.keys.map((k, idx) => (
                  <li key={idx} className="flex items-center justify-between gap-3 py-2 text-xs">
                    <span className="font-mono uppercase text-ink-4">{k.kind ?? 'key'}</span>
                    <span className="flex-1 font-mono text-ink-1">
                      {k.value_norm ?? k.value_raw ?? '—'}
                    </span>
                    <ConfidenceBar value={k.confidence} />
                  </li>
                ))}
              </ul>
            ) : null}
          </section>

          <section className="space-y-2 rounded-md border border-line bg-surface p-4 text-xs">
            <h2 className="text-sm font-semibold text-ink-1">Record metadata</h2>
            <div className="flex justify-between">
              <span className="text-ink-4">Risk</span>
              <span className="font-mono text-ink-2">{entity?.risk ?? '—'}</span>
            </div>
            <div className="flex justify-between">
              <span className="text-ink-4">Observations</span>
              <span className="font-mono text-ink-2">{observations.length}</span>
            </div>
            <div className="flex justify-between">
              <span className="text-ink-4">1-hop edges</span>
              <span className="font-mono text-ink-2">{neighbors.length}</span>
            </div>
            <div className="flex justify-between">
              <span className="text-ink-4">Cases</span>
              <span className="font-mono text-ink-2">{caseRefs.length}</span>
            </div>
          </section>
        </div>
      ) : null}

      {tab === 'relationships' ? (
        <DataTable
          columns={neighborColumns}
          rows={neighbors}
          rowKey={(r) => r.id}
          rowClassName={(r) => taintRowClass(r.taint)}
          caption="1-hop entity relationships"
          empty={
            <EmptyState
              title="No relationships recorded"
              body="Edges appear once observations linking this entity to other subjects are ingested."
            />
          }
        />
      ) : null}

      {tab === 'observations' ? (
        <DataTable
          columns={obsColumns}
          rows={observations}
          rowKey={(r) => r.id}
          rowClassName={(r) => taintRowClass(r.taint)}
          caption="Entity observations"
          empty={
            <EmptyState
              title="No observations for this entity"
              body="Every fact on an entity links back to its source observation."
            />
          }
        />
      ) : null}

      {tab === 'appearances' ? (
        caseRefs.length === 0 ? (
          <EmptyState
            title="No case appearances"
            body="Observations touching this entity are not bound to any case yet."
          />
        ) : (
          <div className="flex flex-wrap gap-2">
            {caseRefs.map((ref) => (
              <Link
                key={ref}
                href={`/cases/${encodeURIComponent(ref)}`}
                className="rounded-md border border-line bg-surface px-3 py-2 font-mono text-xs text-cyan hover:border-amber"
              >
                {ref} →
              </Link>
            ))}
          </div>
        )
      ) : null}

      <SideSheet
        open={compareOpen}
        onClose={() => setCompareOpen(false)}
        title="Observation comparison"
        description="Side-by-side provenance and payload comparison."
        width="max-w-3xl"
      >
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
          {comparedObs.map((obs) => (
            <div key={obs.id} className="space-y-3 rounded-md border border-line bg-canvas p-3 text-xs">
              <div className="flex items-center justify-between gap-2 border-b border-line pb-2">
                <span className="font-mono text-ink-1">{shortHash(obs.id)}</span>
                <TaintBadge taint={obs.taint} showWord />
              </div>
              <dl className="space-y-1.5">
                <div className="flex justify-between">
                  <dt className="text-ink-4">Adapter</dt>
                  <dd className="font-mono text-ink-2">{obs.adapter ?? '—'}</dd>
                </div>
                <div className="flex justify-between">
                  <dt className="text-ink-4">Observed</dt>
                  <dd className="font-mono text-ink-2">{fmtDate(obs.observed_at)}</dd>
                </div>
                <div className="flex justify-between">
                  <dt className="text-ink-4">Confidence</dt>
                  <dd>
                    <ConfidenceBar value={obs.confidence} />
                  </dd>
                </div>
                <div className="flex justify-between">
                  <dt className="text-ink-4">Legal basis</dt>
                  <dd className="text-ink-2">{obs.legal_basis ?? '—'}</dd>
                </div>
              </dl>
              <pre className="max-h-72 overflow-auto rounded border border-line bg-surface p-2 font-mono text-[11px] text-ink-2">
                {fmtJson(obs.payload)}
              </pre>
            </div>
          ))}
        </div>
      </SideSheet>

      <SideSheet
        open={erOpen}
        onClose={() => setErOpen(false)}
        title="Entity Resolution — Merge / Split"
        description="Compare candidate keys side by side, confirm merges, or revert recent merges."
      >
        <ERQueuePanel focusEntityId={entity?.id} />
      </SideSheet>
    </div>
  );
}
