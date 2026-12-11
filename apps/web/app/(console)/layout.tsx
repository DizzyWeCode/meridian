import AppShell from '@/components/shell/AppShell';

/** Route group: everything except /login renders inside the console shell. */
export default function ConsoleLayout({ children }: { children: React.ReactNode }) {
  return <AppShell>{children}</AppShell>;
}
