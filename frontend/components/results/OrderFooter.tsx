import type { ReactNode } from 'react';
import styles from './instamart.module.css';

interface OrderFooterProps {
  /** Left and right of the summary line: "2 items" / "About ₹230", or "To pay" / "₹260". */
  label: string;
  value: string;
  /** What the summary line is (the cost), so a screen reader hears it as a total rather than loose text. */
  strong?: boolean;
  /** A line under the summary that must be seen without scrolling, such as the budget state. */
  status?: ReactNode;
  /** The pay or continue button. */
  children: ReactNode;
  note?: ReactNode;
}

/** What stays pinned under a scrolling order sheet: the total, anything the user must not miss, and the one action. */
export function OrderFooter({ label, value, strong, status, children, note }: OrderFooterProps) {
  return (
    <>
      <div className={`${styles.footSummary} ${strong ? styles.footStrong : ''}`}><span>{label}</span><span>{value}</span></div>
      {status}
      {children}
      {note && <p className={styles.footNote}>{note}</p>}
    </>
  );
}
