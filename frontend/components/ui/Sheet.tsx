'use client';

import { X } from 'lucide-react';
import { forwardRef, useEffect, useRef, useState, type ReactNode, type TouchEvent } from 'react';
import { useBackToClose } from '@/hooks/useBackToClose';
import { useFocusTrap } from '@/hooks/useFocusTrap';
import { dragDismisses, dragOffset } from '@/lib/uiLogic';
import { IconButton } from './IconButton';
import styles from './Sheet.module.css';

interface SheetProps {
  open: boolean;
  /** Called on backdrop click, swipe-down, or Escape. Always fires — a caller that must block closing mid-action
   *  (e.g. "don't close while placing an order") makes its own onClose a no-op for that case; the chrome itself
   *  has no opinion on when closing is allowed. */
  onClose: () => void;
  /** Fires once the close animation has actually finished and the sheet has unmounted — not on `onClose` itself,
   *  which can fire long before the sheet visually finishes closing. For a caller that resets its own flow state
   *  (cart, review, payment) only once the sheet is fully gone, so the reset is never visible mid-fade. */
  onClosed?: () => void;
  /** Accessible name for the dialog — required, since the visual title (if any) may not always be present/plain text. */
  ariaLabel: string;
  title?: ReactNode;
  subtitle?: ReactNode;
  children: ReactNode;
  /** Pinned under a body that scrolls on its own (a pay button that must stay visible). */
  footer?: ReactNode;
  /** A visible close button in the header, for people who do not swipe. */
  closeButton?: boolean;
  /** False while closing must be impossible (an order is being placed): backdrop, Escape, swipe and close button all stop. */
  dismissable?: boolean;
  /** The sheet follows the finger while being pulled down. */
  drag?: boolean;
}

const CLOSE_ANIMATION_MS = 240; // matches --dur-sheet-out

/** The one bottom-sheet chrome — extracted from the mount/visible/backdrop/panel/handle/swipe-to-close pattern the
 *  audit found independently reimplemented in InstamartOrderSheet, FoodOrderSheet, InstamartOrdersSheet and
 *  FoodOrdersSheet. Follows the light/dark toggle (confirmed decision, 2026-09): earlier sheets were hardcoded dark
 *  regardless of theme ("dish hero reasoning"); this one uses the same tokens as the rest of the page.
 *
 *  Forwards a ref to the panel element (Phase 3, 2026-09: added for InstamartOrderSheet's focusIngredient
 *  scroll-into-view, which needs to query within the sheet's own DOM) — additive, backward compatible with every
 *  existing caller that doesn't pass one. */
export const Sheet = forwardRef<HTMLDivElement, SheetProps>(function Sheet(
  { open, onClose, onClosed, ariaLabel, title, subtitle, children, footer, closeButton = false, dismissable = true, drag = false },
  ref
) {
  const [mounted, setMounted] = useState(open);
  const [visible, setVisible] = useState(false);
  const touchStart = useRef({ y: 0, scrollTop: 0 });
  const [offset, setOffset] = useState(0);
  const bodyRef = useRef<HTMLDivElement>(null);
  // Internal ref for the focus trap — kept separate from the forwarded
  // `ref` (already claimed by InstamartOrderSheet's focusIngredient
  // scroll-into-view) and merged onto the same DOM node below.
  const panelRef = useRef<HTMLDivElement>(null);
  useFocusTrap(mounted, panelRef);
  useBackToClose(open, !dismissable, onClose);
  const setPanelRef = (node: HTMLDivElement | null) => {
    (panelRef as React.MutableRefObject<HTMLDivElement | null>).current = node;
    if (typeof ref === 'function') ref(node);
    else if (ref) (ref as React.MutableRefObject<HTMLDivElement | null>).current = node;
  };

  useEffect(() => {
    if (open) {
      setMounted(true);
      setOffset(0);
      const raf = requestAnimationFrame(() => setVisible(true));
      return () => cancelAnimationFrame(raf);
    }
    setVisible(false);
    const timer = setTimeout(() => {
      setMounted(false);
      onClosed?.();
    }, CLOSE_ANIMATION_MS);
    return () => clearTimeout(timer);
    // onClosed deliberately not a dep: it's read at fire time via closure, not reactively — an unstable (inline)
    // onClosed from the caller must not restart this timer. Same intentional omission this codebase already uses
    // elsewhere for callback props (e.g. the search-start effects in *OrderSheet.tsx).
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  useEffect(() => {
    if (!mounted) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && dismissable) onClose();
    };
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, [mounted, onClose, dismissable]);

  if (!mounted) return null;

  const dismiss = () => {
    if (dismissable) onClose();
  };
  // Where the content was when the finger went down: pulling down while scrolled is a scroll, never a dismiss.
  const handleTouchStart = (e: TouchEvent<HTMLDivElement>) => {
    const scroller = footer ? bodyRef.current : panelRef.current;
    touchStart.current = { y: e.touches[0].clientY, scrollTop: scroller?.scrollTop ?? 0 };
  };
  const handleTouchMove = (e: TouchEvent<HTMLDivElement>) => {
    if (drag) setOffset(dragOffset(e.touches[0].clientY - touchStart.current.y, touchStart.current.scrollTop, dismissable));
  };
  const handleTouchEnd = (e: TouchEvent<HTMLDivElement>) => {
    setOffset(0);
    if (dragDismisses(e.changedTouches[0].clientY - touchStart.current.y, touchStart.current.scrollTop, dismissable)) onClose();
  };

  const header = (title || subtitle || closeButton) && (
    <div className={`${styles.header} ${closeButton ? styles.headerClose : ''}`}>
      <div className={styles.headerText}>
        {title && <h2 className={styles.title}>{title}</h2>}
        {subtitle && <p className={styles.subtitle}>{subtitle}</p>}
      </div>
      {closeButton && <IconButton label="Close" icon={X} onClick={dismiss} disabled={!dismissable} />}
    </div>
  );

  return (
    <div className={styles.sheet}>
      <div className={`${styles.backdrop} ${visible ? styles.visible : ''}`} onClick={dismiss} />
      <div
        ref={setPanelRef}
        className={`${styles.panel} ${footer ? styles.split : ''} ${visible ? styles.visible : ''}`}
        style={offset ? { transform: `translateX(-50%) translateY(${offset}px)`, transition: 'none' } : undefined}
        inert={!open}
        role="dialog"
        aria-label={ariaLabel}
        aria-modal="true"
        tabIndex={-1}
        onTouchStart={handleTouchStart}
        onTouchMove={handleTouchMove}
        onTouchEnd={handleTouchEnd}
        onTouchCancel={() => setOffset(0)}
      >
        <div className={styles.handle} />
        {header}
        {footer ? <div ref={bodyRef} className={styles.body}>{children}</div> : children}
        {footer && <div className={styles.footer}>{footer}</div>}
      </div>
    </div>
  );
});
