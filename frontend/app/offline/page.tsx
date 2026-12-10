import type { Metadata } from 'next';
import { StaticPage } from '@/components/shared/StaticPage';
import { RetryButton } from './RetryButton';

export const metadata: Metadata = {
  title: 'Fridge to Fork: Offline',
  robots: { index: false },
};

// Served by the service worker when a page load fails for lack of a connection (see public/sw.js). Everything this app does
// (scanning, planning, ordering) is live, so there is nothing to show offline except how to get back.
export default function OfflinePage() {
  return (
    <StaticPage homeIsPrimary title="You're offline" lead="Fridge to Fork needs a connection to scan, plan and order.">
      <p>Check your connection, then try again.</p>
      <RetryButton />
    </StaticPage>
  );
}
