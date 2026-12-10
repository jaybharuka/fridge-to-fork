'use client';

import { ExternalLink, LoaderCircle } from 'lucide-react';
import { Button } from '@/components/ui/Button';
import { Icon } from '@/components/ui/Icon';
import styles from './instamart.module.css';

/** A started UPI payment. The parent hook is polling; this screen just gives the user Swiggy's scan-or-tap payment page. */
export function PaymentPending({ bridgeUrl, onClose }: { bridgeUrl: string; onClose: () => void }) {
  return (
    <div className={styles.centered}>
      <Icon icon={LoaderCircle} size="xl" className={`${styles.bigIcon} ${styles.warnIcon} ${styles.spin}`} />
      <h4 className={styles.outcomeTitle}>Complete your payment</h4>
      <p className={styles.outcomeBody}>Open Swiggy&apos;s payment page to scan the QR or tap to pay in your UPI app. We&apos;ll update this screen as soon as it goes through.</p>
      <a className={styles.payLink} href={bridgeUrl} target="_blank" rel="noopener noreferrer">
        <ExternalLink aria-hidden="true" /> Open payment page
      </a>
      <p className={styles.hint}>Waiting for your payment… If you&apos;ve already paid, you can close this. Check the Swiggy app for the order.</p>
      <Button variant="quiet" onClick={onClose}>Close</Button>
    </div>
  );
}
