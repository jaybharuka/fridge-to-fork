'use client';

import { useElapsed } from './usePlanningProgress';
import styles from './planning.module.css';

const SLOW_AT_MS = 20000;
const VERY_SLOW_AT_MS = 45000;

/** What the wait says, from real elapsed time only. The plan arrives in one piece, so there is no step or percentage to
 *  report; this never claims a stage it cannot know about. */
export function planningStatus(elapsedMs: number, hasPhoto: boolean): { title: string; sub: string } {
  const title = hasPhoto ? 'Planning a dish from your fridge' : 'Planning your recipe';
  if (elapsedMs >= VERY_SLOW_AT_MS) return { title, sub: "Still working. If this doesn't finish soon, you can go back and try again." };
  if (elapsedMs >= SLOW_AT_MS) return { title, sub: 'This is taking longer than usual. Still working.' };
  return { title, sub: 'This can take up to half a minute.' };
}

/** Shown on the results page while the meal plan is being written (no dish, no checklist yet): a hero-sized block with the
 *  same 220px footprint as the real DishHeroSection, so the dish fills the same space when it arrives. It unmounts the moment
 *  the real dish arrives. */
export function PlanningProgress({ hasPhoto }: { hasPhoto: boolean }) {
  const elapsed = useElapsed(true, 1000);
  const { title, sub } = planningStatus(elapsed, hasPhoto);
  return (
    <div className={styles.hero} role="status" aria-live="polite" aria-busy="true">
      <div className={styles.heroInner}>
        <div className={styles.ring} aria-hidden="true"><span /></div>
        <p className={styles.heroStatus}>{title}</p>
        <p key={sub} className={styles.heroSub}>{sub}</p>
      </div>
      <div className={styles.titleSkel} aria-hidden="true" />
      <div className={styles.metaSkel} aria-hidden="true" />
    </div>
  );
}
