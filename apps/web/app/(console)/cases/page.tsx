'use client';

import * as React from 'react';
import { useRouter } from 'next/navigation';
import { useCaseRows, useCases, useCreateCase } from '@/lib/queries';
import { useUiStore } from '@/lib/store';
import type { CaseRow } from '@/lib/types';
import { fmtRelative, shortHash, titleCase } from '@/lib/format';
import { DataTable, type Column } from '@/components/ui/DataTable';
import { EmptyState } from '@/components/ui/EmptyState';
import { FilterBar } from '@/components/ui/FilterBar';
import { SideSheet } from '@/components/ui/SideSheet';
import { StatusPill } from '@/components/ui/StatusPill';

const BOARD_STATUSES = ['intake', 'active', 'review', 'closed'] as const;

export default function CasesPage() {
  const router = useRouter();
  const casesQuery = useCases();
  const rows = useCaseRows();
  const createCase = useCreateCase();
  const setActiveCase = useUiStore((s) => s.setActiveCase);

  const [mode, setMode] = React.useState<'table' | 'board'>('table');
  const [search, setSearch] = React.useState('');
  const [statusFilter, setStatusFilter] = React.useState('');
  const [sheetOpen, setSheetOpen] = React.useState(false);

  // New case form state
  const [code, setCode] = React.useState('');
  const [title, setTitle] = React.useState('');
  const [legalBasis, setLegalBasis] = React.useState('legitimate_interest');
  const [authReference, setAuthReference] = React.useState('');
  const [clientRef, setClientRef] = React.useState('');
  const [jurisdiction, setJurisdiction] = React.useState('');
  const [classification, setClassification] = React.useState('confidential');
  const [scopeNote, setScopeNote] = React.useState('');

  const filtered = React.useMemo(() => {
    const q = search.trim().toLowerCase();
    return rows.filter((row) => {
      if (statusFilter && (row.status ?? '').toLowerCase() !== statusFilter) return false;
      if (!q) return true;
      return (
        (row.code ?? '').toLowerCase().includes(q) ||
        (row.title ?? '').toLowerCase().includes(q) ||
        (row.client_ref ?? '').toLowerCase().includes(q)
      );
    });
  }, [rows, search, statusFilter]);

  function openCase(row: CaseRow) {
    const ref = row.ref ?? row.code ?? row.id;
    setActiveCase(row.id, ref);
    router.push(`/cases/${encodeURIComponent(ref)}`);
  }

  async function onCreate(event: React.FormEvent) {
    event.preventDefault();
    try {
      const created = await createCase.mutateAsync({
        code: code.trim(),
        title: title.trim(),
        legal_basis: legalBasis.trim(),
        auth_reference: authReference.trim(),
        client_ref: clientRef.trim() || undefined,
        jurisdiction: jurisdiction.trim() || undefined,
        classification: classification.trim() || undefined,
        scope_note: scopeNote.trim() || undefined,
      });
      setSheetOpen(false);
      setCode('');
      setTitle('');
      setAuthReference('');
      setClientRef('');
      setJurisdiction('');
      setScopeNote('');
      if (created?.id) {
        const ref = created.code ?? created.id;
        setActiveCase(created.id, ref);
        router.push(`/cases/${encodeURIComponent(ref)}`);
      }
    } catch {
      // Displayed inline via createCase.error
    }
  }

  const columns: Column<CaseRow>[] = [
    {
      key: 'code',
      header: 'Code',
      sortValue: (r) => r.code ?? r.id,
      cell: (r) => (
        <span className="font-mono text-xs font-medium text-cyan">
          {r.code ?? shortHash(r.id)}
        </span>
      ),
    },
    {
      key: 'title',
      header: 'Title',
      sortValue: (r) => r.title ?? '',
      cell: (r) => <span className="font-medium text-ink-1">{r.title ?? 'Untitled'}</span>,
    },
    {
      key: 'status',
      header: 'Status',
      sortValue: (r) => r.status ?? '',
      cell: (r) => <StatusPill value={r.status} />,
    },
    {
      key: 'classification',
      header: 'Classification',
      sortValue: (r) => r.classification ?? '',
      cell: (r) => (
        <span className="font-mono text-xs text-ink-3">
          {r.classification ? titleCase(r.classification) : '—'}
        </span>
      ),
    },
    {
      key: 'legal_basis',
      header: 'Legal basis',
      sortValue: (r) => r.legal_basis ?? '',
      cell: (r) => <span className="text-xs text-ink-3">{titleCase(r.legal_basis)}</span>,
    },
    {
      key: 'observations',
      header: 'Obs',
      align: 'right',
      sortValue: (r) => r.observation_count ?? 0,
      cell: (r) => (
        <span className="font-mono text-xs text-ink-2">
          {typeof r.observation_count === 'number' ? r.observation_count.toLocaleString() : '—'}
        </span>
      ),
    },
    {
      key: 'updated',
      header: 'Last activity',
      sortValue: (r) => r.updated_at ?? r.created_at ?? '',
      cell: (r) => (
        <span className="font-mono text-xs text-ink-4">
          {fmtRelative(r.updated_at ?? r.created_at)}
        </span>
      ),
    },
  ];

  return (
    <div className="space-y-5">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-[20px] font-semibold text-ink-1">Cases</h1>
          <p className="mt-1 text-[13px] text-ink-3">
            Active and archived investigations from <code className="font-mono text-cyan">/v1/cases</code>.
          </p>
        </div>

        <div className="flex items-center gap-2">
          <div className="inline-flex rounded-md border border-line bg-surface p-0.5">
            <button
              type="button"
              onClick={() => setMode('table')}
              className={`rounded px-2.5 py-1 text-xs font-medium ${
                mode === 'table' ? 'bg-surface-3 text-ink-1' : 'text-ink-4 hover:text-ink-2'
              }`}
            >
              Table
            </button>
            <button
              type="button"
              onClick={() => setMode('board')}
              className={`rounded px-2.5 py-1 text-xs font-medium ${
                mode === 'board' ? 'bg-surface-3 text-ink-1' : 'text-ink-4 hover:text-ink-2'
              }`}
            >
              Board
            </button>
          </div>

          <button
            type="button"
            onClick={() => setSheetOpen(true)}
            className="rounded-md bg-amber px-3 py-1.5 text-xs font-semibold text-canvas hover:bg-amber-dim"
          >
            New case
          </button>
        </div>
      </header>

      <FilterBar
        query={{
          value: search,
          onChange: setSearch,
          placeholder: 'Filter by code, title, or client ref…',
        }}
        selects={[
          {
            key: 'status',
            label: 'Status',
            value: statusFilter,
            onChange: setStatusFilter,
            options: [
              { value: '', label: 'All' },
              { value: 'intake', label: 'Intake' },
              { value: 'active', label: 'Active' },
              { value: 'review', label: 'Review' },
              { value: 'closed', label: 'Closed' },
            ],
          },
        ]}
        chips={[
          ...(statusFilter
            ? [
                {
                  key: 'status',
                  label: `status: ${statusFilter}`,
                  onRemove: () => setStatusFilter(''),
                },
              ]
            : []),
        ]}
      />

      {casesQuery.isPending ? (
        <div className="rounded-md border border-line bg-surface px-4 py-8 text-center text-sm text-ink-4">
          Loading cases…
        </div>
      ) : casesQuery.isError ? (
        <EmptyState
          title="Cannot load cases"
          body="GET /v1/cases failed. Verify the backend is running on 127.0.0.1:8080."
          action={
            <button
              type="button"
              onClick={() => void casesQuery.refetch()}
              className="rounded-md border border-line-strong bg-surface-2 px-3 py-1.5 text-xs text-ink"
            >
              Retry
            </button>
          }
        />
      ) : mode === 'table' ? (
        <DataTable
          columns={columns}
          rows={filtered}
          rowKey={(r) => r.id}
          onRowClick={openCase}
          caption="Workspace cases"
          empty={
            <EmptyState
              title="No cases match"
              body="Create a case to bind observations, entities, and evidence under an explicit legal basis."
              action={
                <button
                  type="button"
                  onClick={() => setSheetOpen(true)}
                  className="rounded-md bg-amber px-3 py-1.5 text-xs font-semibold text-canvas"
                >
                  New case
                </button>
              }
            />
          }
        />
      ) : (
        <div className="grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-4">
          {BOARD_STATUSES.map((status) => {
            const colRows = filtered.filter(
              (r) => (r.status ?? 'intake').toLowerCase() === status,
            );
            return (
              <section
                key={status}
                aria-label={`${status} cases`}
                className="flex flex-col rounded-md border border-line bg-surface"
              >
                <div className="flex items-center justify-between border-b border-line px-3 py-2">
                  <StatusPill value={status} />
                  <span className="font-mono text-xs text-ink-4">{colRows.length}</span>
                </div>
                <div className="space-y-2 p-2.5">
                  {colRows.length === 0 ? (
                    <p className="px-2 py-4 text-center text-xs text-ink-4">No cases</p>
                  ) : (
                    colRows.map((c) => (
                      <button
                        key={c.id}
                        type="button"
                        onClick={() => openCase(c)}
                        className="w-full rounded-md border border-line bg-canvas p-3 text-left transition-colors hover:border-line-strong"
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-mono text-xs text-cyan">
                            {c.code ?? shortHash(c.id)}
                          </span>
                          <span className="font-mono text-[11px] text-ink-4">
                            {fmtRelative(c.updated_at ?? c.created_at)}
                          </span>
                        </div>
                        <p className="mt-1 text-sm font-medium text-ink-1">
                          {c.title ?? 'Untitled'}
                        </p>
                        {c.classification ? (
                          <p className="mt-1 font-mono text-[11px] text-ink-4">
                            {c.classification}
                          </p>
                        ) : null}
                      </button>
                    ))
                  )}
                </div>
              </section>
            );
          })}
        </div>
      )}

      <SideSheet
        open={sheetOpen}
        onClose={() => setSheetOpen(false)}
        title="New case"
        description="Creates an investigation record with required legal basis and authorization reference."
      >
        <form id="new-case-form" onSubmit={onCreate} className="space-y-4">
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div>
              <label htmlFor="case-code" className="block text-xs font-medium text-ink-2">
                Case code *
              </label>
              <input
                id="case-code"
                required
                value={code}
                onChange={(e) => setCode(e.target.value)}
                placeholder="CASE-2026-001"
                className="mt-1 w-full rounded-md border border-line bg-canvas px-3 py-1.5 font-mono text-sm text-ink focus:border-cyan focus:outline-none"
              />
            </div>

            <div>
              <label htmlFor="case-class" className="block text-xs font-medium text-ink-2">
                Classification
              </label>
              <select
                id="case-class"
                value={classification}
                onChange={(e) => setClassification(e.target.value)}
                className="mt-1 w-full rounded-md border border-line bg-canvas px-3 py-1.5 text-sm text-ink focus:border-cyan focus:outline-none"
              >
                <option value="public">Public</option>
                <option value="confidential">Confidential</option>
                <option value="restricted">Restricted</option>
              </select>
            </div>
          </div>

          <div>
            <label htmlFor="case-title" className="block text-xs font-medium text-ink-2">
              Title *
            </label>
            <input
              id="case-title"
              required
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="Acme Corp external exposure review"
              className="mt-1 w-full rounded-md border border-line bg-canvas px-3 py-1.5 text-sm text-ink focus:border-cyan focus:outline-none"
            />
          </div>

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div>
              <label htmlFor="case-legal" className="block text-xs font-medium text-ink-2">
                Legal basis *
              </label>
              <input
                id="case-legal"
                required
                value={legalBasis}
                onChange={(e) => setLegalBasis(e.target.value)}
                className="mt-1 w-full rounded-md border border-line bg-canvas px-3 py-1.5 text-sm text-ink focus:border-cyan focus:outline-none"
              />
            </div>

            <div>
              <label htmlFor="case-auth" className="block text-xs font-medium text-ink-2">
                Authorization ref *
              </label>
              <input
                id="case-auth"
                required
                value={authReference}
                onChange={(e) => setAuthReference(e.target.value)}
                placeholder="ENG-2026-44"
                className="mt-1 w-full rounded-md border border-line bg-canvas px-3 py-1.5 font-mono text-sm text-ink focus:border-cyan focus:outline-none"
              />
            </div>
          </div>

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div>
              <label htmlFor="case-client" className="block text-xs font-medium text-ink-2">
                Client / matter ref
              </label>
              <input
                id="case-client"
                value={clientRef}
                onChange={(e) => setClientRef(e.target.value)}
                className="mt-1 w-full rounded-md border border-line bg-canvas px-3 py-1.5 text-sm text-ink focus:border-cyan focus:outline-none"
              />
            </div>

            <div>
              <label htmlFor="case-jurisdiction" className="block text-xs font-medium text-ink-2">
                Jurisdiction
              </label>
              <input
                id="case-jurisdiction"
                value={jurisdiction}
                onChange={(e) => setJurisdiction(e.target.value)}
                placeholder="GB / EU"
                className="mt-1 w-full rounded-md border border-line bg-canvas px-3 py-1.5 text-sm text-ink focus:border-cyan focus:outline-none"
              />
            </div>
          </div>

          <div>
            <label htmlFor="case-scope" className="block text-xs font-medium text-ink-2">
              Initial scope note
            </label>
            <textarea
              id="case-scope"
              rows={3}
              value={scopeNote}
              onChange={(e) => setScopeNote(e.target.value)}
              className="mt-1 w-full rounded-md border border-line bg-canvas px-3 py-1.5 text-sm text-ink focus:border-cyan focus:outline-none"
            />
          </div>

          {createCase.error ? (
            <div
              role="alert"
              className="rounded-md border border-bad/60 bg-[#241215] px-3 py-2 text-xs text-[#fca5a5]"
            >
              {createCase.error.message}
            </div>
          ) : null}

          <div className="flex items-center justify-end gap-2 border-t border-line pt-4">
            <button
              type="button"
              onClick={() => setSheetOpen(false)}
              className="rounded-md border border-line px-3 py-1.5 text-xs text-ink-3 hover:text-ink"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={createCase.isPending}
              className="rounded-md bg-amber px-4 py-1.5 text-xs font-semibold text-canvas hover:bg-amber-dim disabled:opacity-50"
            >
              {createCase.isPending ? 'Creating…' : 'Create case'}
            </button>
          </div>
        </form>
      </SideSheet>
    </div>
  );
}
