'use client';

/**
 * Add-observation side sheet — manual capture against POST /v1/observations.
 *
 * The adapter identity is fixed: this sheet is a manual console adapter, so the
 * envelope is hashed exactly the way the server verifies it (sha256 of the
 * canonical JSON of the payload object — see packages/adapters/base.py
 * canonical_json / stable_hash). The hash is computed client-side with WebCrypto
 * over the parsed payload, so a user-supplied JSON body is de-duplicated by the
 * same rule the ingest pipeline uses.
 *
 * What the sheet does NOT do: invent content. The payload is the analyst's own
 * JSON; taint defaults to A (verified) and never auto-upgrades; the case binding
 * is optional and never silently attaches to another case.
 */

import { useMemo, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { SideSheet } from '@/components/ui/SideSheet';
import { TaintBadge } from '@/components/ui/TaintBadge';
import { CopyButton } from '@/components/ui/CopyButton';
import { useIngestObservation } from '@/lib/queries';
import { canonicalJson, sha256Json } from '@/lib/hash';
import { ApiError } from '@/lib/api';
import { MAX_PAYLOAD_BYTES, type Taint } from '@/lib/types';

const TAINTS: { value: Taint; label: string; hint: string }[] = [
  { value: 'A', label: 'A · Verified', hint: 'confirmed source' },
  { value: 'B', label: 'B · Unverified', hint: 'plausible, unconfirmed' },
  { value: 'C', label: 'C · Breach content', hint: 'adversary-controlled material' },
];

type Props = {
  open: boolean;
  onClose: () => void;
  /** Optional pre-bound case id; the analyst can override or clear it. */
  caseId?: string;
  caseRef?: string;
};

type SaveError = { message: string; detail?: string; status?: number };

export function AddObservationSheet({ open, onClose, caseId, caseRef }: Props) {
  const qc = useQueryClient();
  const ingest = useIngestObservation();

  const [payloadText, setPayloadText] = useState('');
  const [taint, setTaint] = useState<Taint>('A');
  const [legalBasis, setLegalBasis] = useState('');
  const [sourceUri, setSourceUri] = useState('');
  const [bindCase, setBindCase] = useState(Boolean(caseId));
  const [error, setError] = useState<SaveError | null>(null);
  const [saved, setSaved] = useState<{ count: number; deduplicated: number; hash: string } | null>(null);

  const reset = () => {
    setPayloadText('');
    setTaint('A');
    setLegalBasis('');
    setSourceUri('');
    setBindCase(Boolean(caseId));
    setError(null);
    setSaved(null);
    ingest.reset();
  };

  const close = () => {
    reset();
    onClose();
  };

  /** Parse + validate the payload; returns a typed reason on failure. */
  const parsePayload = (): { payload: Record<string, unknown> } | { invalid: string } => {
    const text = payloadText.trim();
    if (!text) return { invalid: 'Paste a JSON object — the observation payload.' };
    let parsed: unknown;
    try {
      parsed = JSON.parse(text);
    } catch (e) {
      return { invalid: `Invalid JSON: ${e instanceof Error ? e.message : 'parse failed'}.` };
    }
    if (parsed === null || typeof parsed !== 'object' || Array.isArray(parsed)) {
      return { invalid: 'Payload must be a JSON object (the server rejects arrays and scalars).' };
    }
    const canonical = canonicalJson(parsed as Record<string, unknown>);
    const bytes = new TextEncoder().encode(canonical).length;
    if (bytes > MAX_PAYLOAD_BYTES) {
      return {
        invalid: `Canonical payload is ${bytes} bytes — over the ${MAX_PAYLOAD_BYTES} byte ingest cap.`,
      };
    }
    return { payload: parsed as Record<string, unknown> };
  };

  const parsedPreview = useMemo(() => {
    if (!payloadText.trim()) return null;
    try {
      const value = JSON.parse(payloadText);
      if (value === null || typeof value !== 'object' || Array.isArray(value)) return null;
      const canonical = canonicalJson(value as Record<string, unknown>);
      const bytes = new TextEncoder().encode(canonical).length;
      return {
        ok: bytes <= MAX_PAYLOAD_BYTES,
        bytes,
        hash: bytes <= MAX_PAYLOAD_BYTES ? null : null,
      };
    } catch {
      return { ok: false, bytes: 0, hash: null };
    }
  }, [payloadText]);

  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    setError(null);
    setSaved(null);

    const parsed = parsePayload();
    if ('invalid' in parsed) {
      setError({ message: parsed.invalid });
      return;
    }

    const sourceHash = await sha256Json(parsed.payload);
    const envelope = {
      adapter: 'console.manual',
      adapter_version: '0.1.0',
      source_hash: sourceHash,
      payload: parsed.payload,
      taint,
      ...(legalBasis.trim() ? { legal_basis: legalBasis.trim() } : {}),
      ...(sourceUri.trim() ? { source_uri: sourceUri.trim() } : {}),
      ...(bindCase && caseId ? { case_id: caseId } : {}),
    };

    try {
      const res = await ingest.mutateAsync(envelope);
      setSaved({
        count: res.count ?? 1,
        deduplicated: res.deduplicated ?? 0,
        hash: sourceHash,
      });
      await qc.invalidateQueries();
    } catch (e) {
      const detail =
        e instanceof ApiError
          ? typeof e.body === 'object' && e.body !== null && 'detail' in e.body
            ? String((e.body as { detail: unknown }).detail)
            : undefined
          : undefined;
      setError({
        message:
          e instanceof ApiError
            ? e.status === 401
              ? 'Write blocked — the backend requires an internal write token for POSTs.'
              : `Ingest failed (HTTP ${e.status}).`
            : 'Network error — the ingest request never reached the backend.',
        detail,
        status: e instanceof ApiError ? e.status : undefined,
      });
    }
  };

  return (
    <SideSheet
      open={open}
      onClose={close}
      title="Add observation"
      description="Manual capture through the console adapter. The payload is hashed client-side and stored exactly as sent — the server deduplicates on (adapter, source_hash)."
      footer={
        saved ? (
          <div className="flex w-full items-center justify-between gap-3">
            <p className="text-[12px] text-fg-muted" role="status">
              Ingested {saved.count} envelope{saved.count === 1 ? '' : 's'}
              {saved.deduplicated > 0 ? ` · ${saved.deduplicated} duplicate skipped` : ''} ·{' '}
              <span className="font-mono">{saved.hash.slice(0, 16)}…</span>
            </p>
            <button
              type="button"
              onClick={close}
              className="rounded-md bg-accent px-3 py-1.5 text-[12px] font-semibold text-black"
            >
              Done
            </button>
          </div>
        ) : (
          <div className="flex w-full items-center justify-end gap-2">
            <button
              type="button"
              onClick={close}
              className="rounded-md border border-line px-3 py-1.5 text-[12px] text-fg-muted hover:bg-surface-2"
            >
              Cancel
            </button>
            <button
              type="submit"
              form="add-observation-form"
              disabled={ingest.isPending}
              className="rounded-md bg-accent px-3 py-1.5 text-[12px] font-semibold text-black disabled:opacity-50"
            >
              {ingest.isPending ? 'Ingesting…' : 'Ingest observation'}
            </button>
          </div>
        )
      }
    >
      <form id="add-observation-form" onSubmit={submit} className="flex flex-col gap-5">
        {error ? (
          <div
            role="alert"
            className="rounded-md border border-sev-high/50 bg-sev-high/10 px-3 py-2 text-[12px] text-sev-high"
          >
            <p className="font-semibold">{error.message}</p>
            {error.detail ? <p className="mt-1 font-mono text-[11px]">{error.detail}</p> : null}
            {error.status === 401 ? (
              <p className="mt-1 text-fg-muted">
                This is an environment configuration gap: set MERIDIAN_INTERNAL_TOKEN and route the
                console write through it (Phase 3 limitation).
              </p>
            ) : null}
          </div>
        ) : null}

        {saved ? (
          <div
            role="status"
            className="rounded-md border border-sev-low/50 bg-sev-low/10 px-3 py-2 text-[12px] text-sev-low"
          >
            <p className="font-semibold">Observation ingested</p>
            <p className="mt-1 text-fg-muted">
              {saved.count} envelope submitted, {saved.deduplicated} skipped as duplicates. Refresh
              the workbench to see it in the observation stream.
            </p>
            <div className="mt-2 flex items-center gap-2">
              <code className="font-mono text-[11px] text-fg-muted">{saved.hash}</code>
              <CopyButton value={saved.hash} label="Copy source hash" />
            </div>
          </div>
        ) : null}

        {/* Payload ------------------------------------------------------- */}
        <div>
          <label htmlFor="obs-payload" className="block text-[12px] font-semibold text-fg">
            Payload <span className="text-sev-high">·</span> JSON object
          </label>
          <p className="mt-1 text-[11px] text-fg-muted">
            The observation body, exactly as it will be stored. Verified as JSON and capped at{' '}
            {MAX_PAYLOAD_BYTES / 1024} KiB (canonical bytes) before hashing.
          </p>
          <textarea
            id="obs-payload"
            value={payloadText}
            onChange={(e) => setPayloadText(e.target.value)}
            rows={10}
            spellCheck={false}
            placeholder={'{\n  "subject": "…",\n  "facts": ["…"]\n}'}
            className="mt-2 w-full rounded-md border border-line bg-surface-2 px-3 py-2 font-mono text-[12px] text-fg outline-none focus:border-accent"
            aria-describedby="obs-payload-meta"
          />
          <p id="obs-payload-meta" className="mt-1 text-[11px] text-fg-muted">
            {payloadText.trim()
              ? parsedPreview?.ok
                ? `Parses · ${parsedPreview.bytes} canonical bytes · sha256 computed at submit`
                : 'Not a valid JSON object yet'
              : 'Empty'}
          </p>
        </div>

        {/* Taint --------------------------------------------------------- */}
        <fieldset>
          <legend className="text-[12px] font-semibold text-fg">Taint</legend>
          <p className="mt-1 text-[11px] text-fg-muted">
            Content classification at ingest. C is breach content and must never be treated as
            analyst-verified.
          </p>
          <div className="mt-2 flex flex-col gap-2">
            {TAINTS.map((option) => (
              <label
                key={option.value}
                className={`flex cursor-pointer items-center gap-3 rounded-md border px-3 py-2 text-[12px] ${
                  taint === option.value
                    ? option.value === 'C'
                      ? 'border-sev-critical/60 bg-sev-critical/10'
                      : 'border-accent/60 bg-accent/10'
                    : 'border-line hover:bg-surface-2'
                }`}
              >
                <input
                  type="radio"
                  name="taint"
                  value={option.value}
                  checked={taint === option.value}
                  onChange={() => setTaint(option.value)}
                  className="accent-accent"
                />
                <TaintBadge taint={option.value} size="sm" />
                <span className="text-fg-muted">{option.hint}</span>
              </label>
            ))}
          </div>
        </fieldset>

        {/* Legal basis --------------------------------------------------- */}
        <div>
          <label htmlFor="obs-legal" className="block text-[12px] font-semibold text-fg">
            Legal basis
          </label>
          <input
            id="obs-legal"
            value={legalBasis}
            onChange={(e) => setLegalBasis(e.target.value)}
            placeholder="e.g. Art. 6(1)(f) — legitimate interest, ref LEGAL-2026-011"
            className="mt-1 w-full rounded-md border border-line bg-surface-2 px-3 py-1.5 text-[12px] text-fg outline-none focus:border-accent"
          />
        </div>

        {/* Source URI ---------------------------------------------------- */}
        <div>
          <label htmlFor="obs-source" className="block text-[12px] font-semibold text-fg">
            Source URI <span className="font-normal text-fg-muted">(optional)</span>
          </label>
          <input
            id="obs-source"
            value={sourceUri}
            onChange={(e) => setSourceUri(e.target.value)}
            placeholder="https://… or onion address"
            spellCheck={false}
            className="mt-1 w-full rounded-md border border-line bg-surface-2 px-3 py-1.5 font-mono text-[12px] text-fg outline-none focus:border-accent"
          />
        </div>

        {/* Case binding --------------------------------------------------- */}
        {caseId ? (
          <label className="flex items-start gap-2 text-[12px] text-fg">
            <input
              type="checkbox"
              checked={bindCase}
              onChange={(e) => setBindCase(e.target.checked)}
              className="mt-0.5 accent-accent"
            />
            <span>
              Bind to case{' '}
              <span className="font-mono text-fg-muted">{caseRef ?? caseId}</span> — the ingest
              pipeline links the observation to this case.
            </span>
          </label>
        ) : (
          <p className="text-[11px] text-fg-muted">
            No case selected — the observation is ingested unbound and can be linked later.
          </p>
        )}
      </form>
    </SideSheet>
  );
}
