'use client';

import { Skeleton } from '@/components/ui/Skeleton';
import styles from './actions.module.css';

// Shown from step1 until step2 lands. Shaped like what replaces it: two groups, each a heading and rows of checkbox, name and
// quantity, so the real rows land where the placeholders were. Widths vary a little so it does not read as a table of clones.
const NAME_WIDTHS = ['52%', '38%', '60%', '44%'];
const QTY_WIDTHS = ['24%', '18%', '28%', '20%'];

function SkeletonGroup({ rows, headWidth }: { rows: number; headWidth: string }) {
  return (
    <div className={styles.skelGroup}>
      <div className={styles.skelHead}><Skeleton width={headWidth} height={18} /></div>
      {NAME_WIDTHS.slice(0, rows).map((w, i) => (
        <div key={i} className={styles.skelRow}>
          <Skeleton width={22} height={22} />
          <div className={styles.skelLines}>
            <Skeleton width={w} height={14} />
            <Skeleton width={QTY_WIDTHS[i]} height={11} />
          </div>
        </div>
      ))}
    </div>
  );
}

export function ChecklistSkeleton() {
  return (
    <div aria-hidden="true">
      <SkeletonGroup rows={4} headWidth="96px" />
      <SkeletonGroup rows={2} headWidth="140px" />
    </div>
  );
}
