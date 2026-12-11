'use client';

import * as React from 'react';
import { useAuditEntries } from '@/lib/queries';
import type { AuditEntry } from '@/lib/types';
import { fmtDate, fmtJson, shortHash, titleCase } from '@/lib/format';
import { CopyButton } from '@/components/ui/CopyButton';
import { DataTable, type Column } from '@/components/ui/DataTable';
import { EmptyState } from '@/components/ui/EmptyState';
import { FilterBar } from '@/components/ui/FilterBar';
import { SideSheet } from '@/components/ui/SideSheet';

export default function AuditPage() {
  const [actionFilter, setActionFilter] = React.useState('');
  const [actorFilter, setActorFilter] = React.useState('');
  const [limit, setLimit] = React.useState(100);
  const [selected, setSelected] = React.useState<AuditEntry | null>(null);

  const audit = useAuditEntries({
    limit,
    action: actionFilter.trim(),
    actor: actorFilter.trim(),
  });

  function exportCsv() {
    const header = ['timestamp', 'action', 'actor', 'resource_type', 'resource_id', 'entry_hash'];
    const lines = audit.entries.map((e) =>
      [
        e.at ?? e.created_at ?? '',
        e.action ?? '',
        e.actor_label ?? e.actor ?? e.actor_id ?? '',
        e.resource_type ?? e.entity_type ?? '',
        e.resource_id ?? e.entity_id ?? '',
        e.entry_hash ?? '',
      ]
        .map((v) => `"${String(v).replace(/"/g, '""')}"`)
        .join(','),
    );
    const csv = [header.join(','), ...lines].join('\n');
    const blob = new Blob([csv], { type: 'text/csv;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `meridian-audit-${new Date().toISOString().slice(0, 10)}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  }

  const columns: Column<AuditEntry>[] = [
    {
      key: 'at',
      header: 'Timestamp',
      sortValue: (r) => r.at ?? r.created_at ?? '',
      cell: (r) => (
        <span className="font-mono text-xs text-ink-4">
          {fmtDate(r.at ?? r.created_at)}
        </span>
      ),
    },
    {
      key: 'action',
      header: 'Action',
      sortValue: (r) => r.action ?? '',
      cell: (r) => (
        <span className="font-mono text-xs text-cyan">{titleCase(r.action ?? 'unknown')}</span>
      ),
    },
    {
      key: 'actor',
      header: 'Actor',
      sortValue: (r) => r.actor_label ?? r.actor ?? r.actor_id ?? '',
      cell: (r) => (
        <span className="text-xs text-ink-2">
          {r.actor_label ?? r.actor ?? (r.actor_id ? shortHash(r.actor_id) : '—')}
        </span>
      ),
    },
    {
      key: 'resource',
      header: 'Resource',
      cell: (r) => {
        const type = r.resource_type ?? r.entity_type;
        const id = r.resource_id ?? r.entity_id;
        return (
          <span className="font-mono text-xs text-ink-3">
            {type ? `${type} ${id ? shortHash(id) : ''}` : '—'}
          </span>
        );
      },
    },
    {
      key: 'entry_hash',
      header: 'Entry hash',
      cell: (r) =>
        r.entry_hash ? (
          <span
            className="inline-flex items-center gap-1 font-mono text-xs text-ink-4"
            onClick={(e) => e.stopPropagation()}
          >
            {shortHash(r.entry_hash)}
            <CopyButton value={r.entry_hash} label="copy" />
          </span>
        ) : (
          <span className="text-xs text-ink-4">—</span>
        ),
    },
  ];

  return (
    <div className="space-y-5">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-[20px] font-semibold text-ink-1">Audit Log</h1>
          <p className="mt-1 text-[13px] text-ink-3">
            Append-only, hash-chained workspace events (<code className="font-mono text-cyan">/v1/audit</code>).
          </p>
        </div>

        <div className="flex items-center gap-2">
          <select
            aria-label="Page size"
            value={limit}
            onChange={(e) => setLimit(Number(e.target.value))}
            className="rounded-md border border-line bg-surface px-2.5 py-1.5 text-xs text-ink-2 focus:border-cyan focus:outline-none"
          >
            <option value={50}>50 rows</option>
            <option value={100}>100 rows</option>
            <option value={250}>250 rows</option>
            <option value={500}>500 rows</option>
          </select>
          <button
            type="button"
            onClick={exportCsv}
            disabled={audit.entries.length === 0}
            className="rounded-md border border-line-strong bg-surface-2 px-3 py-1.5 text-xs font-medium text-ink-1 hover:border-amber disabled:opacity-40"
          >
            Export CSV
          </button>
        </div>
      </header>

      <FilterBar
        query={{
          value: actionFilter,
          onChange: setActionFilter,
          placeholder: 'Filter by action (e.g. case.create)…',
        }}
      >
        <input
          type="search"
          aria-label="Filter by actor"
          value={actorFilter}
          onChange={(e) => setActorFilter(e.target.value)}
          placeholder="Actor…"
          className="w-44 rounded-md border border-line bg-surface-2 px-2.5 py-1.5 text-sm text-ink placeholder:text-muted focus:border-cyan focus:outline-none"
        />
      </FilterBar>

      {audit.isPending ? (
        <div className="rounded-md border border-line bg-surface px-4 py-8 text-center text-sm text-ink-4">
          Loading audit log…
        </div>
      ) : audit.isError ? (
        <EmptyState
          title="Cannot load audit log"
          body="GET /v1/audit returned an error."
          action={
            <button
              type="button"
              onClick={() => void audit.refetch()}
              className="rounded-md border border-line-strong bg-surface-2 px-3 py-1.5 text-xs text-ink"
            >
              Retry
            </button>
          }
        />
      ) : (
        <DataTable
          columns={columns}
          rows={audit.entries}
          rowKey={(r) => r.entry_hash ?? r.id ?? `${r.at}-${r.action}`}
          selectedKey={selected?.entry_hash ?? selected?.id ?? null}
          onRowClick={(r) => setSelected(r)}
          caption="Audit log entries"
          empty={
            <EmptyState
              title="No audit entries match"
              body="Recorded operator and system mutations appear here with prev_hash and entry_hash."
            />
          }
        />
      )}

      <SideSheet
        open={Boolean(selected)}
        onClose={() => setSelected(null)}
        title={`Audit entry · ${titleCase(selected?.action ?? 'event')}`}
        description="Hash-chained audit record."
      >
        {selected ? (
          <div className="space-y-4 text-xs">
            <dl className="space-y-2 rounded-md border border-line bg-canvas p-3">
              <div className="flex justify-between gap-2">
                <dt className="text-ink-4">Timestamp</dt>
                <dd className="font-mono text-ink-2">
                  {fmtDate(selected.at ?? selected.created_at)}
                </dd>
              </div>
              <div className="flex justify-between gap-2">
                <dt className="text-ink-4">Actor</dt>
                <dd className="text-ink-2">
                  {selected.actor_label ?? selected.actor ?? selected.actor_id ?? '—'}
                </dd>
              </div>
              <div className="flex justify-between gap-2">
                <dt className="text-ink-4">Resource</dt>
                <dd className="font-mono text-ink-2">
                  {selected.resource_type ?? selected.entity_type ?? '—'}{' '}
                  {selected.resource_id ?? selected.entity_id ?? ''}
                </dd>
              </div>
              <div className="flex justify-between gap-2">
                <dt className="text-ink-4">Prev hash</dt>
                <dd className="font-mono text-ink-3">{shortHash(selected.prev_hash)}</dd>
              </div>
              <div className="flex justify-between gap-2">
                <dt className="text-ink-4">Entry hash</dt>
                <dd className="font-mono text-ink-1">{shortHash(selected.entry_hash)}</dd>
              </div>
            </dl>
            <div>
              <p className="mb-1 font-medium text-ink-4">Detail</p>
              <pre className="max-h-80 overflow-auto rounded border border-line bg-canvas p-3 font-mono text-[11px] text-ink-2">
                {fmtJson(selected.detail)}
              </pre>
            </div>
          </div>
        ) : null}
      </SideSheet>
    </div>
  );
}
