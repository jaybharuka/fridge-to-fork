'use client';

import { useCallback, useEffect, useReducer, useRef } from 'react';
import { toastQueue, type ToastAction, type ToastItem } from '@/lib/uiLogic';
import styles from './primitives.module.css';

export interface ToastData extends ToastItem { actionLabel?: string; onAction?: () => void }

const PLAIN_MS = 3000;
const ACTION_MS = 6000; // long enough to reach "Undo"

export function useToastQueue() {
  const [queue, dispatch] = useReducer((q: ToastData[], a: ToastAction<ToastData>) => toastQueue(q, a), []);
  const nextId = useRef(0);
  const push = useCallback((toast: Omit<ToastData, 'id'>) => dispatch({ type: 'push', toast: { ...toast, id: ++nextId.current } }), []);
  const dismiss = useCallback((id: number) => dispatch({ type: 'dismiss', id }), []);
  return { current: queue[0] ?? null, push, dismiss };
}

/** One toast at a time. The live region stays mounted so screen readers hear each new message. */
export function Toast({ toast, onDismiss }: { toast: ToastData | null; onDismiss: (id: number) => void }) {
  useEffect(() => {
    if (!toast) return;
    const timer = setTimeout(() => onDismiss(toast.id), toast.onAction ? ACTION_MS : PLAIN_MS);
    return () => clearTimeout(timer);
  }, [toast, onDismiss]);

  return (
    <div className={styles.toastRegion} role="status">
      {toast && (
        <div key={toast.id} className={styles.toast}>
          <span>{toast.message}</span>
          {toast.onAction && (
            <button type="button" onClick={() => { toast.onAction?.(); onDismiss(toast.id); }}>{toast.actionLabel ?? 'Undo'}</button>
          )}
        </div>
      )}
    </div>
  );
}
