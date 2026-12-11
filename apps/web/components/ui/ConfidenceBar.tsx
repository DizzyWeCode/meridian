import { confidenceRatio, fmtConfidence } from "@/lib/format";

// Confidence bar: neutral/monochrome track + lexicon label
// (confirmed / probable / possible / unconfirmed / lead) + numeric value.
// Never overloaded with red/amber/green (those are reserved for health/severity).

export function confidenceLexicon(value: number | null | undefined): string {
  if (value === null || value === undefined) return "—";
  const r = confidenceRatio(value);
  if (r >= 0.85) return "confirmed";
  if (r >= 0.65) return "probable";
  if (r >= 0.4) return "possible";
  if (r >= 0.2) return "unconfirmed";
  return "lead";
}

export interface ConfidenceBarProps {
  value: number | null | undefined;
  showLexicon?: boolean;
  className?: string;
}

export function ConfidenceBar({
  value,
  showLexicon = true,
  className = "",
}: ConfidenceBarProps) {
  if (value === null || value === undefined) {
    return <span className={`text-xs text-muted ${className}`}>—</span>;
  }
  const ratio = confidenceRatio(value);
  const lexicon = confidenceLexicon(value);
  const tone =
    ratio >= 0.7 ? "bg-ink" : ratio >= 0.4 ? "bg-ink-dim" : "bg-muted";
  return (
    <span
      className={`inline-flex items-center gap-2 ${className}`}
      title={`confidence ${lexicon} (${fmtConfidence(value)})`}
    >
      <span
        className="h-1 w-14 overflow-hidden rounded-sm bg-surface-3"
        role="img"
        aria-label={`confidence ${lexicon} ${fmtConfidence(value)}`}
      >
        <span
          className={`block h-full ${tone}`}
          style={{ width: `${Math.round(ratio * 100)}%` }}
        />
      </span>
      {showLexicon ? (
        <span className="text-xs text-ink-3">{lexicon}</span>
      ) : null}
      <span className="font-mono text-xs text-ink-dim">{fmtConfidence(value)}</span>
    </span>
  );
}
