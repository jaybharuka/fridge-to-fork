import styles from './primitives.module.css';

/** A placeholder shaped like what is coming. Hidden from screen readers: announce the wait in text beside it. */
export function Skeleton({ width = '100%', height = 12 }: { width?: number | string; height?: number | string }) {
  return <span className={styles.skeleton} style={{ width, height }} aria-hidden="true" />;
}
