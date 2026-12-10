import type { ReactNode } from 'react';
import styles from './primitives.module.css';

interface ListRowProps { title: ReactNode; meta?: ReactNode; leading?: ReactNode; trailing?: ReactNode }

/** A row in a <ul>. No box of its own: rows are separated by hairlines, the page does the rest. */
export function ListRow({ title, meta, leading, trailing }: ListRowProps) {
  return (
    <li className={styles.row}>
      {leading && <div className={styles.rowLeading}>{leading}</div>}
      <div className={styles.rowText}>
        <div className={styles.rowTitle}>{title}</div>
        {meta && <div className={styles.rowMeta}>{meta}</div>}
      </div>
      {trailing && <div className={styles.rowTrailing}>{trailing}</div>}
    </li>
  );
}
