import Link from "next/link";

// Entity chip: a compact, monospace reference to an entity that deep-links to
// its Entity 360 page. Values containing slashes are URL-encoded segment-wise.

export function entityHref(kind: string, value: string): string {
  const encodedKind = encodeURIComponent(kind);
  const encodedValue = value.split("/").map(encodeURIComponent).join("/");
  return `/entities/${encodedKind}/${encodedValue}`;
}

export interface EntityChipProps {
  kind: string;
  value: string;
  role?: string | null;
  confidence?: number | null;
  className?: string;
}

export function EntityChip({ kind, value, role, confidence, className = "" }: EntityChipProps) {
  return (
    <span
      className={`inline-flex max-w-full items-baseline gap-1.5 rounded border border-line bg-surface-2 px-1.5 py-0.5 text-xs ${className}`}
      title={`${kind}: ${value}${role ? ` · role ${role}` : ""}`}
    >
      <span className="shrink-0 uppercase tracking-wide text-muted">{kind}</span>
      <Link
        href={entityHref(kind, value)}
        className="truncate font-mono text-cyan hover:underline"
      >
        {value}
      </Link>
      {role ? <span className="shrink-0 text-muted">· {role}</span> : null}
    </span>
  );
}
