"use client";

import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { ConfidenceBar } from "@/components/ui/ConfidenceBar";
import { CopyButton } from "@/components/ui/CopyButton";
import { ExternalLink } from "@/components/ui/ExternalLink";
import { TaintBadge } from "@/components/ui/TaintBadge";
import { IconChevronRight } from "@/components/ui/Icon";
import { fmtDate, fmtJson, shortHash } from "@/lib/format";
import type { ObservationRow } from "@/lib/types";

// ProvenancePopover — "provenance is always one click away" (docs/03 §0.2).
// Shows source URI, hash, timestamps, legal basis, taint, confidence, and an
// "open evidence" jump. Renders in a portal with fixed positioning so dense
// scrolling tables never clip it. Escape / click-outside close it.

export interface ProvenancePopoverProps {
  observation: ObservationRow;
  /** Compact trigger label (default "prov"). */
  triggerLabel?: string;
}

interface Position {
  left: number;
  top: number;
}

export function ProvenancePopover({ observation, triggerLabel = "prov" }: ProvenancePopoverProps) {
  const [open, setOpen] = useState(false);
  const [position, setPosition] = useState<Position | null>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const panelRef = useRef<HTMLDivElement>(null);

  useLayoutEffect(() => {
    if (!open) return;
    const trigger = triggerRef.current;
    if (!trigger) return;
    const rect = trigger.getBoundingClientRect();
    const width = 340;
    const left = Math.min(Math.max(8, rect.left), window.innerWidth - width - 8);
    const estimatedHeight = 330;
    const flip = rect.bottom + estimatedHeight + 8 > window.innerHeight;
    const top = flip ? Math.max(8, rect.top - estimatedHeight - 6) : rect.bottom + 6;
    setPosition({ left, top });
  }, [open]);

  useEffect(() => {
    if (!open) return;
    function onKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") {
        event.stopPropagation();
        setOpen(false);
        triggerRef.current?.focus();
      }
    }
    function onPointerDown(event: MouseEvent) {
      const target = event.target as Node;
      if (panelRef.current?.contains(target)) return;
      if (triggerRef.current?.contains(target)) return;
      setOpen(false);
    }
    document.addEventListener("keydown", onKeyDown, true);
    document.addEventListener("mousedown", onPointerDown);
    return () => {
      document.removeEventListener("keydown", onKeyDown, true);
      document.removeEventListener("mousedown", onPointerDown);
    };
  }, [open]);

  const sourceUri = typeof observation.source_uri === "string" ? observation.source_uri : null;
  const caseRef =
    typeof observation.case_ref === "string"
      ? observation.case_ref
      : typeof observation.case_code === "string"
        ? observation.case_code
        : null;
  const evidenceHref = observation.source_hash
    ? `/evidence?hash=${encodeURIComponent(observation.source_hash)}`
    : "/evidence";

  return (
    <>
      <button
        ref={triggerRef}
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-expanded={open}
        aria-haspopup="dialog"
        title={`Provenance of observation ${shortHash(observation.id)}`}
        className={`inline-flex items-center gap-0.5 rounded border px-1.5 py-0.5 text-[11px] transition-colors ${
          open
            ? "border-cyan/60 bg-cyan/10 text-cyan"
            : "border-line text-muted hover:border-line-strong hover:text-ink-dim"
        }`}
      >
        <span className="font-mono">{observation.adapter ?? "obs"}</span>
        <IconChevronRight size={10} />
        <span className="uppercase">{triggerLabel}</span>
      </button>

      {open && position
        ? createPortal(
            <div
              ref={panelRef}
              role="dialog"
              aria-label="Observation provenance"
              style={{ left: position.left, top: position.top, width: 340 }}
              className="fixed z-[60] rounded-md border border-line-strong bg-surface-2 p-3 shadow-[0_2px_8px_rgba(0,0,0,0.35)]"
            >
              <div className="flex items-center justify-between gap-2">
                <p className="text-xs font-semibold uppercase tracking-wide text-muted">
                  provenance
                </p>
                <button
                  type="button"
                  onClick={() => {
                    setOpen(false);
                    triggerRef.current?.focus();
                  }}
                  className="rounded border border-line px-1 text-xs text-muted hover:text-ink"
                  aria-label="Close provenance"
                >
                  ×
                </button>
              </div>

              <dl className="mt-2 space-y-2 text-xs">
                <Row label="adapter">
                  <span className="font-mono text-ink">
                    {observation.adapter ?? "—"}
                    {observation.adapter_version ? ` v${observation.adapter_version}` : ""}
                  </span>
                </Row>
                <Row label="source hash">
                  {observation.source_hash ? (
                    <span className="flex items-center gap-1.5">
                      <span className="font-mono text-ink" title={observation.source_hash}>
                        {shortHash(observation.source_hash, 12, 8)}
                      </span>
                      <CopyButton value={observation.source_hash} label="copy" />
                    </span>
                  ) : (
                    <span className="text-muted">—</span>
                  )}
                </Row>
                <Row label="source">
                  {sourceUri ? (
                    <ExternalLink url={sourceUri} mode="host" />
                  ) : (
                    <span className="text-muted">no source URI recorded</span>
                  )}
                </Row>
                <Row label="observed">{fmtDate(observation.observed_at)}</Row>
                <Row label="ingested">{fmtDate(observation.ingested_at)}</Row>
                <Row label="legal basis">
                  {observation.legal_basis ? (
                    <span className="text-ink">{observation.legal_basis}</span>
                  ) : (
                    <span className="text-muted">—</span>
                  )}
                </Row>
                <Row label="auth ref">
                  {observation.auth_reference ? (
                    <span className="font-mono text-ink">{observation.auth_reference}</span>
                  ) : (
                    <span className="text-muted">—</span>
                  )}
                </Row>
                <Row label="taint">
                  <TaintBadge taint={observation.taint} showWord />
                </Row>
                <Row label="confidence">
                  <ConfidenceBar value={observation.confidence} />
                </Row>
                {observation.payload ? (
                  <Row label="payload">
                    <details>
                      <summary className="cursor-pointer text-cyan">view JSON</summary>
                      <pre className="mt-1 max-h-40 overflow-auto rounded bg-canvas p-2 text-[11px] leading-relaxed text-ink-dim">
                        {fmtJson(observation.payload)}
                      </pre>
                    </details>
                  </Row>
                ) : null}
              </dl>

              <div className="mt-3 flex items-center justify-between gap-2 border-t border-line pt-2">
                <a
                  href={evidenceHref}
                  className="inline-flex items-center gap-1 text-xs text-cyan hover:underline"
                >
                  open evidence
                  <IconChevronRight size={10} />
                </a>
                <span className="text-[11px] text-muted">
                  {caseRef ? `case ${caseRef}` : "unbound observation"}
                </span>
              </div>
            </div>,
            document.body,
          )
        : null}
    </>
  );
}

function Row({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex items-start justify-between gap-3">
      <dt className="shrink-0 text-muted">{label}</dt>
      <dd className="text-right text-ink-dim">{children}</dd>
    </div>
  );
}
