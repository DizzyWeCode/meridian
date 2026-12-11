import Link from 'next/link';
import { EmptyState } from '@/components/ui/EmptyState';

export default function ReportsPage() {
  return (
    <div className="space-y-6">
      <header>
        <h1 className="text-[20px] font-semibold text-ink-1">Reports</h1>
        <p className="mt-1 text-[13px] text-ink-3">
          Structured intelligence dossiers with enforced confidence lexicon and BagIt export.
        </p>
      </header>

      <EmptyState
        title="Report builder is not active yet"
        body="No sample reports are fabricated. Template-driven drafting, provenance-linked methodology, and Typst/DOCX/BagIt exports will appear here."
        phase="Phase 7 — Reports"
        action={
          <Link
            href="/cases"
            className="rounded-md border border-line-strong bg-surface-2 px-3 py-1.5 text-xs font-medium text-cyan hover:border-cyan"
          >
            Open Cases
          </Link>
        }
      />
    </div>
  );
}
