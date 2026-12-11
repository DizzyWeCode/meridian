import type { Taint } from "@/lib/types";
import { IconShieldBreach } from "@/components/ui/Icon";

// Taint badge: A / B / C with text + shape + colour. C (breach content) always
// carries the word "breach", a shield icon, and a red border — colour is never
// the only signal (docs/03 §0.3, docs/01 taint grades).

const STYLES: Record<string, { label: string; className: string; title: string }> = {
  A: {
    label: "A",
    className: "border-taint-a/50 text-taint-a bg-[#0f1d24]",
    title: "Taint A — public aggregate data",
  },
  B: {
    label: "B",
    className: "border-taint-b/50 text-taint-b bg-[#211a0f]",
    title: "Taint B — isolated sensitive metadata",
  },
  C: {
    label: "C",
    className: "border-taint-c bg-[#241215] text-[#fca5a5]",
    title: "Taint C — breach content (credentials / PII dumps)",
  },
};

/** Left-accent + subtle tint on #0b0d10 for C-tainted table rows (docs/03 §0.3). */
export function taintRowClass(taint: string | null | undefined): string {
  if (!taint) return "";
  return String(taint).toUpperCase() === "C"
    ? "border-l-[3px] border-l-taint-c bg-[#1a1013]"
    : "";
}

export interface TaintBadgeProps {
  taint: Taint | string | null | undefined;
  /** Show the word next to the letter (always on for C). */
  showWord?: boolean;
  size?: "sm" | "md";
  className?: string;
}

export function TaintBadge({ taint, showWord = false, size = "md", className = "" }: TaintBadgeProps) {
  if (!taint) {
    return (
      <span
        className={`inline-flex items-center gap-1 rounded border border-line px-1.5 py-0.5 text-xs text-muted ${className}`}
        title="No taint recorded"
      >
        —
      </span>
    );
  }
  const key = String(taint).toUpperCase();
  const style = STYLES[key] ?? {
    label: key,
    className: "border-line-strong text-ink-dim bg-surface-3",
    title: `Taint ${key}`,
  };
  const isBreach = key === "C";
  const showBreachWord = isBreach || showWord;

  return (
    <span
      className={`inline-flex items-center gap-1 rounded border px-1.5 py-0.5 font-medium ${size === "sm" ? "text-[11px]" : "text-xs"} ${style.className} ${className}`}
      title={style.title}
    >
      {isBreach ? <IconShieldBreach size={11} /> : null}
      <span className="font-mono">{style.label}</span>
      {showBreachWord ? (
        <span className="uppercase tracking-wide">
          {isBreach ? "· BREACH CONTENT" : "· TAINT"}
        </span>
      ) : null}
    </span>
  );
}
