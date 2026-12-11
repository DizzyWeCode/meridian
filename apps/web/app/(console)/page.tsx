'use client';

/**
 * Dashboard (docs/03 §1): answers "what needs me now?" using real data from
 * `/v1/stats`, `/v1/audit`, and `/healthz`. Never fabricates numbers or charts.
 */

import Link from 'next/link';
import { useAuditEntries, useHealthz, useStats, useStatsSnapshot } from '@/lib/queries';
import { fmtBytes, fmtDate, fmtRelative, shortHash, titleCase } from '@/lib/format';
import Sparkline, { bucketAuditByDay } from '@/components/dashboard/Sparkline';
import { EmptyState } from '@/components/ui/EmptyState';
import { Icon } from '@/components/ui/Icon';

interface Kpi {
  label: string;
  value: string;
  href: string;
  hint: string;
}

function KpiCard({ kpi }: { kpi: Kpi }) {
  return (
    <Link
      href={kpi.href}
      className="rounded-md border border-line bg-surface p-4 transition-colors hover:border-line-strong"
    >
      <div className="flex items-center justify-between">
        <span className="text-[12px] font-medium text-ink-4">{kpi.label}</span>
        <Icon name="chevronRight" size={14} className="text-ink-4" />
      </div>
      <div className="mt-2 font-mono text-[26px] font-semibold tabular-nums leading-none text-ink-1">
        {kpi.value}
      </div>
      <div className="mt-2 text-[12px] text-ink-4">{kpi.hint}</div>
    </Link>
  );
}

function formatSearchHealth(
  search: { postgres?: boolean; meilisearch?: boolean; fallback?: string } | string | null | undefined,
): string {
  if (!search) return '—';
  if (typeof search === 'string') return search;
  const parts: string[] = [];
  if (search.meilisearch) parts.push('meili');
  if (search.postgres) parts.push('pg');
  if (search.fallback) parts.push(`fallback:${search.fallback}`);
  return parts.length > 0 ? parts.join('+') : 'off';
}

