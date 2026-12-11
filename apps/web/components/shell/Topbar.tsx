'use client';

/**
 * Topbar: unmistakable active case switcher, ⌘K affordance, egress/health
 * indicator (strictly green/amber/red for operational health), notifications
 * derived from /v1/stats + /healthz, and profile menu.
 */

import * as React from 'react';
import Link from 'next/link';
import { usePathname, useRouter } from 'next/navigation';
import {
  useAuthMe,
  useCaseRows,
  useCases,
  useHealthz,
  useLogout,
  useNotifications,
  useStatsSnapshot,
} from '@/lib/queries';
import { useUiStore } from '@/lib/store';
import { shortHash, titleCase } from '@/lib/format';
import { Icon } from '@/components/ui/Icon';
import { useQueryClient } from '@tanstack/react-query';

function formatSearchStatus(
  search: { postgres?: boolean; meilisearch?: boolean; fallback?: string } | string | null | undefined,
): string {
  if (!search) return '—';
  if (typeof search === 'string') return search;
  if (search.meilisearch) return 'meili';
  if (search.fallback) return search.fallback;
  if (search.postgres) return 'pg';
  return 'off';
}

function EgressIndicator() {
  const health = useHealthz();
  const data = health.data;

  const status = data?.status;
  const tone =
    status === 'ok' ? 'text-green' : status === undefined ? 'text-ink-4' : 'text-amber';
  const label =
    status === undefined
      ? health.isFetching
        ? 'checking…'
        : 'unreachable'
      : status === 'ok'
        ? 'api ok'
        : `api ${status}`;

  const dbLabel = data?.db === true ? 'ok' : data?.db === false ? 'down' : '—';
  const searchLabel = formatSearchStatus(data?.search);

  return (
    <div
      className="hidden items-center gap-2.5 rounded-md border border-line bg-canvas px-2.5 py-1 md:flex"
      title={`healthz: ${data ? JSON.stringify(data) : 'no response'} — Tor/circuit detail is documented in docs/05-anonymity.md`}
    >
      <span className="flex items-center gap-1.5 text-[12px]">
        <span
          className={
            'inline-block h-2 w-2 rounded-full ' +
            (status === 'ok' ? 'bg-green' : status === undefined ? 'bg-ink-4' : 'bg-amber')
          }
          aria-hidden="true"
        />
        <span className={tone}>{label}</span>
      </span>
      <span className="text-[12px] text-ink-4">db {dbLabel}</span>
      <span className="text-[12px] text-ink-4">search {searchLabel}</span>
      <span className="flex items-center gap-1 rounded border border-line px-1.5 py-0.5 text-[11px] text-ink-4">
        <Icon name="tor" size={11} />
        Tor not reported
      </span>
    </div>
  );
}

