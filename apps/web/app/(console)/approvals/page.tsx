'use client';

import * as React from 'react';
import Link from 'next/link';
import { useApprovalRows, useApprovals } from '@/lib/queries';
import type { ApprovalRow } from '@/lib/types';
import { fmtDate, shortHash, titleCase } from '@/lib/format';
import { EmptyState } from '@/components/ui/EmptyState';
import { FilterBar } from '@/components/ui/FilterBar';
import { StatusPill } from '@/components/ui/StatusPill';

export default function ApprovalsPage() {
  const [statusFilter, setStatusFilter] = React.useState('pending');
  const query = useApprovals(statusFilter);
  const rows = useApprovalRows(statusFilter);

  return (
    <div className="space-y-5">
      <header>
        <h1 className="text-[20px] font-semibold text-ink-1">Approvals</h1>
        <p className="mt-1 text-[13px] text-ink-3">
          Policy-paused actions requiring human sign-off (<code className="font-mono text-cyan">/v1/approvals</code>).
        </p>
      </header>

      <FilterBar
        selects={[
          {
            key: 'status',
            label: 'Status',
            value: statusFilter,
            onChange: setStatusFilter,
            options: [
              { value: 'pending', label: 'Pending' },
              { value: 'approved', label: 'Approved' },
              { value: 'denied', label: 'Denied' },
              { value: '', label: 'All' },
            ],
          },
        ]}
      />

      {query.isPending ? (
        <div className="rounded-md border border-line bg-surface px-4 py-8 text-center text-sm text-ink-4">
          Loading approval queue…
        </div>
      ) : query.isError ? (
        <EmptyState
          title="Cannot load approvals"
          body="GET /v1/approvals returned an error."
          action={
            <button
              type="button"
              onClick={() => void query.refetch()}
              className="rounded-md border border-line-strong bg-surface-2 px-3 py-1.5 text-xs text-ink"
            >
              Retry
            </button>
          }
        />
      ) : rows.length === 0 ? (
        <EmptyState
          title="No approvals in queue"
          body="Policy-gated actions (Tier-B Tor fetches, PII exports, person entity merges, and deletions) appear here when paused for review."
        />
      ) : (
        <ul className="space-y-3">
          {rows.map((item: ApprovalRow) => (
            <li
              key={item.id}
              className="rounded-md border border-line bg-surface p-4 space-y-2.5"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-mono text-xs text-cyan">
                    {titleCase(item.action ?? 'approval')}
                  </span>
                  <span className="text-sm font-medium text-ink-1">
                    {item.title ?? item.resource ?? shortHash(item.id)}
                  </span>
                </div>
                <StatusPill value={item.status} />
              </div>

              <div className="grid gap-2 text-xs text-ink-3 sm:grid-cols-2 lg:grid-cols-4">
                <div>
                  <span className="text-ink-4">Resource: </span>
                  <span className="font-mono text-ink-2">{item.resource ?? '—'}</span>
                </div>
                <div>
                  <span className="text-ink-4">Run / Step: </span>
                  <span className="font-mono text-ink-2">
                    {item.run_id ? shortHash(item.run_id) : '—'}
                    {item.step_id ? ` · ${item.step_id}` : ''}
                  </span>
                </div>
                <div>
                  <span className="text-ink-4">Case: </span>
                  {item.case_code || item.case_id ? (
                    <Link
                      href={`/cases/${encodeURIComponent(item.case_code ?? item.case_id!)}`}
                      className="font-mono text-cyan hover:underline"
                    >
                      {item.case_code ?? shortHash(item.case_id)}
                    </Link>
                  ) : (
                    <span>—</span>
                  )}
                </div>
                <div>
                  <span className="text-ink-4">Expires: </span>
                  <span className="font-mono text-ink-2">{fmtDate(item.expires_at)}</span>
                </div>
              </div>

              {item.reason ? (
                <p className="text-xs text-ink-2">Reason: {item.reason}</p>
              ) : null}

              {item.decided_by || item.decision_note ? (
                <p className="border-t border-line pt-2 text-xs text-ink-4">
                  Decided by {item.decided_by_name ?? item.decided_by ?? '—'} at{' '}
                  {fmtDate(item.decided_at)}
                  {item.decision_note ? ` — “${item.decision_note}”` : ''}
                </p>
              ) : null}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
