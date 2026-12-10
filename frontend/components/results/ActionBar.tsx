'use client';

import { useProductMatches } from '@/hooks/useInstamartProducts';
import { useSelectedAddressId } from '@/lib/addressStore';
import { formatInr } from '@/lib/instamart';
import { estimatedTotal } from '@/lib/estimatedTotal';
import { Button } from '@/components/ui/Button';
import type { ChecklistItem } from '@/lib/types';
import styles from './actions.module.css';

interface ActionBarProps {
  /** False while a sheet, the lightbox or the photo scan screen is on top: the bar is then inert as well as hidden. */
  visible: boolean;
  itemsToOrder: ChecklistItem[];
  onOrder: () => void;
}

/** Pinned under the results: how many items are still to order, an estimate only when every one has a real price, and the
 *  one action. It orders nothing itself; the button opens the same reviewed cart as before. */
export function ActionBar({ visible, itemsToOrder, onOrder }: ActionBarProps) {
  const { entries } = useProductMatches(useSelectedAddressId());
  const total = estimatedTotal(itemsToOrder.map(i => i.name), entries);
  const shown = visible && itemsToOrder.length > 0;
  return (
    <div className={`${styles.bar} ${shown ? styles.barShown : ''}`} inert={!shown} aria-hidden={!shown}>
      <div className={styles.barInner}>
        <div className={styles.summary}>
          <strong>{itemsToOrder.length} to order</strong>
          {total !== null && <span>Estimated {formatInr(total)}</span>}
        </div>
        <Button onClick={onOrder}>Order missing items</Button>
        <p className={styles.note}>Nothing is ordered yet.</p>
      </div>
    </div>
  );
}
