'use client';

import Link from 'next/link';
import { useAuthMe, useHealthz } from '@/lib/queries';
import { shortHash, titleCase } from '@/lib/format';

export default function SettingsPage() {
  const health = useHealthz();
  const me = useAuthMe();

  const h = health.data;
  const searchStatus =
    typeof h?.search === 'string'
      ? h.search
      : h?.search
        ? `meili=${Boolean(h.search.meilisearch)} pg=${Boolean(h.search.postgres)}${
            h.search.fallback ? ` fallback=${h.search.fallback}` : ''
          }`
        : '—';

  return (
    <div className="space-y-6">
      <header>
        <h1 className="text-[20px] font-semibold text-ink-1">Settings</h1>
        <p className="mt-1 text-[13px] text-ink-3">
          Read-only runtime configuration, egress posture, and session state reported by the local backend.
        </p>
      </header>

      <div className="grid gap-4 lg:grid-cols-2">
        <section className="space-y-3 rounded-md border border-line bg-surface p-4">
          <h2 className="text-sm font-semibold text-ink-1">Egress & anonymity posture</h2>
          <p className="text-xs text-ink-3">
            Anonymity defaults are enforced server-side. See{' '}
            <code className="font-mono text-cyan">docs/05-anonymity.md</code> and{' '}
            <code className="font-mono text-cyan">make anon-check</code>.
          </p>
          <dl className="divide-y divide-line text-xs">
            <div className="flex justify-between py-2">
              <dt className="text-ink-4">Tor egress</dt>
              <dd className="font-mono text-ink-2">Not reported by /healthz</dd>
            </div>
            <div className="flex justify-between py-2">
              <dt className="text-ink-4">EGRESS_MODE</dt>
              <dd className="font-mono text-ink-2">tor (fail-closed default)</dd>
            </div>
            <div className="flex justify-between py-2">
              <dt className="text-ink-4">User-Agent</dt>
              <dd className="font-mono text-ink-3">browser default (read-only)</dd>
            </div>
            <div className="flex justify-between py-2">
              <dt className="text-ink-4">External links</dt>
              <dd className="text-ink-2">Copy + Tor Browser handoff only</dd>
            </div>
          </dl>
        </section>

        <section className="space-y-3 rounded-md border border-line bg-surface p-4">
          <h2 className="text-sm font-semibold text-ink-1">Backend & session</h2>
          <dl className="divide-y divide-line text-xs">
            <div className="flex justify-between py-2">
              <dt className="text-ink-4">Backend status</dt>
              <dd
                className={`font-mono ${
                  h?.status === 'ok'
                    ? 'text-green'
                    : health.isError
                      ? 'text-red'
                      : 'text-amber'
                }`}
              >
                {health.isError ? 'unreachable' : h?.status ?? 'checking…'}
              </dd>
            </div>
            <div className="flex justify-between py-2">
              <dt className="text-ink-4">Database</dt>
              <dd className="font-mono text-ink-2">
                {h?.db === true ? 'connected' : h?.db === false ? 'disconnected' : '—'}
              </dd>
            </div>
            <div className="flex justify-between py-2">
              <dt className="text-ink-4">Search router</dt>
              <dd className="font-mono text-ink-2">{searchStatus}</dd>
            </div>
            <div className="flex justify-between py-2">
              <dt className="text-ink-4">Workspace ID</dt>
              <dd className="font-mono text-ink-2">
                {h?.workspace_id ? shortHash(h.workspace_id) : '—'}
              </dd>
            </div>
            <div className="flex justify-between py-2">
              <dt className="text-ink-4">Session user</dt>
              <dd className="text-ink-2">
                {me.data?.username ?? me.data?.email ?? (
                  <Link href="/login" className="text-cyan hover:underline">
                    No session (sign in →)
                  </Link>
                )}
              </dd>
            </div>
            <div className="flex justify-between py-2">
              <dt className="text-ink-4">Role</dt>
              <dd className="text-ink-2">{me.data?.role ? titleCase(me.data.role) : '—'}</dd>
            </div>
          </dl>
        </section>
      </div>
    </div>
  );
}
