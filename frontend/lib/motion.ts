// Motion helpers for JS-driven animation. CSS animations handle prefers-reduced-motion in their own stylesheets; this is for
// the few that run from script (the results count-up), which a CSS media query cannot switch off.

/** True when the user asked the OS for less motion. False on the server and wherever matchMedia is missing. */
export function prefersReducedMotion(): boolean {
  if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') return false;
  return window.matchMedia('(prefers-reduced-motion: reduce)').matches;
}

/** The count-up's length. Kept under the 400ms budget for results-page reveals (docs/ui-defaults.md). */
export const COUNT_UP_MS = 350;

/** The number to show `elapsedMs` into a count-up to `target` (ease-out cubic). Reaches `target` exactly at the end. */
export function countUpValue(elapsedMs: number, target: number, durationMs: number = COUNT_UP_MS): number {
  if (durationMs <= 0 || elapsedMs >= durationMs) return target;
  const progress = Math.max(0, elapsedMs) / durationMs;
  return Math.round((1 - Math.pow(1 - progress, 3)) * target);
}
