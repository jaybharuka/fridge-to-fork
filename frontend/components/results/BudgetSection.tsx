'use client';

import { CircleAlert, CircleCheck } from 'lucide-react';
import { budgetStatus, type Swap } from '@/lib/budget';
import { formatInr } from '@/lib/instamart';
import styles from './instamart.module.css';

interface BudgetSectionProps {
  total: string | null;
  budget: string;
  swaps: Swap[];
  couponApplied: boolean;
  disabled: boolean;
  onBudgetChange: (value: string) => void;
  onSwitch: (swap: Swap) => void;
}

/** Optional budget on the cart review. It only informs: a cheaper option is used when the user taps it, never by itself. */
/** The budget state in words and an icon. Rendered in the pinned footer so it is seen without scrolling past the items. */
export function BudgetStatusLine({ total, budget }: { total: string | null; budget: string }) {
  const status = budgetStatus(total, budget);
  if (!status) return <div role="status" />;
  const Icon = status.over ? CircleAlert : CircleCheck;
  return (
    <div role="status">
      <p className={`${styles.budgetStatus} ${status.over ? styles.budgetOver : styles.budgetUnder}`}>
        <Icon aria-hidden="true" />
        <span>
          {status.over
            ? `Over budget by ${formatInr(status.difference)}`
            : status.difference === 0
              ? 'Exactly on budget'
              : `Within budget, ${formatInr(status.difference)} to spare`}
          {`. Budget ${formatInr(status.budget)}.`}
        </span>
      </p>
    </div>
  );
}

export function BudgetSection({ total, budget, swaps, couponApplied, disabled, onBudgetChange, onSwitch }: BudgetSectionProps) {
  const status = budgetStatus(total, budget);
  return (
    <section className={styles.budget} aria-label="Budget">
      <label className={styles.budgetLabel}>
        <span>Budget (optional)</span>
        <input
          className={styles.budgetInput}
          type="text"
          inputMode="numeric"
          autoComplete="off"
          placeholder="e.g. ₹300"
          value={budget}
          onChange={e => onBudgetChange(e.target.value.replace(/\D/g, '').slice(0, 6))}
        />
      </label>
      {status?.over && (
        swaps.length === 0 ? (
          <p className={styles.meta}>No cheaper option among the ones Instamart returned for these items.</p>
        ) : (
          <>
            <ul className={styles.swaps}>
              {swaps.map(swap => (
                <li key={swap.ingredient} className={styles.coupon}>
                  <div className={styles.couponBody}>
                    <p className={styles.ingredient}>{swap.ingredient}</p>
                    <p className={styles.couponTitle}>{swap.to.name}</p>
                    <p className={styles.meta}>
                      {[swap.to.size, formatInr(swap.to.price)].filter(Boolean).join(' · ')} instead of{' '}
                      {[swap.from.size, formatInr(swap.from.price)].filter(Boolean).join(' · ')}. About {formatInr(swap.saving)} less.
                    </p>
                  </div>
                  <button type="button" className={styles.couponBtn} disabled={disabled} onClick={() => onSwitch(swap)} aria-label={`Switch ${swap.ingredient} to ${swap.to.name}`}>
                    Switch
                  </button>
                </li>
              ))}
            </ul>
            <p className={styles.meta}>
              Check the pack size. Switching rebuilds your cart so you can review the new total before ordering.
              {couponApplied ? ' The applied coupon is removed, so apply it again after.' : ''}
            </p>
          </>
        )
      )}
    </section>
  );
}
