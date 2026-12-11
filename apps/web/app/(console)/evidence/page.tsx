'use client';

import * as React from 'react';
import {
  useCaseRows,
  useEvidence,
  useEvidenceDetail,
  useEvidenceRows,
  useRegisterEvidence,
} from '@/lib/queries';
import type { EvidenceRow } from '@/lib/types';
import { fmtBytes, fmtDate, shortHash } from '@/lib/format';
import { CopyButton } from '@/components/ui/CopyButton';
import { DataTable, type Column } from '@/components/ui/DataTable';
import { EmptyState } from '@/components/ui/EmptyState';
import { ExternalLink } from '@/components/ui/ExternalLink';
import { FilterBar } from '@/components/ui/FilterBar';
import { SideSheet } from '@/components/ui/SideSheet';
import { TaintBadge, taintRowClass } from '@/components/ui/TaintBadge';

export default function EvidencePage() {
  const [taintFilter, setTaintFilter] = React.useState('');
  const [query, setQuery] = React.useState('');
  const [registerOpen, setRegisterOpen] = React.useState(false);
  const [selectedId, setSelectedId] = React.useState<string | undefined>(undefined);

  const evidenceQuery = useEvidence({ taint: taintFilter });
  const rows = useEvidenceRows({ taint: taintFilter });
  const detailQuery = useEvidenceDetail(selectedId);
  const cases = useCaseRows();
  const register = useRegisterEvidence();

  // Register-metadata form state (NO file upload control — metadata only)
  const [sha256, setSha256] = React.useState('');
  const [sizeBytes, setSizeBytes] = React.useState('');
  const [taint, setTaint] = React.useState<'A' | 'B' | 'C'>('A');
  const [mime, setMime] = React.useState('');
  const [originalName, setOriginalName] = React.useState('');
  const [originUri, setOriginUri] = React.useState('');
  const [caseId, setCaseId] = React.useState('');
  const [note, setNote] = React.useState('');

  const filtered = React.useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return rows;
    return rows.filter(
      (r) =>
        (r.sha256 ?? '').toLowerCase().includes(q) ||
        (r.original_name ?? '').toLowerCase().includes(q) ||
        (r.origin_uri ?? '').toLowerCase().includes(q) ||
        (r.case_code ?? '').toLowerCase().includes(q),
    );
  }, [rows, query]);

  async function onRegister(event: React.FormEvent) {
    event.preventDefault();
    const parsedSize = Number(sizeBytes);
    if (!Number.isFinite(parsedSize) || parsedSize < 0) return;
    try {
      await register.mutateAsync({
        sha256: sha256.trim(),
        size_bytes: parsedSize,
        taint,
        mime: mime.trim() || undefined,
        original_name: originalName.trim() || undefined,
        origin_uri: originUri.trim() || undefined,
        case_id: caseId || undefined,
        note: note.trim() || undefined,
      });
      setRegisterOpen(false);
      setSha256('');
      setSizeBytes('');
      setMime('');
      setOriginalName('');
      setOriginUri('');
      setCaseId('');
      setNote('');
    } catch {
      // Displayed inline via register.error
    }
  }

  const columns: Column<EvidenceRow>[] = [
    {
      key: 'sha256',
      header: 'SHA-256',
      sortValue: (r) => r.sha256 ?? '',
      cell: (r) => (
        <span
          className="inline-flex items-center gap-1.5 font-mono text-xs text-ink-2"
          onClick={(e) => e.stopPropagation()}
        >
          <span>{shortHash(r.sha256)}</span>
          {r.sha256 ? <CopyButton value={r.sha256} label="copy" /> : null}
        </span>
      ),
    },
    {
      key: 'name',
      header: 'Filename / Origin',
      sortValue: (r) => r.original_name ?? r.origin_uri ?? '',
      cell: (r) => (
        <span className="max-w-56 truncate text-xs text-ink-1">
          {r.original_name ?? r.origin_uri ?? '—'}
        </span>
      ),
    },
    {
      key: 'mime',
      header: 'MIME',
      sortValue: (r) => r.mime ?? '',
      cell: (r) => <span className="font-mono text-xs text-ink-3">{r.mime ?? '—'}</span>,
    },
    {
      key: 'size',
      header: 'Size',
      align: 'right',
      sortValue: (r) => r.size_bytes ?? 0,
      cell: (r) => <span className="font-mono text-xs">{fmtBytes(r.size_bytes)}</span>,
    },
    {
      key: 'taint',
      header: 'Taint',
      sortValue: (r) => r.taint ?? '',
      cell: (r) => <TaintBadge taint={r.taint} />,
    },
    {
      key: 'case',
      header: 'Case',
      sortValue: (r) => r.case_code ?? r.case_id ?? '',
      cell: (r) => (
        <span className="font-mono text-xs text-cyan">
          {r.case_code ?? (r.case_id ? shortHash(r.case_id) : '—')}
        </span>
      ),
    },
    {
      key: 'custody',
      header: 'Custody',
      align: 'right',
      sortValue: (r) => r.custody_count ?? 0,
      cell: (r) => (
        <span className="font-mono text-xs text-ink-3">{r.custody_count ?? '—'}</span>
      ),
    },
    {
      key: 'verified',
      header: 'Verified',
      cell: (r) =>
        r.verified_at ? (
          <span className="font-mono text-xs text-green">✓</span>
        ) : (
          <span className="font-mono text-xs text-ink-4">—</span>
        ),
    },
  ];

  const detail = detailQuery.data;

  return (
    <div className="space-y-5">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-[20px] font-semibold text-ink-1">Evidence Vault</h1>
          <p className="mt-1 text-[13px] text-ink-3">
            Content-addressed artifact metadata and chain of custody (<code className="font-mono text-cyan">/v1/evidence</code>).
          </p>
        </div>

        <button
          type="button"
          onClick={() => setRegisterOpen(true)}
          className="rounded-md bg-amber px-3 py-1.5 text-xs font-semibold text-canvas hover:bg-amber-dim"
        >
          Register metadata
        </button>
      </header>

      <FilterBar
        query={{
          value: query,
          onChange: setQuery,
          placeholder: 'Filter by SHA-256, filename, origin URI, or case…',
        }}
        selects={[
          {
            key: 'taint',
            label: 'Taint',
            value: taintFilter,
            onChange: setTaintFilter,
            options: [
              { value: '', label: 'All' },
              { value: 'A', label: 'A — Public' },
              { value: 'B', label: 'B — Sensitive' },
              { value: 'C', label: 'C — Breach content' },
            ],
          },
        ]}
      />

      {evidenceQuery.isPending ? (
        <div className="rounded-md border border-line bg-surface px-4 py-8 text-center text-sm text-ink-4">
          Loading evidence registry…
        </div>
      ) : evidenceQuery.isError ? (
        <EmptyState
          title="Cannot load evidence"
          body="GET /v1/evidence failed. Verify the backend is running."
          action={
            <button
              type="button"
              onClick={() => void evidenceQuery.refetch()}
              className="rounded-md border border-line-strong bg-surface-2 px-3 py-1.5 text-xs text-ink"
            >
              Retry
            </button>
          }
        />
      ) : (
        <DataTable
          columns={columns}
          rows={filtered}
          rowKey={(r) => r.id}
          rowClassName={(r) => taintRowClass(r.taint)}
          selectedKey={selectedId ?? null}
          onRowClick={(r) => setSelectedId(r.id)}
          caption="Registered evidence items"
          empty={
            <EmptyState
              title="No evidence registered yet"
              body="Register SHA-256 metadata for artifacts stored in the evidence vault. File bytes are never uploaded through the browser."
              action={
                <button
                  type="button"
                  onClick={() => setRegisterOpen(true)}
                  className="rounded-md bg-amber px-3 py-1.5 text-xs font-semibold text-canvas"
                >
                  Register metadata
                </button>
              }
            />
          }
        />
      )}

      <SideSheet
        open={Boolean(selectedId)}
        onClose={() => setSelectedId(undefined)}
        title={`Custody trail · ${shortHash(detail?.sha256 ?? selectedId)}`}
        description="Append-only chain of custody for this evidence item."
      >
        {detailQuery.isPending ? (
          <p className="text-xs text-ink-4">Loading custody trail…</p>
        ) : detail ? (
          <div className="space-y-4 text-xs">
            <div className="flex flex-wrap items-center gap-2">
              <TaintBadge taint={detail.taint} showWord />
              {detail.verified_at ? (
                <span className="rounded border border-ok/50 bg-ok/10 px-2 py-0.5 font-mono text-ok">
                  verified {fmtDate(detail.verified_at)}
                </span>
              ) : (
                <span className="rounded border border-line px-2 py-0.5 font-mono text-ink-4">
                  not verified yet
                </span>
              )}
            </div>

            <dl className="space-y-2 rounded-md border border-line bg-canvas p-3">
              <div className="flex justify-between gap-2">
                <dt className="text-ink-4">SHA-256</dt>
                <dd className="flex items-center gap-1.5 font-mono text-ink-1">
                  <span>{shortHash(detail.sha256, 12, 8)}</span>
                  {detail.sha256 ? <CopyButton value={detail.sha256} label="copy" /> : null}
                </dd>
              </div>
              <div className="flex justify-between gap-2">
                <dt className="text-ink-4">Filename</dt>
                <dd className="text-ink-2">{detail.original_name ?? '—'}</dd>
              </div>
              <div className="flex justify-between gap-2">
                <dt className="text-ink-4">MIME / Size</dt>
                <dd className="font-mono text-ink-2">
                  {detail.mime ?? '—'} · {fmtBytes(detail.size_bytes)}
                </dd>
              </div>
              {detail.origin_uri ? (
                <div className="space-y-1">
                  <dt className="text-ink-4">Origin URI</dt>
                  <dd>
                    <ExternalLink url={detail.origin_uri} />
                  </dd>
                </div>
              ) : null}
            </dl>

            <div>
              <h3 className="mb-2 font-semibold text-ink-1">
                Custody events ({detail.custody?.length ?? 0})
              </h3>
              {detail.custody && detail.custody.length > 0 ? (
                <ol className="space-y-2 border-l border-line pl-3">
                  {detail.custody.map((ev, i) => (
                    <li key={i} className="space-y-0.5">
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-mono font-medium text-cyan">
                          {ev.action ?? 'event'}
                        </span>
                        <span className="font-mono text-[11px] text-ink-4">
                          {fmtDate(ev.at)}
                        </span>
                      </div>
                      <p className="text-ink-3">
                        actor: {ev.actor_label ?? ev.actor_id ?? '—'}
                      </p>
                      {ev.note ? <p className="text-ink-2">{ev.note}</p> : null}
                      {ev.sha256_at_event ? (
                        <p className="font-mono text-[11px] text-ink-4">
                          hash {shortHash(ev.sha256_at_event)}
                        </p>
                      ) : null}
                    </li>
                  ))}
                </ol>
              ) : (
                <p className="text-ink-4">No custody events recorded.</p>
              )}
            </div>
          </div>
        ) : (
          <p className="text-xs text-ink-4">Unable to load evidence detail.</p>
        )}
      </SideSheet>

      <SideSheet
        open={registerOpen}
        onClose={() => setRegisterOpen(false)}
        title="Register evidence metadata"
        description="Records SHA-256 metadata in the vault ledger. Raw artifact bytes are ingested out-of-band, never uploaded via the browser."
      >
        <form onSubmit={onRegister} className="space-y-4">
          <div>
            <label htmlFor="ev-sha" className="block text-xs font-medium text-ink-2">
              SHA-256 digest *
            </label>
            <input
              id="ev-sha"
              required
              pattern="[a-fA-F0-9]{64}"
              value={sha256}
              onChange={(e) => setSha256(e.target.value)}
              placeholder="64-character hex digest"
              className="mt-1 w-full rounded-md border border-line bg-canvas px-3 py-1.5 font-mono text-xs text-ink focus:border-cyan focus:outline-none"
            />
          </div>

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div>
              <label htmlFor="ev-size" className="block text-xs font-medium text-ink-2">
                Size (bytes) *
              </label>
              <input
                id="ev-size"
                type="number"
                min={0}
                required
                value={sizeBytes}
                onChange={(e) => setSizeBytes(e.target.value)}
                className="mt-1 w-full rounded-md border border-line bg-canvas px-3 py-1.5 font-mono text-sm text-ink focus:border-cyan focus:outline-none"
              />
            </div>

            <div>
              <label htmlFor="ev-taint" className="block text-xs font-medium text-ink-2">
                Taint grade *
              </label>
              <select
                id="ev-taint"
                value={taint}
                onChange={(e) => setTaint(e.target.value as 'A' | 'B' | 'C')}
                className="mt-1 w-full rounded-md border border-line bg-canvas px-3 py-1.5 text-sm text-ink focus:border-cyan focus:outline-none"
              >
                <option value="A">A — Public aggregate</option>
                <option value="B">B — Sensitive metadata</option>
                <option value="C">C — Breach content</option>
              </select>
            </div>
          </div>

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div>
              <label htmlFor="ev-name" className="block text-xs font-medium text-ink-2">
                Original filename
              </label>
              <input
                id="ev-name"
                value={originalName}
                onChange={(e) => setOriginalName(e.target.value)}
                className="mt-1 w-full rounded-md border border-line bg-canvas px-3 py-1.5 text-sm text-ink focus:border-cyan focus:outline-none"
              />
            </div>

            <div>
              <label htmlFor="ev-mime" className="block text-xs font-medium text-ink-2">
                MIME type
              </label>
              <input
                id="ev-mime"
                value={mime}
                onChange={(e) => setMime(e.target.value)}
                placeholder="application/pdf"
                className="mt-1 w-full rounded-md border border-line bg-canvas px-3 py-1.5 font-mono text-sm text-ink focus:border-cyan focus:outline-none"
              />
            </div>
          </div>

          <div>
            <label htmlFor="ev-origin" className="block text-xs font-medium text-ink-2">
              Origin URI
            </label>
            <input
              id="ev-origin"
              value={originUri}
              onChange={(e) => setOriginUri(e.target.value)}
              placeholder="https://example.invalid/artifact"
              className="mt-1 w-full rounded-md border border-line bg-canvas px-3 py-1.5 font-mono text-xs text-ink focus:border-cyan focus:outline-none"
            />
          </div>

          <div>
            <label htmlFor="ev-case" className="block text-xs font-medium text-ink-2">
              Bind to case
            </label>
            <select
              id="ev-case"
              value={caseId}
              onChange={(e) => setCaseId(e.target.value)}
              className="mt-1 w-full rounded-md border border-line bg-canvas px-3 py-1.5 text-sm text-ink focus:border-cyan focus:outline-none"
            >
              <option value="">Unbound</option>
              {cases.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.code ?? shortHash(c.id)} — {c.title ?? 'Untitled'}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label htmlFor="ev-note" className="block text-xs font-medium text-ink-2">
              Custody note
            </label>
            <textarea
              id="ev-note"
              rows={2}
              value={note}
              onChange={(e) => setNote(e.target.value)}
              className="mt-1 w-full rounded-md border border-line bg-canvas px-3 py-1.5 text-sm text-ink focus:border-cyan focus:outline-none"
            />
          </div>

          {register.error ? (
            <div
              role="alert"
              className="rounded-md border border-bad/60 bg-[#241215] px-3 py-2 text-xs text-[#fca5a5]"
            >
              {register.error.message}
            </div>
          ) : null}

          <div className="flex items-center justify-end gap-2 border-t border-line pt-4">
            <button
              type="button"
              onClick={() => setRegisterOpen(false)}
              className="rounded-md border border-line px-3 py-1.5 text-xs text-ink-3 hover:text-ink"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={register.isPending}
              className="rounded-md bg-amber px-4 py-1.5 text-xs font-semibold text-canvas hover:bg-amber-dim disabled:opacity-50"
            >
              {register.isPending ? 'Registering…' : 'Register metadata'}
            </button>
          </div>
        </form>
      </SideSheet>
    </div>
  );
}
