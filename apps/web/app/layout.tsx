import type { Metadata, Viewport } from 'next';
import './globals.css';
import { Providers } from '@/components/Providers';

export const metadata: Metadata = {
  title: {
    default: 'MERIDIAN · Operator Console',
    template: '%s · MERIDIAN',
  },
  description:
    'MERIDIAN investigation console — cases, entities, observations, evidence and audit, served by the local backend.',
  // No remote fonts, no analytics, no CDNs: the console must render offline.
  robots: { index: false, follow: false },
};

export const viewport: Viewport = {
  themeColor: '#0b0d10',
  colorScheme: 'dark',
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className="dark">
      <body className="min-h-screen bg-canvas font-sans text-[14px] antialiased">
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
