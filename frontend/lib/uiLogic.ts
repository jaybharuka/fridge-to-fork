// Pure logic behind components/ui, kept out of the components so node --test can reach it.

export const stepValue = (value: number, delta: number, min: number, max: number) => Math.min(max, Math.max(min, value + delta));

/** Which tab a key moves to in a tablist (WAI-ARIA tabs pattern), or null for keys the browser should handle. */
export function tabKeyTarget(key: string, index: number, count: number): number | null {
  if (key === 'ArrowRight') return (index + 1) % count;
  if (key === 'ArrowLeft') return (index - 1 + count) % count;
  if (key === 'Home') return 0;
  if (key === 'End') return count - 1;
  return null;
}

export interface ToastItem { id: number; message: string }
export type ToastAction<T extends ToastItem> = { type: 'push'; toast: T } | { type: 'dismiss'; id: number };

/** First item is the one on screen. The same message is never queued twice. */
export function toastQueue<T extends ToastItem>(queue: T[], action: ToastAction<T>): T[] {
  if (action.type === 'dismiss') return queue.filter(t => t.id !== action.id);
  return queue.some(t => t.message === action.toast.message) ? queue : [...queue, action.toast];
}

export const SWIPE_CLOSE_PX = 80;

/** How far a bottom sheet follows a finger. A pull that started with the content scrolled down is a scroll, not a drag. */
export const dragOffset = (dy: number, startScrollTop: number, dismissable: boolean) =>
  dismissable && startScrollTop <= 0 ? Math.max(0, dy) : 0;

export const dragDismisses = (dy: number, startScrollTop: number, dismissable: boolean) =>
  dragOffset(dy, startScrollTop, dismissable) > SWIPE_CLOSE_PX;

/** An order sheet that must not be closed by Back, swipe, backdrop or Escape: a request is in flight, or the outcome is
 *  "unknown" or "partial" and the user has to see it (the order may exist). Its own Close button still works. */
export const sheetLocked = (stage: string, outcomeStatus: string | null): boolean =>
  stage === 'placing' || (stage === 'done' && (outcomeStatus === 'unknown' || outcomeStatus === 'partial'));
