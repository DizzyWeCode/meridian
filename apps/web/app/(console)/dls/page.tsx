import Link from 'next/link';
import { EmptyState } from '@/components/ui/EmptyState';

export default function DlsWatchPage() {
  return (
    <div className="space-y-6">
      <header>
        <h1 className="text-[20px] font-semibold text-ink-1">DLS Watch</h1>
        <p className="mt-1 text-[13px] text-ink-3">
          Data leak site monitoring: monitored groups, victim claims, and watch rules.
        </p>
      </header>

      <EmptyState
        title="No DLS claims or monitored groups yet"
        body="No placeholder claims or synthetic threat charts are shown. Run the Tor-isolated dls_watch adapter once Phase 5 lands to populate monitored groups and victim claim metadata."
        phase="Phase 5 — DLS Watch"
        action={
          <Link
            href="/tools"
            className="rounded-md border border-line-strong bg-surface-2 px-3 py-1.5 text-xs font-medium text-cyan hover:border-cyan"
          >
            View tool registry
          </Link>
        }
        hint="g then t to inspect Tools"
      />
    </div>
  );
}