function CaseSwitcher() {
  const router = useRouter();
  const cases = useCases();
  const list = useCaseRows();
  const activeCaseId = useUiStore((s) => s.activeCaseId);
  const activeCaseRef = useUiStore((s) => s.activeCaseRef);
  const setActiveCase = useUiStore((s) => s.setActiveCase);
  const [open, setOpen] = React.useState(false);
  const ref = React.useRef<HTMLDivElement>(null);

  React.useEffect(() => {
    if (!open) return;
    function onDocClick(e: MouseEvent) {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false);
    }
    document.addEventListener('mousedown', onDocClick);
    return () => document.removeEventListener('mousedown', onDocClick);
  }, [open]);

  const active =
    list.find((c) => c.id === activeCaseId || (activeCaseRef && c.ref === activeCaseRef)) ?? null;

  return (
    <div className="relative" ref={ref}>
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        aria-haspopup="listbox"
        aria-expanded={open}
        className={`flex h-9 items-center gap-2 rounded-md border px-2.5 text-[13px] transition-colors ${
          active
            ? 'border-amber/60 bg-amber/10 text-ink-1 hover:border-amber'
            : 'border-line bg-canvas text-ink-2 hover:border-line-strong'
        }`}
      >
        <span
          className={`rounded px-1.5 py-0.5 font-mono text-[10px] font-semibold uppercase ${
            active ? 'bg-amber text-canvas' : 'bg-surface-2 text-ink-4'
          }`}
        >
          Case
        </span>
        {active ? (
          <>
            <span className="font-mono text-[12px] font-medium tabular-nums text-amber">
              {active.code ?? shortHash(active.id)}
            </span>
            <span className="hidden max-w-[180px] truncate text-ink-2 sm:inline">
              {active.title ?? 'Untitled'}
            </span>
          </>
        ) : (
          <span className="text-ink-4">none active</span>
        )}
        <Icon name="chevronDown" size={14} className="text-ink-4" />
      </button>

      {open ? (
        <div
          role="listbox"
          className="absolute left-0 top-10 z-40 max-h-[60vh] w-[340px] overflow-y-auto rounded-md border border-line bg-surface py-1 shadow-[0_2px_8px_rgba(0,0,0,0.4)]"
        >
          <div className="flex items-center justify-between px-3 py-1.5 text-[11px] font-medium text-ink-4">
            <span>Workspace cases ({list.length})</span>
            {active ? (
              <button
                type="button"
                onClick={() => {
                  setActiveCase(null, null);
                  setOpen(false);
                }}
                className="text-cyan hover:underline"
              >
                Clear
              </button>
            ) : null}
          </div>
          {list.map((c) => (
            <button
              key={c.id}
              type="button"
              role="option"
              aria-selected={c.id === activeCaseId}
              onClick={() => {
                const targetRef = c.ref ?? c.code ?? c.id;
                setActiveCase(c.id, targetRef);
                setOpen(false);
                router.push(`/cases/${encodeURIComponent(targetRef)}`);
              }}
              className={
                'flex w-full items-center gap-2 px-3 py-2 text-left text-[13px] hover:bg-surface-2 ' +
                (c.id === activeCaseId ? 'bg-amber/10' : '')
              }
            >
              <span className="w-[90px] shrink-0 font-mono text-[12px] tabular-nums text-ink-3">
                {c.code ?? shortHash(c.id)}
              </span>
              <span className="flex-1 truncate text-ink-2">{c.title ?? 'Untitled'}</span>
              <span className="font-mono text-[11px] text-ink-4">{c.status ?? '—'}</span>
            </button>
          ))}
          {list.length === 0 ? (
            <div className="px-3 py-3 text-[12px] text-ink-4">
              {cases.isLoading ? 'Loading cases…' : 'No cases yet.'}
            </div>
          ) : null}
          <div className="border-t border-line px-3 py-2">
            <Link
              href="/cases"
              onClick={() => setOpen(false)}
              className="text-[12px] text-cyan hover:underline"
            >
              All cases →
            </Link>
          </div>
        </div>
      ) : null}
    </div>
  );
}

