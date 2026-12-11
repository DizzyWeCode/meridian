'use client';

import * as React from 'react';
import Link from 'next/link';
import { useSearch } from '@/lib/queries';
import { fmtDate, shortHash } from '@/lib/format';
import { ConfidenceBar } from '@/components/ui/ConfidenceBar';
import { EmptyState } from '@/components/ui/EmptyState';
import { EntityChip } from '@/components/ui/EntityChip';
import { Icon } from '@/components/ui/Icon';
import { ProvenancePopover } from '@/components/ui/ProvenancePopover';
import { TaintBadge, taintRowClass } from '@/components/ui/TaintBadge';

type SearchMode = 'all' | 'entity' | 'fulltext';

export default function SearchPage() {
  const [input, setInput] = React.useState('');
  const [mode, setMode] = React.useState<SearchMode>('all');
  const inputRef = React.useRef<HTMLInputElement>(null);

  const search = useSearch(input, 50);

  React.useEffect(() => {
    function onKeyDown(event: KeyboardEvent) {
      const target = event.target as HTMLElement | null;
      const tag = target?.tagName?.toLowerCase();
      if (tag === 'input' || tag === 'textarea' || tag === 'select') return;
      if (event.key === '/') {
        event.preventDefault();
        inputRef.current?.focus();
      }
    }
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, []);

  const entities = search.data?.entities ?? [];
  const observations = search.data?.observations ?? [];
  const showEntities = mode === 'all' || mode === 'entity';
  const showObservations = mode === 'all' || mode === 'fulltext';
  const hasQuery = input.trim().length >= 2;

  return (
    <div className="space-y-5">
      <header>
        <h1 className="text-[20px] font-semibold text-ink-1">Search</h1>
        <p className="mt-1 text-[13px] text-ink-3">
          Entity and full-text search across observations (<code className="font-mono text-cyan">/v1/search</code>).
        </p>
      </header>

      <div className="space-y-3 rounded-md border border-line bg-surface p-4">
        <div className="relative">
          <Icon
            name="search"
            size={15}
            className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-ink-4"
          />
          <input
            ref={inputRef}
            autoFocus
            type="search"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder="Search entities, domains, handles, hashes, or observation text… (press / to focus)"
            className="w-full rounded-md border border-line bg-canvas py-2.5 pl-9 pr-3 text-sm text-ink placeholder:text-muted focus:border-cyan focus:outline-none"
          />
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-1.5">
            {(
              [
                { key: 'all', label: 'All' },
                { key: 'entity', label: 'Entity' },
                { key: 'fulltext', label: 'Full-text' },
              ] as const
            ).map((m) => (
              <button
                key={m.key}
                type="button"
                onClick={() => setMode(m.key)}
                className={`rounded-md border px-2.5 py-1 text-xs font-medium transition-colors ${
                  mode === m.key
                    ? 'border-amber/60 bg-amber/10 text-amber'
                    : 'border-line bg-canvas text-ink-3 hover:text-ink-1'
                }`}
              >
                {m.label}
              </button>
            ))}
          </div>

          <span className="font-mono text-xs text-ink-4">
            {search.data?.backend ? `backend: ${search.data.backend}` : 'min 2 characters'}
          </span>
        </div>
      </div>

      {!hasQuery ? (
        <EmptyState
          title="Type at least 2 characters to search"
          body="Queries hit GET /v1/search across indexed entities and observations."
          hint="Press / to focus the search bar or ⌘K for the command palette"
        />
      ) : search.isPending ? (
        <div className="rounded-md border border-line bg-surface px-4 py-8 text-center text-sm text-ink-4">
          Searching…
        </div>
      ) : search.isError ? (
        <EmptyState
          title="Search request failed"
          body="GET /v1/search returned an error. Check backend availability."
        />
      ) : entities.length === 0 && observations.length === 0 ? (
        <EmptyState
          title={`No matches for “${input.trim()}”`}
          body="Try a broader term, a partial domain, or an entity identifier."
        />
      ) : (
        <div className="space-y-6">
          {showEntities && entities.length > 0 ? (
            <section aria-labelledby="search-entities-heading" className="space-y-2.5">
              <h2 id="search-entities-heading" className="text-sm font-semibold text-ink-1">
                Entities ({entities.length})
              </h2>
              <div className="grid gap-2.5 sm:grid-cols-2 lg:grid-cols-3">
                {entities.map((ent) => {
                  const kind = ent.type ?? 'entity';
                  const value = ent.canonical_name ?? ent.id;
                  const conf =
                    typeof ent.confidence === 'number'
                      ? ent.confidence
                      : typeof ent.confidence === 'string'
                        ? Number(ent.confidence)
                        : null;
                  return (
                    <div
                      key={ent.id}
                      className="flex flex-col gap-2 rounded-md border border-line bg-surface p-3"
                    >
                      <EntityChip kind={kind} value={value} />
                      <div className="flex items-center justify-between text-xs text-ink-4">
                        <ConfidenceBar value={Number.isFinite(conf) ? conf : null} />
                        {typeof ent.score === 'number' ? (
                          <span className="font-mono">score {ent.score.toFixed(2)}</span>
                        ) : null}
                      </div>
                    </div>
                  );
                })}
              </div>
            </section>
          ) : null}

          {showObservations && observations.length > 0 ? (
            <section aria-labelledby="search-obs-heading" className="space-y-2.5">
              <h2 id="search-obs-heading" className="text-sm font-semibold text-ink-1">
                Observations ({observations.length})
              </h2>
              <ul className="divide-y divide-line rounded-md border border-line bg-surface">
                {observations.map((obs) => {
                  const title =
                    obs.victim_name ?? obs.text ?? obs.source_uri ?? shortHash(obs.id);
                  const caseRef = obs.case_ref ?? obs.case_code ?? obs.case_id;
                  return (
                    <li
                      key={obs.id}
                      className={`flex flex-col gap-2 px-4 py-3 ${taintRowClass(obs.taint)}`}
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="rounded border border-line bg-surface-2 px-1.5 py-0.5 font-mono text-[11px] text-ink-3">
                            {obs.adapter ?? 'obs'}
                          </span>
                          <span className="text-sm font-medium text-ink-1">{title}</span>
                          {obs.taint ? <TaintBadge taint={obs.taint} /> : null}
                        </div>
                        <div className="flex items-center gap-2">
                          <ConfidenceBar value={obs.confidence} />
                          <ProvenancePopover observation={obs} />
                        </div>
                      </div>
                      <div className="flex flex-wrap items-center gap-3 text-xs text-ink-4">
                        <span className="font-mono">
                          {fmtDate(obs.observed_at ?? obs.created_at)}
                        </span>
                        {obs.legal_basis ? <span>legal basis: {obs.legal_basis}</span> : null}
                        {caseRef ? (
                          <Link
                            href={`/cases/${encodeURIComponent(caseRef)}`}
                            className="font-mono text-cyan hover:underline"
                          >
                            case {caseRef} →
                          </Link>
                        ) : null}
                      </div>
                    </li>
                  );
                })}
              </ul>
            </section>
          ) : null}
        </div>
      )}
    </div>
  );
}
