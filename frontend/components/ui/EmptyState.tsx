import type { ReactNode } from 'react';
import styles from './primitives.module.css';

/** Nothing here, or something failed: say so and offer the one next step. */
export function EmptyState({ title, body, action }: { title: string; body?: string; action?: ReactNode }) {
  return (
    <div className={styles.empty}>
      <h3>{title}</h3>
      {body && <p>{body}</p>}
      {action}
    </div>
  );
}
