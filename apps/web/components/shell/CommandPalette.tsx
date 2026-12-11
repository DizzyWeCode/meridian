'use client';

/**
 * ⌘K command palette (cmdk): navigation, case switching, and live search against
 * `GET /v1/search`. Results are grouped into Entities and Observations from
 * `SearchView`.
 */

import * as React from 'react';
import { useRouter } from 'next/navigation';
import { Command } from 'cmdk';
import { NAV_ITEMS } from '@/components/shell/nav';
import { useCaseRows, useCases, useSearch } from '@/lib/queries';
import { useUiStore } from '@/lib/store';
import { shortHash, titleCase } from '@/lib/format';
import { ConfidenceBar } from '@/components/ui/ConfidenceBar';
import { TaintBadge } from '@/components/ui/TaintBadge';
import { Icon } from '@/components/ui/Icon';
import { entityHref } from '@/components/ui/EntityChip';

interface Props {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}

function useDebounced(value: string, ms: number): string {
  const [debounced, setDebounced] = React.useState(value);
  React.useEffect(() => {
    const t = setTimeout(() => setDebounced(value), ms);
    return () => clearTimeout(t);
  }, [value, ms]);
  return debounced;
}

export default function CommandPalette({ open, onOpenChange }: Props) {
  const router = useRouter();
  const setActiveCase = useUiStore((s) => s.setActiveCase);
  const [query, setQuery] = React.useState('');
  const debounced = useDebounced(query, 200);

  const cases = useCases();
  const caseRows = useCaseRows();
  const search = useSearch(debounced, 30);

  React.useEffect(() => {
    if (!open) setQuery('');
  }, [open]);

  const go = React.useCallback(
    (href: string) => {
      onOpenChange(false);
      router.push(href);
    },
    [onOpenChange, router],
  );

  const q = debounced.trim().toLowerCase();
  const filteredCases = React.useMemo(() => {
    if (!q) return caseRows.slice(0, 8);
    return caseRows
      .filter(
        (c) =>
          (c.code ?? '').toLowerCase().includes(q) ||
          (c.title ?? '').toLowerCase().includes(q),
      )
      .slice(0, 8);
  }, [caseRows, q]);

  const entities = search.data?.entities ?? [];
  const observations = search.data?.observations ?? [];
  const searching = q.length >= 2;
  const totalHits = entities.length + observations.length;

  return (
    <>
      {open ? (
        <div
          className="scrim fixed inset-0 z-50"
          aria-hidden="true"
          onClick={() => onOpenChange(false)}
        />
      ) : null}
      <div
        role="dialog"
        aria-modal="true"
        aria-label="Command palette"
        className={
          'fixed left-1/2 top-[12vh] z-50 w-[min(640px,92vw)] -translate-x-1/2 overflow-hidden rounded-lg border border-line bg-surface shadow-[0_2px_8px_rgba(0,0,0,0.45)] transition-opacity ' +
          (open ? 'opacity-100' : 'pointer-events-none opacity-0')
        }
      >
        <Command loop label="Command palette">
          <div className="flex items-center gap-2 border-b border-line px-3">
            <Icon name="search" size={15} className="shrink-0 text-ink-4" />
            <Command.Input
              autoFocus={open}
              value={query}
              onValueChange={setQuery}
              placeholder="Search entities, text, cases — or type a destination"
              className="h-11 w-full bg-transparent text-[14px] text-ink-1 outline-none placeholder:text-ink-4"
            />
            <kbd className="rounded border border-line px-1.5 py-0.5 font-mono text-[11px] text-ink-4">
              esc
            </kbd>
          </div>

          <Command.List className="max-h-[52vh] overflow-y-auto p-1.5">
            <Command.Empty className="px-3 py-6 text-center text-[13px] text-ink-3">
              {searching
                ? search.isFetching
                  ? 'Searching…'
                  : `No matches for “${debounced}”.`
                : 'Type to search. Two characters starts a live query.'}
            </Command.Empty>

            {!searching ? (
              <>
                <Command.Group
                  heading="Go"
                  className="[&_[cmdk-group-heading]]:px-2 [&_[cmdk-group-heading]]:py-1.5 [&_[cmdk-group-heading]]:text-[11px] [&_[cmdk-group-heading]]:font-medium [&_[cmdk-group-heading]]:text-ink-4"
                >
                  {NAV_ITEMS.map((item) => {
                    const ItemIcon = item.icon;
                    return (
                      <Command.Item
                        key={item.href}
                        value={`go ${item.label}`}
                        onSelect={() => go(item.href)}
                        className="flex cursor-pointer items-center gap-2.5 rounded px-2 py-2 text-[13px] text-ink-2 aria-selected:bg-surface-3 aria-selected:text-ink-1"
                      >
                        <ItemIcon size={15} className="text-ink-4" />
                        <span className="flex-1">{item.label}</span>
                        {item.chord ? (
                          <kbd className="font-mono text-[11px] text-ink-4">g {item.chord}</kbd>
                        ) : null}
                        {item.phase ? (
                          <span className="font-mono text-[10px] text-ink-4">{item.phase}</span>
                        ) : null}
                      </Command.Item>
                    );
                  })}
                </Command.Group>

                <Command.Group
                  heading="Cases"
                  className="[&_[cmdk-group-heading]]:px-2 [&_[cmdk-group-heading]]:py-1.5 [&_[cmdk-group-heading]]:text-[11px] [&_[cmdk-group-heading]]:font-medium [&_[cmdk-group-heading]]:text-ink-4"
                >
                  {filteredCases.map((c) => {
                    const targetRef = c.ref ?? c.code ?? c.id;
                    return (
                      <Command.Item
                        key={c.id}
                        value={`case ${c.code ?? ''} ${c.title ?? ''}`}
                        onSelect={() => {
                          setActiveCase(c.id, targetRef);
                          go(`/cases/${encodeURIComponent(targetRef)}`);
                        }}
                        className="flex cursor-pointer items-center gap-2.5 rounded px-2 py-2 text-[13px] text-ink-2 aria-selected:bg-surface-3 aria-selected:text-ink-1"
                      >
                        <span className="w-[90px] shrink-0 truncate font-mono text-[12px] tabular-nums text-ink-3">
                          {c.code ?? shortHash(c.id)}
                        </span>
                        <span className="flex-1 truncate">{c.title ?? 'Untitled'}</span>
                        <span className="font-mono text-[11px] text-ink-4">{c.status ?? '—'}</span>
                      </Command.Item>
                    );
                  })}
                  {filteredCases.length === 0 && cases.data ? (
                    <div className="px-3 py-2 text-[12px] text-ink-4">
                      No cases yet — create one from Cases → New case.
                    </div>
                  ) : null}
                </Command.Group>
              </>
            ) : null}

            {searching && totalHits > 0 ? (
              <>
                {entities.length > 0 ? (
                  <Command.Group
                    heading={`Entities — ${entities.length}`}
                    className="[&_[cmdk-group-heading]]:px-2 [&_[cmdk-group-heading]]:py-1.5 [&_[cmdk-group-heading]]:text-[11px] [&_[cmdk-group-heading]]:font-medium [&_[cmdk-group-heading]]:text-ink-4"
                  >
                    {entities.map((ent) => {
                      const kind = ent.type ?? 'entity';
                      const value = ent.canonical_name ?? ent.id;
                      return (
                        <Command.Item
                          key={`ent-${ent.id}`}
                          value={`entity ${kind} ${value}`}
                          onSelect={() => go(entityHref(kind, value))}
                          className="flex cursor-pointer items-center gap-2.5 rounded px-2 py-2 text-[13px] text-ink-2 aria-selected:bg-surface-3"
                        >
                          <span className="rounded border border-line px-1.5 py-0.5 font-mono text-[10px] uppercase text-ink-4">
                            {kind}
                          </span>
                          <span className="flex-1 truncate font-mono text-cyan">{value}</span>
                          {typeof ent.confidence === 'number' ? (
                            <ConfidenceBar value={ent.confidence} showLexicon={false} />
                          ) : null}
                        </Command.Item>
                      );
                    })}
                  </Command.Group>
                ) : null}

                {observations.length > 0 ? (
                  <Command.Group
                    heading={`Observations — ${observations.length}`}
                    className="[&_[cmdk-group-heading]]:px-2 [&_[cmdk-group-heading]]:py-1.5 [&_[cmdk-group-heading]]:text-[11px] [&_[cmdk-group-heading]]:font-medium [&_[cmdk-group-heading]]:text-ink-4"
                  >
                    {observations.map((obs) => {
                      const title =
                        obs.victim_name ??
                        obs.text ??
                        obs.source_uri ??
                        shortHash(obs.id);
                      const targetRef = obs.case_ref ?? obs.case_code ?? obs.case_id;
                      const href = targetRef
                        ? `/cases/${encodeURIComponent(targetRef)}`
                        : `/search?q=${encodeURIComponent(debounced)}`;
                      return (
                        <Command.Item
                          key={`obs-${obs.id}`}
                          value={`obs ${obs.adapter ?? ''} ${title} ${obs.id}`}
                          onSelect={() => go(href)}
                          className="flex cursor-pointer flex-col gap-1 rounded px-2 py-2 aria-selected:bg-surface-3"
                        >
                          <span className="flex w-full items-center gap-2">
                            <span className="rounded border border-line px-1.5 py-0.5 font-mono text-[10px] text-ink-4">
                              {obs.adapter ?? 'obs'}
                            </span>
                            <span className="flex-1 truncate text-[13px] text-ink-1">{title}</span>
                            {obs.taint ? <TaintBadge taint={obs.taint} /> : null}
                          </span>
                          <span className="flex w-full items-center gap-3 text-[11px] text-ink-4">
                            <span>{titleCase(obs.legal_basis ?? 'no legal basis')}</span>
                            {typeof obs.rank === 'number' ? (
                              <span className="font-mono tabular-nums">rank {obs.rank.toFixed(3)}</span>
                            ) : null}
                          </span>
                        </Command.Item>
                      );
                    })}
                  </Command.Group>
                ) : null}
              </>
            ) : null}
          </Command.List>

          <div className="border-t border-line px-3 py-2 text-[11px] text-ink-4">
            ↑↓ navigate · ⏎ open · esc close · results from <code className="font-mono">/v1/search</code>
          </div>
        </Command>
      </div>
    </>
  );
}
