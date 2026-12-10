import styles from './instamart.module.css';

/** The "Order placed" mark: a ring and a tick that draws itself once. Inline so the path can be measured by CSS (pathLength). */
export function OrderTick() {
  return (
    <svg className={`${styles.bigIcon} ${styles.ok}`} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <circle className={styles.tickRing} cx="12" cy="12" r="10" />
      <path className={styles.tickPath} d="M7.5 12.5l3 3 6-6.5" pathLength={1} />
    </svg>
  );
}
