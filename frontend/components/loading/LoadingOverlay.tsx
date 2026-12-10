'use client';
import { useEffect, useState } from 'react';
import { BackButton } from '@/components/shared/BackButton';
import { useElapsed } from './usePlanningProgress';
import styles from './loading.module.css';

interface LoadingOverlayProps {
  visible: boolean;
  hasPhoto: boolean;
  headlineText: string;
  /** Leaves the request: the caller aborts it and resets to the landing screen. */
  onBack: () => void;
}

const SLOW_AT_MS = 20000;
const VERY_SLOW_AT_MS = 45000;

/** The line under the headline. It says what the request is doing, then, from real elapsed time only, that it is taking a
 *  while. It never names a stage or a percentage: nothing reports them. */
export function overlayStatus(elapsedMs: number, hasPhoto: boolean): string {
  if (elapsedMs >= VERY_SLOW_AT_MS) return "Still working. If this doesn't finish soon, you can go back and try again.";
  if (elapsedMs >= SLOW_AT_MS) return 'This is taking longer than usual. Still working.';
  return hasPhoto ? 'Reading your fridge photo' : 'Working out what you need';
}

// Full-screen state shown for recipe-only requests (and behind the fridge illustration for photo scans before
// PhotoScanScreen takes over). Fades in on show and fades out before unmounting.
export function LoadingOverlay({ visible, hasPhoto, headlineText, onBack }: LoadingOverlayProps) {
  const [shouldRender, setShouldRender] = useState(visible);
  const [shown, setShown] = useState(false);
  const elapsed = useElapsed(visible, 1000);

  useEffect(() => {
    if (visible) {
      setShouldRender(true);
      return;
    }
    setShown(false);
    const t = setTimeout(() => setShouldRender(false), 300);
    return () => clearTimeout(t);
  }, [visible]);

  // A frame later, so the mount commits opacity 0 first and the fade-in animates.
  useEffect(() => {
    if (!visible) return;
    const frame = requestAnimationFrame(() => setShown(true));
    return () => cancelAnimationFrame(frame);
  }, [visible]);

  if (!shouldRender) return null;

  return (
    <div className={`${styles.loadingOverlay} ${shown ? styles.show : ''}`}>
      <BackButton onDark onClick={onBack} label="Cancel and go back" />

      {hasPhoto && (
        <div className={styles.loadingFridgeZone} aria-hidden="true">
          <div className={styles.loadingFridge}>
            <div className={styles.loadingFridgeFreezerLine} />
            <div className={styles.loadingFridgeShelf} style={{ top: '33%' }} />
            <div className={styles.loadingFridgeShelf} style={{ top: '55%' }} />
            <div className={styles.loadingFridgeShelf} style={{ top: '75%' }} />
            <div className={styles.loadingFridgeHandle} />
            <div className={styles.loadingFridgeScanline} />
            <div className={styles.loadingFridgeDots} />
          </div>
        </div>
      )}

      <div className={styles.loadingStatusZone} role="status" aria-live="polite" aria-busy="true">
        <div className={styles.loadingRing} aria-hidden="true" />
        <div className={styles.loadingHeadline}>{headlineText}</div>
        <p key={overlayStatus(elapsed, hasPhoto)} className={styles.loadingSub}>{overlayStatus(elapsed, hasPhoto)}</p>
      </div>
    </div>
  );
}
