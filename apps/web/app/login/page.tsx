'use client';

import * as React from 'react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { useLogin } from '@/lib/queries';
import { ApiError } from '@/lib/api';

export default function LoginPage() {
  const router = useRouter();
  const login = useLogin();
  const [username, setUsername] = React.useState('');
  const [password, setPassword] = React.useState('');

  async function onSubmit(event: React.FormEvent) {
    event.preventDefault();
    try {
      await login.mutateAsync({ username: username.trim(), password });
      router.push('/');
    } catch {
      // Error rendered inline below from login.error.
    }
  }

  const errorMessage =
    login.error instanceof ApiError
      ? login.error.isNotFound
        ? 'POST /v1/auth/login returned 404 — auth service is not enabled on this backend.'
        : login.error.message
      : login.error
        ? 'Sign in failed.'
        : null;

  return (
    <div className="flex min-h-screen items-center justify-center bg-canvas px-4">
      <div className="w-full max-w-sm rounded-md border border-line bg-surface p-6">
        <div className="flex items-center gap-2">
          <span aria-hidden className="inline-block h-2.5 w-2.5 rounded-sm bg-amber" />
          <span className="font-mono text-sm font-semibold tracking-wider text-ink-1">MERIDIAN</span>
        </div>

        <h1 className="mt-4 text-[18px] font-semibold text-ink-1">Sign in</h1>
        <p className="mt-1 text-[13px] text-ink-3">
          Authenticate against the local backend session (<code className="font-mono">/v1/auth/login</code>).
        </p>

        <form onSubmit={onSubmit} className="mt-5 space-y-4">
          <div>
            <label htmlFor="username" className="block text-xs font-medium text-ink-2">
              Username
            </label>
            <input
              id="username"
              name="username"
              type="text"
              autoComplete="username"
              required
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              className="mt-1.5 w-full rounded-md border border-line bg-canvas px-3 py-2 text-sm text-ink placeholder:text-muted focus:border-cyan focus:outline-none"
              placeholder="operator"
            />
          </div>

          <div>
            <label htmlFor="password" className="block text-xs font-medium text-ink-2">
              Password
            </label>
            <input
              id="password"
              name="password"
              type="password"
              autoComplete="current-password"
              required
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="mt-1.5 w-full rounded-md border border-line bg-canvas px-3 py-2 text-sm text-ink placeholder:text-muted focus:border-cyan focus:outline-none"
            />
          </div>

          {errorMessage ? (
            <div
              role="alert"
              className="rounded-md border border-bad/60 bg-[#241215] px-3 py-2 text-xs text-[#fca5a5]"
            >
              {errorMessage}
            </div>
          ) : null}

          <button
            type="submit"
            disabled={login.isPending}
            className="w-full rounded-md bg-amber px-4 py-2 text-sm font-semibold text-canvas transition-colors hover:bg-amber-dim disabled:opacity-50"
          >
            {login.isPending ? 'Signing in…' : 'Sign in'}
          </button>
        </form>

        <div className="mt-5 border-t border-line pt-3 text-center text-xs text-ink-4">
          <Link href="/" className="text-cyan hover:underline">
            Return to console
          </Link>
        </div>
      </div>
    </div>
  );
}
