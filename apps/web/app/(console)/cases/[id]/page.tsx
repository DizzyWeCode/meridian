'use client';

import * as React from 'react';
import Link from 'next/link';
import { useParams, useRouter, useSearchParams } from 'next/navigation';
import {
  useCase,
  useCaseObservations,
  useEvidenceRows,
  pickArray,
} from '@/lib/queries';
import { useUiStore } from '@/lib/store';
import type { EvidenceRow, ObservationRow } from '@/lib/types';
import { fmtBytes, fmtDate, fmtJson, shortHash, titleCase } from '@/lib/format';
import { ConfidenceBar } from '@/components/ui/ConfidenceBar';
import { CopyButton } from '@/components/ui/CopyButton';
import { DataTable, type Column } from '@/components/ui/DataTable';
import { EmptyState } from '@/components/ui/EmptyState';
import { EntityChip } from '@/components/ui/EntityChip';
import { ExternalLink } from '@/components/ui/ExternalLink';
import { ProvenancePopover } from '@/components/ui/ProvenancePopover';
import { SideSheet } from '@/components/ui/SideSheet';
import { ERQueuePanel } from '@/components/er/ERQueuePanel';
import { SplitPane } from '@/components/ui/SplitPane';
import { StatusPill } from '@/components/ui/StatusPill';
import { TaintBadge, taintRowClass } from '@/components/ui/TaintBadge';

const TABS = [
  { key: 'overview', label: 'Overview' },
  { key: 'entities', label: 'Entities' },
  { key: 'observations', label: 'Observations' },
  { key: 'evidence', label: 'Evidence' },
  { key: 'tasks', label: 'Tasks' },
  { key: 'notes', label: 'Notes' },
  { key: 'plays', label: 'Plays' },
  { key: 'report', label: 'Report' },
] as const;

type TabKey = (typeof TABS)[number]['key'];

