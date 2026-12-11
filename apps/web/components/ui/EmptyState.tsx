import type { ReactNode } from "react";

// Every empty state teaches: what is missing, why, which phase delivers it,
// and what to do now. Never fake data to fill a panel (docs/03 §0.7).

export interface EmptyStateProps {
  title: string;
  /** What exists today and what is coming — plain, honest language. */
  body: ReactNode;
  /** Phase that ships the real feature, e.g. "Phase 4 — Graph". */
  phase?: string;
  /** Optional next action (a real button/link, not decoration). */
  action?: ReactNode;
  /** Optional keyboard hint, e.g. "⌘K to search". */
  hint?: string;
  tone?: "neutral" | "info";
}

export function EmptyState({ title, body, phase, action, hint, tone = "neutral" }: EmptyStateProps) {
  return (
    <div
      className={`flex min-h-40 flex-col items-center justify-center gap-3 rounded-lg border border-dashed px-6 py-10 text-center ${
        tone === "info" ? "border-cyan-dim/50 bg-surface" : "border-line bg-surface/60"
      }`}
      role="status"
    >
      <div className="max-w-lg">
        <p className="text-sm font-semibold text-ink">{title}</p>
        <div className="mt-1.5 text-sm leading-relaxed text-muted">{body}</div>
        {phase ? (
          <p className="mt-2 text-xs font-medium uppercase tracking-wide text-cyan">{phase}</p>
        ) : null}
      </div>
      {action}
      {hint ? <p className="font-mono text-xs text-muted">{hint}</p> : null}
    </div>
  );
}
