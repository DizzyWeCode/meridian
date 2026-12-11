'use client';

/**
 * Global keyboard layer (docs/03 §0): ⌘K/Ctrl-K palette, `g` chord navigation,
 * `?` shortcut sheet, Esc closes overlays. Nothing here is focus-trapping: the
 * palette and the sheet both release focus on close (SideSheet handles itself).
 */

import * as React from 'react';
import { useRouter } from 'next/navigation';
import { CHORD_ROUTES } from '@/components/shell/nav';
import CommandPalette from '@/components/shell/CommandPalette';
import ShortcutSheet from '@/components/shell/ShortcutSheet';
import { useUiStore } from '@/lib/store';

const CHORD_TIMEOUT_MS = 1500;

function isEditable(target: EventTarget | null): boolean {
  const el = target as HTMLElement | null;
  if (!el || !el.tagName) return false;
  const tag = el.tagName.toLowerCase();
  return tag === 'input' || tag === 'textarea' || tag === 'select' || el.isContentEditable;
}

export default function Keyboard() {
  const router = useRouter();
  const chord = useUiStore((s) => s.chord);
  const setChord = useUiStore((s) => s.setChord);
  const paletteOpen = useUiStore((s) => s.paletteOpen);
  const setPaletteOpen = useUiStore((s) => s.setPaletteOpen);
  const shortcutsOpen = useUiStore((s) => s.shortcutsOpen);
  const setShortcutsOpen = useUiStore((s) => s.setShortcutsOpen);

  const chordTimer = React.useRef<ReturnType<typeof setTimeout> | null>(null);

  const clearChord = React.useCallback(() => {
    setChord(null);
    if (chordTimer.current) {
      clearTimeout(chordTimer.current);
      chordTimer.current = null;
    }
  }, [setChord]);

  React.useEffect(() => {
    function onKeyDown(event: KeyboardEvent) {
      const mod = event.metaKey || event.ctrlKey;

      // ⌘K / Ctrl-K — open or close the palette from anywhere.
      if (mod && (event.key === 'k' || event.key === 'K')) {
        event.preventDefault();
        setPaletteOpen(!useUiStore.getState().paletteOpen);
        return;
      }

      // Esc — close overlays (the palette and the sheet listen too; this is the
      // fallback so the top-level shortcut sheet is closable without focus).
      if (event.key === 'Escape') {
        if (useUiStore.getState().paletteOpen) setPaletteOpen(false);
        else if (useUiStore.getState().shortcutsOpen) setShortcutsOpen(false);
        clearChord();
        return;
      }

      // Never hijack typing.
      if (isEditable(event.target) || mod || event.altKey) return;

      const state = useUiStore.getState();

      // `?` — shortcut sheet.
      if (event.key === '?') {
        event.preventDefault();
        setShortcutsOpen(!state.shortcutsOpen);
        return;
      }

      // `g` chord — g then the route letter.
      if (chord === 'g') {
        const dest = CHORD_ROUTES[event.key];
        clearChord();
        if (dest) {
          event.preventDefault();
          router.push(dest);
        }
        return;
      }

      if (event.key === 'g') {
        event.preventDefault();
        setChord('g');
        if (chordTimer.current) clearTimeout(chordTimer.current);
        chordTimer.current = setTimeout(() => setChord(null), CHORD_TIMEOUT_MS);
      }
    }

    window.addEventListener('keydown', onKeyDown);
    return () => {
      window.removeEventListener('keydown', onKeyDown);
      if (chordTimer.current) clearTimeout(chordTimer.current);
    };
  }, [chord, clearChord, router, setChord, setPaletteOpen, setShortcutsOpen]);

  return (
    <>
      <CommandPalette open={paletteOpen} onOpenChange={setPaletteOpen} />
      <ShortcutSheet open={shortcutsOpen} onOpenChange={setShortcutsOpen} />
      {chord === 'g' ? (
        <div
          role="status"
          aria-live="polite"
          className="fixed bottom-4 left-1/2 z-50 -translate-x-1/2 rounded border border-amber/60 bg-surface px-3 py-1.5 text-[12px] text-amber shadow-lg"
        >
          g …
        </div>
      ) : null}
    </>
  );
}
