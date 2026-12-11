'use client';

/**
 * `?` shortcut sheet. Same focus discipline as SideSheet: trap, Esc, restore.
 */

import * as React from 'react';
import { SideSheet } from '@/components/ui/SideSheet';
import { NAV_ITEMS } from '@/components/shell/nav';

interface Props {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}

const GENERAL: Array<[string, string]> = [
  ['⌘K / Ctrl K', 'Command palette (navigate + live search)'],
  ['g then d', 'Dashboard'],
  ['g then c', 'Cases'],
  ['g then l', 'Graph (Phase 4)'],
  ['g then w', 'DLS Watch'],
  ['g then e', 'Evidence'],
  ['g then a', 'Approvals'],
  ['g then s', 'Search'],
  ['g then t', 'Tools'],
  ['g then r', 'Runs (Phase 6)'],
  ['g then u', 'Audit'],
  ['?', 'This sheet'],
  ['Esc', 'Close palette, sheet, or popover'],
  ['Tab / Shift Tab', 'Move focus — overlays always release focus on close'],
];

export default function ShortcutSheet({ open, onOpenChange }: Props) {
  return (
    <SideSheet open={open} onOpenChange={onOpenChange} title="Keyboard shortcuts">
      <p className="text-[13px] text-ink-3">
        Every action here is reachable with the mouse too. Shortcuts are inactive while typing in a
        field.
      </p>

      <section className="mt-5">
        <h3 className="mb-2 text-[11px] font-semibold uppercase tracking-wider text-ink-4">
          Global
        </h3>
        <dl className="divide-y divide-line">
          {GENERAL.map(([keys, what]) => (
            <div key={keys} className="flex items-baseline justify-between gap-4 py-2">
              <dt className="font-mono text-[12px] tabular-nums text-cyan">{keys}</dt>
              <dd className="text-right text-[13px] text-ink-2">{what}</dd>
            </div>
          ))}
        </dl>
      </section>

      <section className="mt-6">
        <h3 className="mb-2 text-[11px] font-semibold uppercase tracking-wider text-ink-4">
          Sidebar destinations
        </h3>
        <dl className="divide-y divide-line">
          {NAV_ITEMS.map((item) => (
            <div key={item.href} className="flex items-baseline justify-between gap-4 py-2">
              <dt className="text-[13px] text-ink-2">{item.label}</dt>
              <dd className="text-right text-[12px] text-ink-4">{item.href}</dd>
            </div>
          ))}
        </dl>
      </section>

      <p className="mt-6 text-[12px] text-ink-4">
        Reports and Settings are sidebar/⌘K destinations only — no chord is reserved for them so the
        `g` sequence stays two keys.
      </p>
    </SideSheet>
  );
}
