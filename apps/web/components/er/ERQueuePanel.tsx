'use client';

import * as React from 'react';
import { EmptyState } from '@/components/ui/EmptyState';
import { TaintBadge } from '@/components/ui/TaintBadge';
import { ConfidenceBar } from '@/components/ui/ConfidenceBar';
import {
  useERCandidates,
  useMergeEntities,
  useSplitEntity,
} from '@/lib/queries';
import { fmtDate, shortHash } from '@/lib/format';
import type { ERCandidate, EntityMergeRecord } from '@/lib/types';

export interface ERQueuePanelProps {
  /** Optional entity ID to filter/prioritize candidates involving this entity. */
  focusEntityId?: string;
  /** Optional case entity IDs to filter candidates in a case context. */
  caseEntityIds?: Set<string>;
}

function candidateFromId(c: ERCandidate): string {
  return c.from_id ?? c.source_entity ?? c.from_entity?.id ?? '';
}

function candidateIntoId(c: ERCandidate): string {
  return c.into_id ?? c.target_entity ?? c.into_entity?.id ?? '';
}

function candidateKey(c: ERCandidate, idx: number): string {
  return c.id ?? `${candidateFromId(c)}->${candidateIntoId(c)}-${idx}`;
}

export function ERQueuePanel({ focusEntityId, caseEntityIds }: ERQueuePanelProps) {
  const { candidates, recentMerges, isLoading, isError, error, refetch } = useERCandidates();
  const mergeMutation = useMergeEntities();
  const splitMutation = useSplitEntity();

  const [sessionMerges, setSessionMerges] = React.useState<EntityMergeRecord[]>([]);
  const [reversedIds, setReversedIds] = React.useState<Set<string>>(() => new Set());
  const [feedback, setFeedback] = React.useState<{ tone: 'ok' | 'err'; text: string } | null>(null);

  // Per-candidate form state
  const [reasons, setReasons] = React.useState<Record<string, string>>({});
  const [approvals, setApprovals] = React.useState<Record<string, string>>({});
  const [confirmed, setConfirmed] = React.useState<Record<string, boolean>>({});
  const [splitReasons, setSplitReasons] = React.useState<Record<string, string>>({});
  const [confirmSplitId, setConfirmSplitId] = React.useState<string | null>(null);

  const visibleCandidates = React.useMemo(() => {
    let list = candidates;
    if (focusEntityId) {
      const focused = list.filter(
        (c) => candidateFromId(c) === focusEntityId || candidateIntoId(c) === focusEntityId,
      );
      const rest = list.filter(
        (c) => candidateFromId(c) !== focusEntityId && candidateIntoId(c) !== focusEntityId,
      );
      list = [...focused, ...rest];
    } else if (caseEntityIds && caseEntityIds.size > 0) {
      const matched = list.filter(
        (c) => caseEntityIds.has(candidateFromId(c)) || caseEntityIds.has(candidateIntoId(c)),
      );
      if (matched.length > 0) list = matched;
    }
    return list;
  }, [candidates, focusEntityId, caseEntityIds]);

  const allMerges = React.useMemo(() => {
    const byId = new Map<string, EntityMergeRecord>();
    for (const m of [...sessionMerges, ...recentMerges]) {
      if (!m.reversed_at && !reversedIds.has(m.id)) {
        byId.set(m.id, m);
      }
    }
    return Array.from(byId.values());
  }, [sessionMerges, recentMerges, reversedIds]);

  async function handleMerge(c: ERCandidate, key: string) {
    const fromId = candidateFromId(c);
    const intoId = candidateIntoId(c);
    if (!fromId || !intoId) return;

    const entityType = (c.entity_type ?? c.from_entity?.type ?? c.into_entity?.type ?? '').toLowerCase();
    const needsConfirm = entityType === 'person' || Boolean(c.requires_approval);
    const isConfirmed = Boolean(confirmed[key]);
    const reason = (reasons[key] ?? '').trim() || (c.reasons?.join('; ') || 'Analyst-confirmed entity resolution');
    const approvalId = (approvals[key] ?? '').trim();

    if (needsConfirm && !isConfirmed) {
      setFeedback({
        tone: 'err',
        text: 'Person / guarded merges require checking human confirmation before merging.',
      });
      return;
    }

    setFeedback(null);
    try {
      const res = await mergeMutation.mutateAsync({
        from_id: fromId,
        into_id: intoId,
        reason,
        ...(approvalId ? { approval_id: approvalId } : {}),
        ...(needsConfirm ? { human_confirmed: isConfirmed } : {}),
      });
      if (res?.id) {
        setSessionMerges((prev) => [
          {
            ...res,
            source_name: res.source_name ?? c.from_entity?.canonical_name ?? fromId,
            target_name: res.target_name ?? c.into_entity?.canonical_name ?? intoId,
          },
          ...prev,
        ]);
      }
      setFeedback({
        tone: 'ok',
        text: `Merged ${c.from_entity?.canonical_name ?? shortHash(fromId)} into ${c.into_entity?.canonical_name ?? shortHash(intoId)}.`,
      });
    } catch (err) {
      setFeedback({
        tone: 'err',
        text: err instanceof Error ? err.message : 'Merge failed.',
      });
    }
  }

  async function handleSplit(mergeId: string) {
    const reason = (splitReasons[mergeId] ?? '').trim() || 'Analyst reverted merge';
    setFeedback(null);
    try {
      await splitMutation.mutateAsync({ merge_id: mergeId, reason });
      setReversedIds((prev) => new Set(prev).add(mergeId));
      setConfirmSplitId(null);
      setFeedback({ tone: 'ok', text: `Reverted merge ${shortHash(mergeId)}.` });
    } catch (err) {
      setFeedback({
        tone: 'err',
        text: err instanceof Error ? err.message : 'Split / revert failed.',
      });
    }
  }

  if (isLoading) {
    return (
      <div className="rounded-md border border-line bg-surface p-4 text-xs text-ink-4">
        Loading entity resolution candidates…
      </div>
    );
  }

  if (isError) {
    return (
      <EmptyState
        title="Could not load ER candidates"
        body={error instanceof Error ? error.message : 'GET /v1/er/candidates failed.'}
        action={
          <button
            type="button"
            onClick={() => void refetch()}
            className="rounded border border-line-strong bg-surface-2 px-3 py-1 text-xs text-cyan hover:border-cyan"
          >
            Retry
          </button>
        }
      />
    );
  }

  return (
    <div className="space-y-4">
      {feedback ? (
        <div
          role="status"
          className={`rounded border px-3 py-2 text-xs ${
            feedback.tone === 'ok'
              ? 'border-ok/40 bg-[#0f2218] text-ok'
              : 'border-red/40 bg-[#241215] text-[#fca5a5]'
          }`}
        >
          {feedback.text}
        </div>
      ) : null}

      {/* Candidates Queue */}
      <section className="space-y-2.5">
        <div className="flex items-center justify-between">
          <h3 className="text-xs font-semibold text-ink-2">
            Merge candidates ({visibleCandidates.length})
          </h3>
          <button
            type="button"
            onClick={() => void refetch()}
            className="text-[11px] text-cyan hover:underline"
          >
            Refresh
          </button>
        </div>

        {visibleCandidates.length === 0 ? (
          <EmptyState
            title="No ER merge candidates"
            body="The backend returned zero candidate pairs. Candidates appear when shared identifiers or name similarity cross the ER threshold."
          />
        ) : (
          <div className="space-y-3">
            {visibleCandidates.map((c, idx) => {
              const key = candidateKey(c, idx);
              const fromId = candidateFromId(c);
              const intoId = candidateIntoId(c);
              const fromEnt = c.from_entity;
              const intoEnt = c.into_entity;
              const entityType = (
                c.entity_type ??
                fromEnt?.type ??
                intoEnt?.type ??
                'other'
              ).toLowerCase();
              const isPersonOrGuarded = entityType === 'person' || Boolean(c.requires_approval);

              return (
                <article
                  key={key}
                  className="space-y-2.5 rounded-md border border-line bg-surface p-3"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <span className="rounded border border-line-strong bg-surface-2 px-1.5 py-0.5 font-mono text-[11px] text-ink-2">
                        {entityType}
                      </span>
                      {typeof c.score === 'number' ? (
                        <ConfidenceBar value={c.score} />
                      ) : null}
                    </div>
                    {isPersonOrGuarded ? (
                      <span className="rounded border border-amber/40 bg-[#211a0f] px-1.5 py-0.5 text-[11px] text-amber">
                        Human confirmation required
                      </span>
                    ) : null}
                  </div>

                  {c.reasons && c.reasons.length > 0 ? (
                    <div className="flex flex-wrap gap-1">
                      {c.reasons.map((r, i) => (
                        <span
                          key={i}
                          className="rounded border border-line bg-surface-2 px-1.5 py-0.5 text-[11px] text-ink-3"
                        >
                          {r}
                        </span>
                      ))}
                    </div>
                  ) : null}

                  {/* Side-by-side comparison: Before (from) -> After (into) */}
                  <div className="grid gap-2 sm:grid-cols-2">
                    <div className="rounded border border-line bg-canvas p-2">
                      <div className="mb-1 flex items-center justify-between text-[11px] text-ink-4">
                        <span>Before (source)</span>
                        {fromEnt?.taint ? <TaintBadge taint={fromEnt.taint} size="sm" /> : null}
                      </div>
                      <p className="truncate text-xs font-medium text-ink-1">
                        {fromEnt?.canonical_name ?? shortHash(fromId)}
                      </p>
                      <p className="mt-0.5 font-mono text-[10px] text-ink-4">{shortHash(fromId)}</p>
                      <div className="mt-1.5 space-y-0.5">
                        {(fromEnt?.keys ?? []).slice(0, 4).map((k, ki) => (
                          <p key={ki} className="truncate font-mono text-[11px] text-ink-3">
                            {k.kind}:{k.value_norm ?? k.value_raw}
                          </p>
                        ))}
                      </div>
                    </div>

                    <div className="rounded border border-line bg-canvas p-2">
                      <div className="mb-1 flex items-center justify-between text-[11px] text-ink-4">
                        <span>After (target)</span>
                        {intoEnt?.taint ? <TaintBadge taint={intoEnt.taint} size="sm" /> : null}
                      </div>
                      <p className="truncate text-xs font-medium text-ink-1">
                        {intoEnt?.canonical_name ?? shortHash(intoId)}
                      </p>
                      <p className="mt-0.5 font-mono text-[10px] text-ink-4">{shortHash(intoId)}</p>
                      <div className="mt-1.5 space-y-0.5">
                        {(intoEnt?.keys ?? []).slice(0, 4).map((k, ki) => (
                          <p key={ki} className="truncate font-mono text-[11px] text-cyan">
                            {k.kind}:{k.value_norm ?? k.value_raw}
                          </p>
                        ))}
                      </div>
                    </div>
                  </div>

                  {/* Merge controls */}
                  <div className="space-y-2 border-t border-line pt-2">
                    <div>
                      <label
                        htmlFor={`er-reason-${key}`}
                        className="block text-[11px] text-ink-4"
                      >
                        Merge rationale
                      </label>
                      <input
                        id={`er-reason-${key}`}
                        type="text"
                        value={reasons[key] ?? ''}
                        onChange={(e) =>
                          setReasons((prev) => ({ ...prev, [key]: e.target.value }))
                        }
                        placeholder={c.reasons?.join('; ') || 'Reason for audit log'}
                        className="mt-1 w-full rounded border border-line bg-surface-2 px-2 py-1 text-xs text-ink-1 placeholder:text-ink-4 focus:border-cyan focus:outline-none"
                      />
                    </div>

                    {isPersonOrGuarded ? (
                      <div className="space-y-2">
                        <div>
                          <label
                            htmlFor={`er-approval-${key}`}
                            className="block text-[11px] text-ink-4"
                          >
                            Approval ID (if policy-gated)
                          </label>
                          <input
                            id={`er-approval-${key}`}
                            type="text"
                            value={approvals[key] ?? ''}
                            onChange={(e) =>
                              setApprovals((prev) => ({ ...prev, [key]: e.target.value }))
                            }
                            placeholder="Optional approval UUID"
                            className="mt-1 w-full rounded border border-line bg-surface-2 px-2 py-1 font-mono text-xs text-ink-1 placeholder:text-ink-4 focus:border-cyan focus:outline-none"
                          />
                        </div>
                        <label className="flex items-center gap-2 text-xs text-ink-2">
                          <input
                            type="checkbox"
                            checked={Boolean(confirmed[key])}
                            onChange={(e) =>
                              setConfirmed((prev) => ({ ...prev, [key]: e.target.checked }))
                            }
                            className="accent-amber"
                          />
                          I confirm these entities represent the same person
                        </label>
                      </div>
                    ) : null}

                    <div className="flex justify-end">
                      <button
                        type="button"
                        disabled={mergeMutation.isPending}
                        onClick={() => void handleMerge(c, key)}
                        className="rounded bg-amber px-3 py-1 text-xs font-semibold text-canvas hover:bg-amber-dim disabled:opacity-50"
                      >
                        {mergeMutation.isPending ? 'Merging…' : 'Merge'}
                      </button>
                    </div>
                  </div>
                </article>
              );
            })}
          </div>
        )}
      </section>

      {/* Reversible Recent Merges */}
      {allMerges.length > 0 ? (
        <section className="space-y-2 border-t border-line pt-3">
          <h3 className="text-xs font-semibold text-ink-2">
            Recent merges ({allMerges.length})
          </h3>
          <div className="space-y-2">
            {allMerges.map((m) => (
              <div
                key={m.id}
                className="space-y-2 rounded-md border border-line bg-surface p-2.5 text-xs"
              >
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <p className="truncate font-medium text-ink-1">
                      {m.source_name ?? shortHash(m.from_id ?? m.source_entity)} →{' '}
                      {m.target_name ?? shortHash(m.into_id ?? m.target_entity)}
                    </p>
                    <p className="mt-0.5 text-[11px] text-ink-4">
                      {m.rationale ?? m.reason ?? 'Merged'} · {fmtDate(m.created_at)}
                    </p>
                  </div>
                  <button
                    type="button"
                    onClick={() =>
                      setConfirmSplitId((cur) => (cur === m.id ? null : m.id))
                    }
                    className="shrink-0 rounded border border-line-strong bg-surface-2 px-2 py-1 text-[11px] text-ink-2 hover:border-amber hover:text-amber"
                  >
                    Split / Revert
                  </button>
                </div>

                {confirmSplitId === m.id ? (
                  <div className="space-y-2 border-t border-line pt-2">
                    <input
                      type="text"
                      value={splitReasons[m.id] ?? ''}
                      onChange={(e) =>
                        setSplitReasons((prev) => ({ ...prev, [m.id]: e.target.value }))
                      }
                      placeholder="Reason for reverting merge"
                      aria-label="Reason for reverting merge"
                      className="w-full rounded border border-line bg-surface-2 px-2 py-1 text-xs text-ink-1 placeholder:text-ink-4 focus:border-cyan focus:outline-none"
                    />
                    <div className="flex justify-end gap-1.5">
                      <button
                        type="button"
                        onClick={() => setConfirmSplitId(null)}
                        className="rounded border border-line px-2 py-1 text-[11px] text-ink-3 hover:text-ink-1"
                      >
                        Cancel
                      </button>
                      <button
                        type="button"
                        disabled={splitMutation.isPending}
                        onClick={() => void handleSplit(m.id)}
                        className="rounded border border-red/50 bg-[#241215] px-2.5 py-1 text-[11px] font-medium text-[#fca5a5] hover:border-red disabled:opacity-50"
                      >
                        {splitMutation.isPending ? 'Reverting…' : 'Confirm Split'}
                      </button>
                    </div>
                  </div>
                ) : null}
              </div>
            ))}
          </div>
        </section>
      ) : null}
    </div>
  );
}
