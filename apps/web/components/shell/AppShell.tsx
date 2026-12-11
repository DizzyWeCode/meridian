'use client';

/**
 * Console shell: sidebar + topbar + main landmark. Also records the DLS Watch
 * visit so the sidebar badge can honestly say "new since your last visit"
 * (client-local until Phase 5 ships server-side per-visit tracking).
 */

import * as React from 'react';
import { usePathname } from 'next/navigation';
import Sidebar from '@/components/shell/Sidebar';
import Topbar from '@/components/shell/Topbar';
import Keyboard from '@/components/shell/Keyboard';
import { useUiStore } from '@/lib/store';

export default function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const visitDls = useUiStore((s) => s.visitDls);

  React.useEffect(() => {
    if (pathname === '/dls') visitDls();
  }, [pathname, visitDls]);

  return (
    <div className="flex min-h-screen bg-canvas text-ink-2">
      <Sidebar />
      <div className="flex min-w-0 flex-1 flex-col">
        <Topbar />
        <main id="main" className="flex-1 px-4 py-5 lg:px-8 lg:py-7">
          <div className="mx-auto w-full max-w-[1400px]">{children}</div>
        </main>
        <footer className="border-t border-line px-4 py-3 text-[11px] text-ink-4 lg:px-8">
          MERIDIAN operator console · Phase 3 · data shown here comes from the local backend only
        </footer>
      </div>
      <Keyboard />
    </div>
  );
}
