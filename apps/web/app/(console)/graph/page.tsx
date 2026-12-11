import Link from 'next/link';
import { EmptyState } from '@/components/ui/EmptyState';

export default function GraphPage() {
  return (
    <div className="space-y-6">
      <header>
        <h1 className="text-[20px] font-semibold text-ink-1">Link Graph</h1>
        <p className="mt-1 text-[13px] text-ink-3">
          Workspace entity and relationship graph (Cytoscape.js + bitemporal filters).
        </p>
      </header>

      <EmptyState
        title="Link graph canvas is not active yet"
        body="No fake nodes or sample graphs are rendered. Once the graph query and Cytoscape layout engine land, entity neighborhoods and shortest-path analysis will appear here."
        phase="Phase 4 — Link Graph"
        action={
          <Link
            href="/search"
            className="rounded-md border border-line-strong bg-surface-2 px-3 py-1.5 text-xs font-medium text-cyan hover:border-cyan"
          >
            Search entities
          </Link>
        }
        hint="g then s to open Search"
      />
    </div>
  );
}