export default function DashboardPage() {
  const statsQuery = useStats();
  const stats = useStatsSnapshot();
  const health = useHealthz();
  const audit = useAuditEntries({ limit: 200 });

  const healthData = health.data;
  const degraded = healthData != null && healthData.status !== 'ok';

  const auditRows = audit.entries;
  const spark = bucketAuditByDay(auditRows.map((row) => ({ created_at: row.at ?? row.created_at })));

  const pending = stats.approvals ?? 0;
  const dlsClaims = stats.claims24h ?? 0;

  const alerts: Array<{ tone: 'red' | 'amber' | 'cyan'; text: string; href: string }> = [];
  if (degraded) {
    alerts.push({
      tone: 'amber',
      text: `Backend degraded (status: ${healthData?.status ?? 'unknown'})${
        healthData?.startup_error ? ` — ${healthData.startup_error}` : ''
      }`,
      href: '/',
    });
  }
  if (health.isError) {
    alerts.push({
      tone: 'red',
      text: 'Cannot reach the backend at /backend/healthz — start the API on 127.0.0.1:8080.',
      href: '/',
    });
  }
  if (pending > 0) {
    alerts.push({
      tone: 'amber',
      text: `${pending} approval${pending === 1 ? '' : 's'} waiting for review`,
      href: '/approvals',
    });
  }
  if (dlsClaims > 0) {
    alerts.push({
      tone: 'cyan',
      text: `${dlsClaims} DLS claim${dlsClaims === 1 ? '' : 's'} in the last 24h`,
      href: '/dls',
    });
  }
  if (statsQuery.isError) {
    alerts.push({
      tone: 'amber',
      text: 'GET /v1/stats is not answering — KPIs below cannot be filled in yet.',
      href: '/',
    });
  }

  const kpis: Kpi[] = [
    {
      label: 'Cases',
      value: typeof stats.cases === 'number' ? stats.cases.toLocaleString() : '—',
      href: '/cases',
      hint: 'open or closed investigations',
    },
    {
      label: 'Entities',
      value: typeof stats.entities === 'number' ? stats.entities.toLocaleString() : '—',
      href: '/search',
      hint: 'distinct subjects on record',
    },
    {
      label: 'Observations',
      value: typeof stats.observations === 'number' ? stats.observations.toLocaleString() : '—',
      href: '/search',
      hint: 'recorded facts across adapters',
    },
    {
      label: 'Evidence',
      value:
        typeof stats.evidence === 'number'
          ? stats.evidenceBytes !== null
            ? `${stats.evidence.toLocaleString()} (${fmtBytes(stats.evidenceBytes)})`
            : stats.evidence.toLocaleString()
          : '—',
      href: '/evidence',
      hint: 'items under custody',
    },
    {
      label: 'Pending approvals',
      value: typeof stats.approvals === 'number' ? stats.approvals.toLocaleString() : '—',
      href: '/approvals',
      hint: 'policy-gated actions',
    },
  ];

  const recent = auditRows.slice(0, 8);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-[20px] font-semibold text-ink-1">Dashboard</h1>
          <p className="mt-1 text-[13px] text-ink-3">
            Workspace overview from <code className="font-mono text-cyan">/v1/stats</code>,{' '}
            <code className="font-mono text-cyan">/v1/audit</code>, and{' '}
            <code className="font-mono text-cyan">/healthz</code>.
          </p>
        </div>
        <div className="font-mono text-[12px] text-ink-4">
          {healthData?.workspace_id ? (
            <>workspace {shortHash(healthData.workspace_id)}</>
          ) : (
            <>workspace id not reported</>
          )}
        </div>
      </div>

      {degraded || health.isError ? (
        <div
          role="alert"
          className="flex items-start gap-3 rounded-md border border-amber/60 bg-amber/10 px-4 py-3"
        >
          <Icon name="alert" size={16} className="mt-0.5 shrink-0 text-amber" />
          <div className="text-[13px]">
            <div className="font-medium text-amber">Backend degraded</div>
            <div className="mt-0.5 text-ink-2">
              {health.isError
                ? 'healthz did not answer — the console keeps rendering, but every number below may be stale or missing.'
                : `healthz reports status “${healthData?.status}”. ${healthData?.startup_error ?? ''}`.trim()}
            </div>
            <div className="mt-1 font-mono text-[12px] text-ink-4">
              db {healthData?.db === true ? 'ok' : healthData?.db === false ? 'down' : '—'} · search{' '}
              {formatSearchHealth(healthData?.search)} · counts{' '}
              {healthData?.counts ? JSON.stringify(healthData.counts) : '—'}
            </div>
          </div>
        </div>
      ) : null}

      <section aria-label="Key metrics" className="grid grid-cols-2 gap-3 lg:grid-cols-5">
        {kpis.map((kpi) => (
          <KpiCard key={kpi.label} kpi={kpi} />
        ))}
      </section>

      {statsQuery.isError ? (
        <EmptyState
          title="Stats endpoint not available"
          body="GET /v1/stats did not answer, so the summary counts show “—”. Click-through destinations remain active."
          action={
            <button
              type="button"
              onClick={() => void statsQuery.refetch()}
              className="rounded-md border border-line-strong bg-surface-2 px-3 py-1.5 text-xs font-medium text-ink hover:border-amber"
            >
              Retry
            </button>
          }
        />
      ) : null}

      <div className="grid gap-4 lg:grid-cols-3">
        <section
          aria-labelledby="threat-pulse-heading"
          className="rounded-md border border-line bg-surface p-4 lg:col-span-2"
        >
          <div className="mb-3 flex items-baseline justify-between gap-3">
            <h2 id="threat-pulse-heading" className="text-[14px] font-semibold text-ink-1">
              Threat pulse — DLS claims
            </h2>
            <span className="font-mono text-[11px] text-ink-4">last 24h: {stats.claims24h ?? '—'}</span>
          </div>
          {dlsClaims === 0 ? (
            <EmptyState
              title="No DLS claims recorded yet"
              body="Threat pulse renders only when real data leak site claims exist in the workspace."
              phase="Phase 5 — DLS Watch"
              action={
                <Link
                  href="/dls"
                  className="rounded-md border border-line-strong bg-surface-2 px-3 py-1.5 text-xs font-medium text-cyan hover:border-cyan"
                >
                  Open DLS Watch
                </Link>
              }
            />
          ) : (
            <div className="rounded-md border border-line bg-canvas p-4 text-[13px] text-ink-2">
              {dlsClaims} claim{dlsClaims === 1 ? '' : 's'} reported in the last 24 hours.{' '}
              <Link href="/dls" className="text-cyan hover:underline">
                Inspect in DLS Watch →
              </Link>
            </div>
          )}
        </section>

        <section aria-labelledby="alerts-heading" className="rounded-md border border-line bg-surface p-4">
          <h2 id="alerts-heading" className="mb-3 text-[14px] font-semibold text-ink-1">
            Alerts
          </h2>
          {alerts.length === 0 ? (
            <p className="text-[13px] text-ink-3">
              Nothing needs attention: backend healthy, no pending approvals, no reported DLS claims.
            </p>
          ) : (
            <ul className="space-y-2">
              {alerts.map((a, i) => (
                <li key={i}>
                  <Link
                    href={a.href}
                    className="flex items-start gap-2 rounded-md border border-line px-3 py-2 text-[13px] text-ink-2 hover:border-line-strong"
                  >
                    <span
                      className={
                        'mt-1.5 inline-block h-1.5 w-1.5 shrink-0 rounded-full ' +
                        (a.tone === 'red'
                          ? 'bg-red'
                          : a.tone === 'amber'
                            ? 'bg-amber'
                            : 'bg-cyan')
                      }
                      aria-hidden="true"
                    />
                    <span>{a.text}</span>
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>

      <section
        aria-labelledby="activity-heading"
        className="rounded-md border border-line bg-surface p-4"
      >
        <div className="mb-3 flex items-baseline justify-between gap-3">
          <h2 id="activity-heading" className="text-[14px] font-semibold text-ink-1">
            Audit activity — last 7 days
          </h2>
          <span className="text-[11px] font-medium text-ink-4">events / day</span>
        </div>
        {audit.isPending ? (
          <div className="flex h-[180px] items-center justify-center text-[13px] text-ink-4">
            Loading audit log…
          </div>
        ) : (
          <Sparkline data={spark} />
        )}
        <p className="mt-2 text-[11px] text-ink-4">
          Bucketed from the most recent {auditRows.length} audit entries.
        </p>
      </section>

      <section aria-labelledby="recent-heading" className="rounded-md border border-line bg-surface">
        <div className="flex items-center justify-between border-b border-line px-4 py-3">
          <h2 id="recent-heading" className="text-[14px] font-semibold text-ink-1">
            Recent activity
          </h2>
          <Link href="/audit" className="text-[12px] text-cyan hover:underline">
            Full audit log →
          </Link>
        </div>
        {audit.isPending ? (
          <div className="px-4 py-6 text-[13px] text-ink-4">Loading…</div>
        ) : recent.length === 0 ? (
          <div className="px-4 py-6 text-[13px] text-ink-3">
            No audit entries yet. Actions recorded by the backend (case creation, observation
            writes, evidence registration) will appear here.
          </div>
        ) : (
          <ul className="divide-y divide-line">
            {recent.map((row, i) => (
              <li key={row.entry_hash ?? row.id ?? i} className="flex items-center gap-3 px-4 py-2.5">
                <span className="w-[140px] shrink-0 font-mono text-[12px] tabular-nums text-ink-4">
                  {fmtRelative(row.at ?? row.created_at)}
                </span>
                <span className="w-[140px] shrink-0 truncate text-[13px] text-cyan">
                  {titleCase(row.action ?? 'unknown')}
                </span>
                <span className="w-[120px] shrink-0 truncate text-[13px] text-ink-2">
                  {row.actor_label ?? row.actor ?? '—'}
                </span>
                <span className="flex-1 truncate font-mono text-[12px] text-ink-3">
                  {row.resource_type ?? row.entity_type
                    ? `${row.resource_type ?? row.entity_type} ${shortHash(
                        row.resource_id ?? row.entity_id ?? '',
                      )}`
                    : '—'}
                </span>
                {row.entry_hash ? (
                  <span
                    className="hidden font-mono text-[11px] text-ink-4 sm:block"
                    title={`entry_hash ${row.entry_hash}`}
                  >
                    {row.entry_hash.slice(0, 10)}…
                  </span>
                ) : null}
              </li>
            ))}
          </ul>
        )}
      </section>

      <p className="text-[11px] text-ink-4">
        Dashboard never fabricates numbers: missing fields render as “—”.{' '}
        {statsQuery.data ? <>Last stats read {fmtDate(new Date().toISOString())}.</> : null}
      </p>
    </div>
  );
}
