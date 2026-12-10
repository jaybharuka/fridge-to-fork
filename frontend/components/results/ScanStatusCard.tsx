import { Bike, CircleAlert, Link2 } from 'lucide-react';
import type { ScanState } from '@/hooks/useScanStream';
import { errorCardText } from '@/lib/scanView';
import { Icon } from '@/components/ui/Icon';
import { Button } from '@/components/ui/Button';
import authStyles from './results.module.css';
import styles from './actions.module.css';

interface ScanStatusCardProps {
  result: ScanState['scanOutcome'];
  resultsAlreadyShown: boolean;
  /** A typed dish (no photo) fails with its own wording. */
  hasPhoto: boolean;
  onRetry: () => void;
  /** Fired just before the auth card's "Connect with Swiggy" CTA navigates
   *  away, so the caller can stash current state to resume after the OAuth
   *  redirect (lib/pendingOrder.ts). */
  onConnectClick: () => void;
}

// /api/scan's exception handler can surface a bare HTTP status code
// ("Order service error: 502"); this normalizes that one raw-looking pattern
// before it reaches the inline error strip below, and every other message
// passes through unchanged.
function friendlyErrorMessage(message: string): string {
  if (/^Order service error: \d+$/.test(message)) {
    return "The order service is having trouble right now. Please try again in a moment.";
  }
  return message;
}

// What the scan stream can still leave on screen when it fails: an error
// (inline strip once results are showing, else a full "try again" card) or an
// expired Swiggy session. (Ordering has its own sheets; this card no longer
// shows orders.) React auto-escapes text content.
export function ScanStatusCard({ result, resultsAlreadyShown, hasPhoto, onRetry, onConnectClick }: ScanStatusCardProps) {
  if (!result) return null;

  if (result.kind === 'error') {
    if (resultsAlreadyShown && !result.detail) {
      return (
        <div className={styles.strip} role="alert">
          <Icon icon={CircleAlert} size="md" />
          <span>{friendlyErrorMessage(result.message)}</span>
        </div>
      );
    }
    const { title, body } = errorCardText(hasPhoto, result.detail);
    return (
      <div className={styles.failure} role="alert">
        <span className={styles.failureIcon}><Icon icon={CircleAlert} size="xl" /></span>
        {resultsAlreadyShown ? <h2>{title}</h2> : <h1>{title}</h1>}
        <p>{body}</p>
        <div className={styles.failureActions}>
          <Button onClick={onRetry}>Try again</Button>
        </div>
      </div>
    );
  }

  // auth_required: a real <a href> (not a fetch/button) so it performs a full
  // page navigation for the OAuth redirect.
  return (
    <div className={authStyles.authCard}>
      <div className={authStyles.authCardIcon}><Bike /></div>
      <div className={authStyles.authCardTitle}>Connect your Swiggy account</div>
      <div className={authStyles.authCardSub}>{result.message || 'Login to place this order instantly'}</div>
      <a className={authStyles.authCta} href="/auth/login?next=/" onClick={onConnectClick}><Link2 /> Connect with Swiggy</a>
    </div>
  );
}
