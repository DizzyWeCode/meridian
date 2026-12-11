// Severity dot: colour dot + always-visible word. The dot alone is never the
// signal — screen readers and colour-blind operators get the text label.

const TONES: Record<string, { dot: string; text: string }> = {
  critical: { dot: "bg-sev-critical", text: "text-sev-critical" },
  high: { dot: "bg-sev-high", text: "text-sev-high" },
  medium: { dot: "bg-sev-medium", text: "text-sev-medium" },
  low: { dot: "bg-sev-low", text: "text-sev-low" },
  info: { dot: "bg-cyan", text: "text-cyan" },
};

export interface SeverityDotProps {
  severity: string | null | undefined;
  /** Hide the word in dense tables where the column header already says it. */
  compact?: boolean;
  className?: string;
}

export function SeverityDot({ severity, compact = false, className = "" }: SeverityDotProps) {
  if (!severity) return <span className={`text-xs text-muted ${className}`}>—</span>;
  const key = String(severity).toLowerCase();
  const tone = TONES[key] ?? { dot: "bg-muted", text: "text-ink-dim" };
  const label = key.charAt(0).toUpperCase() + key.slice(1);
  return (
    <span className={`inline-flex items-center gap-1.5 text-xs ${tone.text} ${className}`}>
      <span className={`inline-block h-2 w-2 rounded-full ${tone.dot}`} aria-hidden />
      <span>{compact ? label.slice(0, 4) : label}</span>
    </span>
  );
}
