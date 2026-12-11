'use client';

import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { NAV_GROUPS } from '@/components/shell/nav';
import { badgesFromStats, useStatsSnapshot } from '@/lib/queries';
import { useUiStore } from '@/lib/store';

// Sidebar: fixed 248px solid surface with 1px right border, grouped into
// Investigation, Monitoring & Ops, and Governance. Live counters only render
// when the API reports a non-zero value.

function Badge({ value, title }: { value: number; title: string }) {
  if (value <= 0) return null;
  return (
    <span
      title={title}
      className="ml-auto min-w-5 rounded bg-amber px-1.5 text-center font-mono text-[10px] leading-4 text-canvas"
    >
      {value > 99 ? '99+' : value}
    </span>
  );
}

function DlsBadge({
  value,
  reported,
  lastVisit,
}: {
  value: number;
  reported: boolean;
  lastVisit: number | null;
}) {
  if (!reported || value <= 0) return null;
  const suffix = lastVisit ? '' : ' · first visit';
  return (
    <span
      title={`DLS claims in last 24h${suffix}`}
      className="ml-auto min-w-5 rounded bg-cyan px-1.5 text-center font-mono text-[10px] leading-4 text-canvas"
    >
      {value > 99 ? '99+' : value}
    </span>
  );
}

export function Sidebar() {
  const pathname = usePathname();
  const stats = useStatsSnapshot();
  const badges = badgesFromStats(stats);
  const lastVisitDls = useUiStore((s) => s.lastVisitDls);

  return (
    <nav
      aria-label="Primary"
      className="hidden w-[248px] shrink-0 flex-col border-r border-line bg-surface lg:flex"
    >
      <div className="flex h-14 items-center gap-2.5 border-b border-line px-4">
        <span aria-hidden className="inline-block h-2.5 w-2.5 rounded-sm bg-amber" />
        <span className="font-mono text-sm font-semibold tracking-wider text-ink">MERIDIAN</span>
      </div>

      <div className="flex-1 overflow-y-auto px-2 py-3 space-y-5">
        {NAV_GROUPS.map((group) => (
          <section key={group.label} aria-label={group.label}>
            <h2 className="px-2.5 pb-1.5 text-[11px] font-medium text-muted">
              {group.label}
            </h2>
            <ul className="space-y-0.5">
              {group.items.map((item) => {
                const active =
                  item.href === '/' ? pathname === '/' : pathname.startsWith(item.href);
                const IconComp = item.icon;
                return (
                  <li key={item.key}>
                    <Link
                      href={item.href}
                      aria-current={active ? 'page' : undefined}
                      className={`flex h-8 items-center gap-2.5 rounded-md px-2.5 text-[13px] transition-colors ${
                        active
                          ? 'bg-surface-3 text-amber font-medium'
                          : 'text-ink-dim hover:bg-surface-2 hover:text-ink'
                      }`}
                    >
                      <IconComp size={15} className={active ? 'text-amber' : 'text-muted'} />
                      <span className="truncate">{item.label}</span>
                      {item.key === 'approvals' ? (
                        <Badge value={badges.approvals} title="approvals pending" />
                      ) : null}
                      {item.key === 'runs' ? (
                        <Badge value={badges.runs} title="runs active" />
                      ) : null}
                      {item.key === 'dls' ? (
                        <DlsBadge
                          value={badges.dls}
                          reported={badges.dlsReported}
                          lastVisit={lastVisitDls}
                        />
                      ) : null}
                      {item.phase && !active ? (
                        <span
                          className="ml-auto font-mono text-[10px] text-muted"
                          title={`${item.label} ships in ${item.phase}`}
                        >
                          {item.phase.replace('Phase ', 'P')}
                        </span>
                      ) : null}
                    </Link>
                  </li>
                );
              })}
            </ul>
          </section>
        ))}
      </div>

      <div className="border-t border-line px-4 py-2.5 text-[11px] leading-relaxed text-muted">
        <p className="font-mono">console 0.1.0</p>
        <p>Phase 3 · operator console</p>
      </div>
    </nav>
  );
}

export default Sidebar;