export default function CaseWorkbenchPage() {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const searchParams = useSearchParams();
  const caseRef = decodeURIComponent(params.id);
  const [erOpen, setErOpen] = React.useState(false);

  const tabParam = (searchParams.get('tab') ?? 'overview') as TabKey;
  const activeTab: TabKey = TABS.some((t) => t.key === tabParam) ? tabParam : 'overview';

  const caseQuery = useCase(caseRef);
  const obsQuery = useCaseObservations(caseRef, 500);
  const observations = React.useMemo(
    () => pickArray<ObservationRow>(obsQuery.data, ['items']),
    [obsQuery.data],
  );
  const evidenceRows = useEvidenceRows({ case: caseQuery.data?.id ?? caseRef });

  const setActiveCase = useUiStore((s) => s.setActiveCase);
  React.useEffect(() => {
    if (caseQuery.data?.id) {
      setActiveCase(caseQuery.data.id, caseQuery.data.code ?? caseQuery.data.id);
    }
  }, [caseQuery.data, setActiveCase]);

  const [selectedObs, setSelectedObs] = React.useState<ObservationRow | null>(null);
  const [sheetObs, setSheetObs] = React.useState<ObservationRow | null>(null);

  function setTab(next: TabKey) {
    const sp = new URLSearchParams(searchParams.toString());
    sp.set('tab', next);
    router.replace(`/cases/${encodeURIComponent(caseRef)}?${sp.toString()}`);
  }

  // Distinct entities derived from case observations
  const entities = React.useMemo(() => {
    const map = new Map<
      string,
      { entity_id: string; kind: string; value: string; roles: Set<string>; count: number }
    >();
    for (const obs of observations) {
      for (const ref of obs.entities ?? []) {
        const kind = ref.kind ?? ref.type ?? 'entity';
        const value = ref.value_norm ?? ref.canonical_name ?? ref.entity_id;
        const key = `${kind}:${value}`;
        const existing = map.get(key);
        if (existing) {
          existing.count += 1;
          if (ref.role) existing.roles.add(ref.role);
        } else {
          map.set(key, {
            entity_id: ref.entity_id,
            kind,
            value,
            roles: new Set(ref.role ? [ref.role] : []),
            count: 1,
          });
        }
      }
    }
    return Array.from(map.values());
  }, [observations]);

  const taintCounts = React.useMemo(() => {
    const counts = { A: 0, B: 0, C: 0 };
    for (const ev of evidenceRows) {
      const t = String(ev.taint ?? '').toUpperCase();
      if (t === 'A' || t === 'B' || t === 'C') counts[t] += 1;
    }
    return counts;
  }, [evidenceRows]);

  const obsColumns: Column<ObservationRow>[] = [
    {
      key: 'observed_at',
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
      key: 'source',
      header: 'Source',
      cell: (r) =>
        r.source_uri ? (
          <span className="max-w-56 truncate font-mono text-xs text-cyan">{r.source_uri}</span>
        ) : (
          <span className="text-xs text-ink-4">—</span>
        ),
    },
    {
      key: 'provenance',
      header: 'Provenance',
      cell: (r) => (
        <div onClick={(e) => e.stopPropagation()}>
          <ProvenancePopover observation={r} />
        </div>
      ),
    },
  ];

  const evidenceColumns: Column<EvidenceRow>[] = [
    {
      key: 'sha256',
      header: 'SHA-256',
      cell: (r) => (
        <span className="inline-flex items-center gap-1.5 font-mono text-xs text-ink-2">
          <span>{shortHash(r.sha256)}</span>
          {r.sha256 ? <CopyButton value={r.sha256} label="copy" /> : null}
        </span>
      ),
    },
    {
      key: 'name',
      header: 'Name / Origin',
      sortValue: (r) => r.original_name ?? r.origin_uri ?? '',
      cell: (r) => (
        <span className="text-xs text-ink-1">{r.original_name ?? r.origin_uri ?? '—'}</span>
      ),
    },
    {
      key: 'taint',
      header: 'Taint',
      sortValue: (r) => r.taint ?? '',
      cell: (r) => <TaintBadge taint={r.taint} />,
    },
    {
      key: 'size',
      header: 'Size',
      align: 'right',
      sortValue: (r) => r.size_bytes ?? 0,
      cell: (r) => <span className="font-mono text-xs">{fmtBytes(r.size_bytes)}</span>,
    },
    {
      key: 'verified',
      header: 'Verified',
      cell: (r) =>
        r.verified_at ? (
          <span className="font-mono text-xs text-green">✓ {fmtDate(r.verified_at)}</span>
        ) : (
          <span className="font-mono text-xs text-ink-4">unverified</span>
        ),
    },
  ];

  const c = caseQuery.data;

  return (
    <div className="space-y-5">
      <header className="space-y-3 border-b border-line pb-4">
        <div className="flex flex-wrap items-center gap-2 text-xs text-ink-4">
          <Link href="/cases" className="text-cyan hover:underline">
            Cases
          </Link>
          <span>/</span>
          <span className="font-mono text-ink-2">{c?.code ?? caseRef}</span>
        </div>

        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <div className="flex flex-wrap items-center gap-2.5">
              <h1 className="text-[20px] font-semibold text-ink-1">
                {c?.title ?? (caseQuery.isPending ? 'Loading case…' : caseRef)}
              </h1>
              {c?.status ? <StatusPill value={c.status} /> : null}
              {c?.classification ? (
                <span className="rounded border border-line bg-surface-2 px-2 py-0.5 font-mono text-xs text-ink-3">
                  {titleCase(c.classification)}
                </span>
              ) : null}
            </div>
            <p className="mt-1 font-mono text-xs text-ink-4">
              legal basis: {c?.legal_basis ?? '—'} · auth ref: {c?.auth_reference ?? '—'}
            </p>
          </div>

          <div className="flex items-center gap-2">
            <Link
              href="/evidence"
              className="rounded-md border border-line-strong bg-surface-2 px-3 py-1.5 text-xs text-ink-2 hover:border-amber"
            >
              Evidence vault
            </Link>
          </div>
        </div>

        <nav aria-label="Case sections" className="flex flex-wrap gap-1 pt-1">
          {TABS.map((tab) => {
            const active = activeTab === tab.key;
            return (
              <button
                key={tab.key}
                type="button"
                onClick={() => setTab(tab.key)}
                className={`border-b-2 px-3 py-1.5 text-xs font-medium transition-colors ${
                  active
                    ? 'border-amber text-amber'
                    : 'border-transparent text-ink-4 hover:text-ink-2'
                }`}
              >
                {tab.label}
              </button>
            );
          })}
        </nav>
      </header>

      {caseQuery.isError ? (
        <EmptyState
          title="Case not found or unavailable"
          body={`GET /v1/cases/${caseRef} returned an error.`}
          action={
            <Link
              href="/cases"
              className="rounded-md border border-line-strong bg-surface-2 px-3 py-1.5 text-xs text-cyan"
            >
              Back to cases
            </Link>
          }
        />
      ) : null}

      {activeTab === 'overview' && c ? (
        <div className="grid gap-4 lg:grid-cols-3">
          <section className="space-y-3 rounded-md border border-line bg-surface p-4 lg:col-span-2">
            <h2 className="text-sm font-semibold text-ink-1">Case summary</h2>
            <p className="text-sm leading-relaxed text-ink-2">
              {c.scope_note || 'No scope note recorded on this case.'}
            </p>
            <dl className="grid grid-cols-2 gap-3 border-t border-line pt-3 text-xs sm:grid-cols-3">
              <div>
                <dt className="text-ink-4">Client ref</dt>
                <dd className="mt-0.5 font-mono text-ink-2">{c.client_ref ?? '—'}</dd>
              </div>
              <div>
                <dt className="text-ink-4">Jurisdiction</dt>
                <dd className="mt-0.5 font-mono text-ink-2">{c.jurisdiction ?? '—'}</dd>
              </div>
              <div>
                <dt className="text-ink-4">Created</dt>
                <dd className="mt-0.5 font-mono text-ink-2">{fmtDate(c.created_at)}</dd>
              </div>
            </dl>
          </section>

          <section className="space-y-3 rounded-md border border-line bg-surface p-4">
            <h2 className="text-sm font-semibold text-ink-1">Counts</h2>
            <dl className="space-y-2 text-xs">
              <div className="flex justify-between">
                <dt className="text-ink-4">Observations</dt>
                <dd className="font-mono text-ink-1">{observations.length}</dd>
              </div>
              <div className="flex justify-between">
                <dt className="text-ink-4">Linked entities</dt>
                <dd className="font-mono text-ink-1">{entities.length}</dd>
              </div>
              <div className="flex justify-between">
                <dt className="text-ink-4">Evidence (A / B / C)</dt>
                <dd className="font-mono text-ink-1">
                  {taintCounts.A} / {taintCounts.B} / {taintCounts.C}
                </dd>
              </div>
            </dl>
          </section>
        </div>
      ) : null}

      {activeTab === 'entities' ? (
        <div className="space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="text-xs text-ink-3">
              {entities.length} linked entit{entities.length === 1 ? 'y' : 'ies'} in this case
            </p>
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => setErOpen(true)}
                className="rounded border border-line-strong bg-surface-2 px-2.5 py-1 text-xs font-medium text-amber hover:border-amber"
              >
                ER Merge / Split Queue
              </button>
              <Link
                href="/graph"
                className="rounded border border-line-strong bg-surface-2 px-2.5 py-1 text-xs text-cyan hover:border-cyan"
              >
                Open Link Graph
              </Link>
            </div>
          </div>

          {entities.length === 0 ? (
            <EmptyState
              title="No entities linked to this case yet"
              body="Entities appear automatically once observations referencing subjects are ingested into this case."
            />
          ) : (
            <div className="grid gap-2.5 sm:grid-cols-2 lg:grid-cols-3">
              {entities.map((ent) => (
                <div
                  key={`${ent.kind}:${ent.value}`}
                  className="flex flex-col gap-2 rounded-md border border-line bg-surface p-3"
                >
                  <EntityChip kind={ent.kind} value={ent.value} />
                  <div className="flex items-center justify-between text-xs text-ink-4">
                    <span>{Array.from(ent.roles).join(', ') || 'subject'}</span>
                    <span className="font-mono">{ent.count} obs</span>
                  </div>
                </div>
              ))}
            </div>
          )}

          <SideSheet
            open={erOpen}
            onClose={() => setErOpen(false)}
            title="Entity Resolution Queue"
            description="Review candidate merges, compare before/after keys, or revert recent merges."
          >
            <ERQueuePanel caseEntityIds={new Set(entities.map((e) => e.entity_id))} />
          </SideSheet>
        </div>
      ) : null}

      {activeTab === 'observations' ? (
        <SplitPane
          left={
            <DataTable
              columns={obsColumns}
              rows={observations}
              rowKey={(r) => r.id}
              rowClassName={(r) => taintRowClass(r.taint)}
              selectedKey={selectedObs?.id ?? null}
              onRowClick={(r) => setSelectedObs(r)}
              caption="Case observations"
              empty={
                <EmptyState
                  title="No observations in this case"
                  body="Observations ingested with this case ID will appear here with full provenance."
                />
              }
            />
          }
          right={
            selectedObs ? (
              <div className="space-y-3">
                <div className="flex items-center justify-between gap-2 border-b border-line pb-2">
                  <h2 className="text-sm font-semibold text-ink-1">Observation inspector</h2>
                  <button
                    type="button"
                    onClick={() => setSheetObs(selectedObs)}
                    className="rounded border border-line px-2 py-0.5 text-xs text-cyan hover:border-cyan"
                  >
                    Expand in sheet
                  </button>
                </div>
                <dl className="space-y-2 text-xs">
                  <div className="flex justify-between gap-2">
                    <dt className="text-ink-4">ID</dt>
                    <dd className="font-mono text-ink-2">{shortHash(selectedObs.id)}</dd>
                  </div>
                  <div className="flex justify-between gap-2">
                    <dt className="text-ink-4">Taint</dt>
                    <dd>
                      <TaintBadge taint={selectedObs.taint} showWord />
                    </dd>
                  </div>
                  <div className="flex justify-between gap-2">
                    <dt className="text-ink-4">Confidence</dt>
                    <dd>
                      <ConfidenceBar value={selectedObs.confidence} />
                    </dd>
                  </div>
                  {selectedObs.source_uri ? (
                    <div className="space-y-1">
                      <dt className="text-ink-4">Source</dt>
                      <dd>
                        <ExternalLink url={selectedObs.source_uri} />
                      </dd>
                    </div>
                  ) : null}
                </dl>
                <div>
                  <p className="mb-1 text-xs font-medium text-ink-4">Payload</p>
                  <pre className="max-h-72 overflow-auto rounded border border-line bg-canvas p-2.5 font-mono text-[11px] text-ink-2">
                    {fmtJson(selectedObs.payload)}
                  </pre>
                </div>
              </div>
            ) : undefined
          }
        />
      ) : null}

      {activeTab === 'evidence' ? (
        <DataTable
          columns={evidenceColumns}
          rows={evidenceRows}
          rowKey={(r) => r.id}
          rowClassName={(r) => taintRowClass(r.taint)}
          caption="Case evidence"
          empty={
            <EmptyState
              title="No evidence registered for this case"
              body="Register artifact metadata in the Evidence Vault to track custody and SHA-256 verification."
              action={
                <Link
                  href="/evidence"
                  className="rounded-md border border-line-strong bg-surface-2 px-3 py-1.5 text-xs text-cyan"
                >
                  Open Evidence Vault
                </Link>
              }
            />
          }
        />
      ) : null}

      {activeTab === 'tasks' ? (
        <EmptyState
          title="Case tasks are not enabled yet"
          body="Task management endpoints are not exposed by the backend yet. No synthetic tasks are displayed."
        />
      ) : null}

      {activeTab === 'notes' ? (
        <div className="space-y-4">
          {c?.scope_note ? (
            <div className="rounded-md border border-line bg-surface p-4">
              <h2 className="text-xs font-medium text-ink-4">Scope note</h2>
              <p className="mt-2 whitespace-pre-wrap text-sm text-ink-2">{c.scope_note}</p>
            </div>
          ) : null}
          <EmptyState
            title="Vault Markdown notes are not mounted"
            body="Obsidian vault note editing binds once the vault adapter is enabled."
          />
        </div>
      ) : null}

      {activeTab === 'plays' ? (
        <EmptyState
          title="Adversary plays arrive with Phase 4 (Graph)"
          body="Plays are graph-driven attack-path walkthroughs. The Graph view and its play registry land in Phase 4 — nothing is faked here."
          action={
            <Link
              href="/graph"
              className="rounded-md border border-line-strong bg-surface-2 px-3 py-1.5 text-xs text-cyan"
            >
              Graph (Phase 4)
            </Link>
          }
        />
      ) : null}

      {activeTab === 'report' ? (
        <EmptyState
          title="Case reports arrive with Phase 7"
          body="Report generation (PDF/Markdown export with provenance appendix) is a Phase 7 deliverable. Until then, the audit log and evidence custody record are the source of truth for this case."
          action={
            <Link
              href="/audit"
              className="rounded-md border border-line-strong bg-surface-2 px-3 py-1.5 text-xs text-cyan"
            >
              Audit log
            </Link>
          }
        />
      ) : null}

      <SideSheet
        open={Boolean(sheetObs)}
        onClose={() => setSheetObs(null)}
        title={`Observation ${shortHash(sheetObs?.id)}`}
        description="Full provenance and payload inspection."
      >
        {sheetObs ? (
          <div className="space-y-4 text-xs">
            <div className="flex flex-wrap items-center gap-2">
              <TaintBadge taint={sheetObs.taint} showWord />
              <ConfidenceBar value={sheetObs.confidence} />
            </div>
            <dl className="space-y-2">
              <div className="flex justify-between">
                <dt className="text-ink-4">Adapter</dt>
                <dd className="font-mono text-ink-2">{sheetObs.adapter ?? '—'}</dd>
              </div>
              <div className="flex justify-between">
                <dt className="text-ink-4">Observed at</dt>
                <dd className="font-mono text-ink-2">{fmtDate(sheetObs.observed_at)}</dd>
              </div>
              <div className="flex justify-between">
                <dt className="text-ink-4">Legal basis</dt>
                <dd className="text-ink-2">{sheetObs.legal_basis ?? '—'}</dd>
              </div>
              <div className="flex justify-between">
                <dt className="text-ink-4">Source hash</dt>
                <dd className="font-mono text-ink-2">{shortHash(sheetObs.source_hash)}</dd>
              </div>
            </dl>
            <div>
              <p className="mb-1 font-medium text-ink-4">Payload JSON</p>
              <pre className="max-h-96 overflow-auto rounded border border-line bg-canvas p-3 font-mono text-[11px] text-ink-2">
                {fmtJson(sheetObs.payload)}
              </pre>
            </div>
          </div>
        ) : null}
      </SideSheet>
    </div>
  );
}