function Notifications() {
  const notes = useNotifications();
  const [open, setOpen] = React.useState(false);
  const ref = React.useRef<HTMLDivElement>(null);

  React.useEffect(() => {
    if (!open) return;
    function onDocClick(e: MouseEvent) {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false);
    }
    document.addEventListener('mousedown', onDocClick);
    return () => document.removeEventListener('mousedown', onDocClick);
  }, [open]);

  return (
    <div className="relative" ref={ref}>
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        aria-haspopup="dialog"
        aria-expanded={open}
        aria-label={`Notifications (${notes.length})`}
        className="relative flex h-9 w-9 items-center justify-center rounded-md border border-line text-ink-3 hover:border-line-strong hover:text-ink-1"
      >
        <Icon name="bell" size={15} />
        {notes.length > 0 ? (
          <span className="absolute -right-1 -top-1 flex h-4 min-w-4 items-center justify-center rounded bg-amber px-1 font-mono text-[10px] font-semibold tabular-nums text-canvas">
            {notes.length}
          </span>
        ) : null}
      </button>

      {open ? (
        <div
          role="dialog"
          aria-label="Notifications"
          className="absolute right-0 top-10 z-40 w-[340px] rounded-md border border-line bg-surface shadow-[0_2px_8px_rgba(0,0,0,0.4)]"
        >
          <div className="border-b border-line px-3 py-2 text-[11px] font-medium text-ink-4">
            Derived from /v1/stats and /healthz
          </div>
          {notes.length === 0 ? (
            <p className="px-3 py-4 text-[13px] text-ink-3">
              Nothing needs attention: no pending approvals, backend healthy, no reported DLS claims.
            </p>
          ) : (
            <ul className="max-h-[50vh] overflow-y-auto">
              {notes.map((n, i) => (
                <li key={i} className="border-b border-line px-3 py-2.5 last:border-0">
                  <Link
                    href={n.href}
                    onClick={() => setOpen(false)}
                    className="flex items-start gap-2 text-[13px] text-ink-2 hover:text-cyan"
                  >
                    <span
                      className={
                        'mt-1.5 inline-block h-1.5 w-1.5 shrink-0 rounded-full ' +
                        (n.tone === 'red'
                          ? 'bg-red'
                          : n.tone === 'amber'
                            ? 'bg-amber'
                            : 'bg-cyan')
                      }
                      aria-hidden="true"
                    />
                    <span>{n.text}</span>
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </div>
      ) : null}
    </div>
  );
}

function Profile() {
  const me = useAuthMe();
  const logout = useLogout();
  const qc = useQueryClient();
  const router = useRouter();
  const [open, setOpen] = React.useState(false);
  const ref = React.useRef<HTMLDivElement>(null);

  React.useEffect(() => {
    if (!open) return;
    function onDocClick(e: MouseEvent) {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false);
    }
    document.addEventListener('mousedown', onDocClick);
    return () => document.removeEventListener('mousedown', onDocClick);
  }, [open]);

  const username = me.data?.username ?? me.data?.email ?? null;
  const initials = username ? username.slice(0, 2).toUpperCase() : '—';

  return (
    <div className="relative" ref={ref}>
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label="Profile"
        className="flex h-9 w-9 items-center justify-center rounded-md border border-line font-mono text-[12px] text-ink-2 hover:border-line-strong"
      >
        {initials}
      </button>

      {open ? (
        <div
          role="menu"
          className="absolute right-0 top-10 z-40 w-[260px] rounded-md border border-line bg-surface py-1 shadow-[0_2px_8px_rgba(0,0,0,0.4)]"
        >
          <div className="border-b border-line px-3 py-2.5">
            <div className="text-[13px] text-ink-1">{username ?? 'No session reported'}</div>
            <div className="text-[12px] text-ink-4">
              {me.data?.role ? titleCase(me.data.role) : 'Role not reported by API'}
            </div>
            {me.data?.workspace_id ? (
              <div className="mt-1 truncate font-mono text-[11px] text-ink-4">
                ws {shortHash(me.data.workspace_id)}
              </div>
            ) : null}
            {me.isPending ? (
              <div className="mt-1 text-[11px] text-ink-4">Checking session…</div>
            ) : null}
          </div>
          {username ? (
            <button
              type="button"
              role="menuitem"
              onClick={async () => {
                await logout.mutateAsync();
                qc.clear();
                setOpen(false);
                router.push('/login');
              }}
              className="w-full px-3 py-2 text-left text-[13px] text-ink-2 hover:bg-surface-2"
            >
              Sign out
            </button>
          ) : (
            <Link
              href="/login"
              role="menuitem"
              onClick={() => setOpen(false)}
              className="block w-full px-3 py-2 text-left text-[13px] text-cyan hover:bg-surface-2"
            >
              Sign in →
            </Link>
          )}
        </div>
      ) : null}
    </div>
  );
}

export default function Topbar() {
  const pathname = usePathname();
  const setPaletteOpen = useUiStore((s) => s.setPaletteOpen);
  const chord = useUiStore((s) => s.chord);
  const stats = useStatsSnapshot();
  const health = useHealthz();

  const degraded = health.data != null && health.data.status !== 'ok';

  return (
    <header
      className="sticky top-0 z-30 flex h-14 items-center gap-3 border-b border-line bg-surface px-4"
      aria-label="Global"
    >
      <div className="flex items-center gap-2 lg:hidden">
        <Link
          href="/"
          className="font-mono text-[14px] font-semibold tracking-wider text-ink-1"
          aria-label="Meridian home"
        >
          MERIDIAN
        </Link>
      </div>

      <CaseSwitcher />

      <button
        type="button"
        onClick={() => setPaletteOpen(true)}
        className="hidden h-9 flex-1 items-center gap-2 rounded-md border border-line bg-canvas px-3 text-left text-[13px] text-ink-4 hover:border-line-strong sm:flex sm:max-w-sm"
      >
        <Icon name="search" size={14} />
        <span className="flex-1">Search or jump…</span>
        <kbd className="rounded border border-line px-1.5 py-0.5 font-mono text-[11px]">⌘K</kbd>
      </button>

      <div className="ml-auto flex items-center gap-2">
        {degraded ? (
          <Link
            href="/"
            className="hidden items-center gap-1.5 rounded-md border border-amber/60 px-2 py-1 text-[12px] text-amber hover:bg-amber/10 sm:flex"
          >
            <Icon name="alert" size={13} />
            degraded
          </Link>
        ) : null}
        {(stats.approvals ?? 0) > 0 ? (
          <Link
            href="/approvals"
            className="hidden items-center gap-1.5 rounded-md border border-line px-2 py-1 text-[12px] text-ink-2 hover:border-line-strong md:flex"
          >
            <span className="font-mono tabular-nums text-amber">{stats.approvals}</span> to review
          </Link>
        ) : null}
        <EgressIndicator />
        <Notifications />
        <Profile />
      </div>

      {chord === 'g' ? (
        <span className="sr-only" role="status">
          Chord pending on {pathname}
        </span>
      ) : null}
    </header>
  );
}
