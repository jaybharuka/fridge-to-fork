'use client';

import type { ReactNode } from 'react';
import { CircleAlert, CircleCheck, Truck, type LucideIcon } from 'lucide-react';
import { Badge, type BadgeTone } from '@/components/ui/Badge';
import { Icon } from '@/components/ui/Icon';
import { Skeleton } from '@/components/ui/Skeleton';
import styles from './instamart.module.css';

/** What the order is doing, for colour and icon only. The words always come from Swiggy. */
export type OrderTone = 'live' | 'done' | 'bad';

const BAD = /cancel|reject|fail/i; // display colour only; whether an order is live comes from Swiggy
export const isBadStatus = (status: string): boolean => BAD.test(status);

const BADGE_TONE: Record<OrderTone, BadgeTone> = { live: 'accent', done: 'success', bad: 'danger' };

interface OrderRowProps {
  /** The item names. The order id is only a last resort when there are none. */
  title: string;
  /** Food: the restaurant. Instamart has no equivalent, so none. */
  place?: string | null;
  when?: string | null;
  total?: string | null;
  status: string;
  tone: OrderTone;
  onOpen: () => void;
}

/** One order in a history list. Instamart and Food both render through this, so they cannot drift apart. */
export function OrderRow({ title, place, when, total, status, tone, onOpen }: OrderRowProps) {
  const meta = [place, when].filter(Boolean).join(' · ');
  return (
    <li>
      <button type="button" className={styles.orderRow} onClick={onOpen}>
        <span className={styles.orderHead}>
          <span className={styles.orderTitle}>{title}</span>
          {total && <span className={styles.lineTotal}>{total}</span>}
        </span>
        {meta && <span className={styles.meta}>{meta}</span>}
        <span className={styles.orderStatus}><Badge tone={BADGE_TONE[tone]}>{status || 'Placed'}</Badge></span>
      </button>
    </li>
  );
}

/** A labelled group of rows ("In progress", "Past orders"). Renders nothing when empty. */
export function OrderGroup({ label, children, empty }: { label: string; children: ReactNode; empty: boolean }) {
  if (empty) return null;
  return (
    <section>
      <p className={styles.sectionLabel}>{label}</p>
      <ul className={styles.orderList}>{children}</ul>
    </section>
  );
}

/** Three row-shaped placeholders while the list loads. */
export function OrderListSkeleton() {
  return (
    <div className={styles.orderList} aria-busy="true">
      {[0, 1, 2].map(i => (
        <div key={i} className={styles.orderSkel}>
          <Skeleton width="70%" height={16} />
          <Skeleton width="45%" height={12} />
          <Skeleton width={84} height={18} />
        </div>
      ))}
    </div>
  );
}

interface StatusCardProps {
  tone: OrderTone;
  /** Swiggy's status text (or Delivered / Cancelled when it says so). */
  title: string;
  /** Minutes left or Swiggy's estimate. Only what was sent. */
  sub?: string | null;
  /** 0 to 100, from Swiggy. Food only: Instamart never sends one, so none is shown or made up. */
  progress?: number | null;
  /** Past tense (delivered or cancelled): no live indicators. */
  ended?: boolean;
  children?: ReactNode;
}

/** The order's current state. It shows only what Swiggy sent: no invented steps, times or percentages. */
export function StatusCard({ tone, title, sub, progress, ended, children }: StatusCardProps) {
  const icon: LucideIcon = tone === 'bad' ? CircleAlert : ended ? CircleCheck : Truck;
  return (
    <div className={styles.statusCard} aria-live="polite">
      <span className={`${styles.statusIcon} ${tone === 'bad' ? styles.bad : styles.ok}`}><Icon icon={icon} size="xl" /></span>
      <div className={styles.statusBody}>
        <p className={styles.statusBig}>{title}</p>
        {sub && <p className={styles.meta}>{sub}</p>}
        {progress != null && !ended && (
          <div className={styles.progressTrack} role="progressbar" aria-label="Order progress" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(progress)}>
            <div className={styles.progressBar} style={{ transform: `scaleX(${Math.min(100, Math.max(0, progress)) / 100})` }} />
          </div>
        )}
        {children}
      </div>
    </div>
  );
}
