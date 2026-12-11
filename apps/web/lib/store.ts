'use client';

/**
 * Tiny UI-state store (no business logic): which case the operator is working
 * in, when they last visited DLS Watch, and overlay state for the shell.
 */

import { create } from 'zustand';

export type Chord = 'g' | null;

interface UiState {
  /** UUID of the case the operator last selected in the switcher. */
  activeCaseId: string | null;
  activeCaseRef: string | null;
  setActiveCase: (id: string | null, ref?: string | null) => void;

  /**
   * Timestamp of the last visit to /dls. Phase 5 replaces this with a server
   * read; today it is honest client-local state and the badge says so.
   */
  lastVisitDls: number | null;
  visitDls: () => void;

  paletteOpen: boolean;
  setPaletteOpen: (open: boolean) => void;

  shortcutsOpen: boolean;
  setShortcutsOpen: (open: boolean) => void;

  /** Pending `g` chord for keyboard navigation. */
  chord: Chord;
  setChord: (chord: Chord) => void;
}

export const useUiStore = create<UiState>((set) => ({
  activeCaseId: null,
  activeCaseRef: null,
  setActiveCase: (id, ref = null) => set({ activeCaseId: id, activeCaseRef: ref }),

  lastVisitDls: null,
  visitDls: () => set({ lastVisitDls: Date.now() }),

  paletteOpen: false,
  setPaletteOpen: (open) => set({ paletteOpen: open }),

  shortcutsOpen: false,
  setShortcutsOpen: (open) => set({ shortcutsOpen: open }),

  chord: null,
  setChord: (chord) => set({ chord }),
}));
