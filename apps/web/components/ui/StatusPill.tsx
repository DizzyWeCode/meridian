import { titleCase } from "@/lib/format";

// Status pill for case status / approval status / generic lifecycle states.
// Colour encodes status but the word is always present — never colour alone.

const TONES: Record<string, string> = {
  intake: "border-line-strong text-ink-dim bg-surface-3",
  active: "border-cyan/50 text-cyan bg-cyan/10",
  review: "border-warn/50 text-warn bg-warn/10",
  closed: "border-line text-muted bg-surface-2",
  approved: "border-ok/50 text-ok bg-ok/10",
  pending: "border-warn/50 text-warn bg-warn/10",
  denied: "border-bad/50 text-bad bg-bad/10",
  open: "border-cyan/50 text-cyan bg-cyan/10",
  done: "border-ok/50 text-ok bg-ok/10",
  failed: "border-bad/50 text-bad bg-bad/10",
};

export interface StatusPillProps {
  value: string | null | undefined;
  className?: string;
}

export function StatusPill({ value, className = "" }: StatusPillProps) {
  if (!value) {
    return (
      <span className={`inline-flex items-center rounded border border-line px-1.5 py-0.5 text-xs text-muted ${className}`}>
        —
      </span>
    );
  }
  const key = String(value).toLowerCase();
  const tone = TONES[key] ?? "border-line-strong text-ink-dim bg-surface-3";
  return (
    <span
      className={`inline-flex items-center rounded border px-1.5 py-0.5 text-xs font-medium ${tone} ${className}`}
    >
      {titleCase(value)}
    </span>
  );
}
