import Link from 'next/link';
import { EmptyState } from '@/components/ui/EmptyState';

export default function RunsPage() {
  return (
    <div className="space-y-6">
      <header>
        <h1 className="text-[20px] font-semibold text-ink-1">Runs</h1>
        <p className="mt-1 text-[13px] text-ink-3">
          Play execution DAGs, per-step status, durations, and redacted logs.
        </p>
      </header>

      <EmptyState
        title="Play runner is not active yet"
        body="No synthetic run history is displayed. Step DAGs, live SSE status, and retry controls will appear here when the play orchestrator lands."
        phase="Phase 6 — Runs & Plays"
        action={
          <Link
            href="/tools"
            className="rounded-md border border-line-strong bg-surface-2 px-3 py-1.5 text-xs font-medium text-cyan hover:border-cyan"
          >
            Inspect adapters
          </Link>
        }
      />
    </div>
  );
}
