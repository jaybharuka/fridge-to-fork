'use client';

import { CircleAlert, TriangleAlert } from 'lucide-react';
import type { InstamartOutcome as Outcome, ReportContext } from '@/lib/instamart';
import { OrderTick } from './OrderTick';
import { PaymentPending } from './PaymentPending';
import { ReportProblem } from './ReportProblem';
import { Button } from '@/components/ui/Button';
import { Icon } from '@/components/ui/Icon';
import styles from './instamart.module.css';

interface OutcomeProps {
  outcome: Outcome;
  /** True when the chosen payment was cash on delivery (nothing was paid online). */
  payOnDelivery: boolean;
  onClose: () => void;
  onBackToCart: () => void;
  /** Open live tracking for a placed order. */
  onTrack: (orderId: string) => void;
  /** Open the order history, so a user told "please check" can see whether the order exists. */
  onCheckOrders: () => void;
  /** Identifiers for a problem report: address, payment method, coupon. */
  reportContext: ReportContext;
}

export function InstamartOutcome({ outcome, payOnDelivery, onClose, onBackToCart, onTrack, onCheckOrders, reportContext }: OutcomeProps) {
  const ids = outcome.orderIds.join(', ');
  const report = (
    <ReportProblem
      input={{
        tool: 'checkout',
        errorMessage: outcome.message,
        flow: 'Reviewed the Instamart cart, chose a payment method and placed the order',
        context: { ...reportContext, ...(outcome.orderIds[0] ? { orderId: outcome.orderIds[0] } : {}) },
      }}
    />
  );

  if (outcome.status === 'pending_payment' && outcome.payment) return <PaymentPending bridgeUrl={outcome.payment.bridgeUrl} onClose={onClose} />;

  if (outcome.status === 'placed') {
    return (
      // role="status" + aria-live="polite" (ui-ux-pro-max audit phase 4):
      // whether a real order/payment went through was previously silent to
      // screen readers — this is money-adjacent feedback, not cosmetic.
      <div className={styles.centered} role="status" aria-live="polite">
        <OrderTick />
        <h4 className={styles.outcomeTitle}>Order placed</h4>
        <p className={styles.outcomeBody}>
          {ids && <>Order {ids}. </>}
          {payOnDelivery && outcome.total ? <>Pay {outcome.total} on delivery. </> : !payOnDelivery ? <>Payment received. </> : null}
          Track it here or in the Swiggy app.
        </p>
        {!outcome.verified && <p className={styles.hint}>We couldn&apos;t double-check it with Swiggy, so it&apos;s worth a glance in the app.</p>}
        {outcome.orderIds[0] && (
          <Button onClick={() => onTrack(outcome.orderIds[0])}>Track order</Button>
        )}
        <Button variant="quiet" onClick={onClose}>Done</Button>
      </div>
    );
  }
  if (outcome.status === 'failed') {
    return (
      <div className={styles.centered} role="alert">
        <Icon icon={CircleAlert} size="xl" className={`${styles.bigIcon} ${styles.bad}`} />
        <h4 className={styles.outcomeTitle}>Order not placed</h4>
        <p className={styles.outcomeBody}>{outcome.message}</p>
        <Button onClick={onBackToCart}>Back to your cart</Button>
        <Button variant="quiet" onClick={onClose}>Close</Button>
        {report}
      </div>
    );
  }
  // partial / unknown (and a pending payment with no usable page): never offer a retry — the order may exist.
  return (
    <div className={styles.centered} role="alert">
      <Icon icon={TriangleAlert} size="xl" className={`${styles.bigIcon} ${styles.warnIcon}`} />
      <h4 className={styles.outcomeTitle}>{outcome.status === 'partial' ? 'Only part of it went through' : 'Please check the Swiggy app'}</h4>
      <p className={styles.outcomeBody}>{outcome.message}</p>
      {ids && <p className={styles.outcomeBody}>Order {ids}.</p>}
      <p className={styles.hint}>Don&apos;t order again until you&apos;ve checked, so you aren&apos;t charged twice.</p>
      <Button onClick={onCheckOrders}>Check my orders</Button>
      <Button variant="quiet" onClick={onClose}>Close</Button>
      {report}
    </div>
  );
}
