'use client';

import { useEffect, useRef, useState, type ReactNode } from 'react';
import { Camera, CircleCheck } from 'lucide-react';
import type { ChecklistItem } from '@/lib/types';
import { buildRecipeHookText } from '@/hooks/useRecipeChecklist';
import { useProductMatches } from '@/hooks/useInstamartProducts';
import { useSelectedAddressId } from '@/lib/addressStore';
import { formatInr, topAvailable } from '@/lib/instamart';
import { keyOf, type CacheEntry } from '@/lib/searchCache';
import { COUNT_UP_MS, countUpValue, prefersReducedMotion } from '@/lib/motion';
import { Card } from '@/components/ui/Card';
import { ProductThumb } from './ProductThumb';
import styles from './IngredientChecklistCard.module.css';

interface IngredientChecklistCardProps {
  checklist: ChecklistItem[];
  toggleChecklistItem: (index: number) => void;
  /** Tapping a row's Instamart match hands off to the order sheet, focused on that item. */
  onOpenProduct: (ingredientName: string) => void;
}

// The real Instamart product Swiggy ranks first for a missing ingredient. Any
// non-answer (search failed, no match, all out of stock, still unknown) renders
// nothing, so that row is exactly the plain name + quantity it always was.
//
// Phase 3 (2026-09): dropped its own border/radius/background-card treatment — the audit flagged a card nested
// inside a row nested inside a card as visual noise. It's now a flat, tinted band within the row (still clearly a
// distinct, clickable sub-area via background + a top divider) rather than a second nested card shape. Price is
// now the loudest thing in it (var(--text-lg) bold vs. the name's smaller, lighter type) — the audit's price-
// hierarchy finding: price should stand out from surrounding metadata, not sit at the same weight/size tier.
function ProductMatch({ ingredient, entry, onOpen }: { ingredient: string; entry: CacheEntry | undefined; onOpen: () => void }) {
  if (!entry || entry.status === 'failed') return null;
  if (entry.status === 'loading') return <div className={styles.matchLoading} aria-label={`Finding ${ingredient} on Instamart`} />;
  const product = topAvailable(entry.result);
  if (!product) return null;
  const discounted = product.price !== null && product.mrp !== null && product.mrp > product.price;
  return (
    <button
      type="button"
      className={styles.match}
      aria-label={`Review ${product.name} for ${ingredient}`}
      onClick={e => { e.stopPropagation(); onOpen(); }} // don't also toggle the row's checkbox
    >
      <ProductThumb url={product.imageUrl} className={styles.matchThumb} fallbackClassName={styles.matchThumbFallback} />
      <span className={styles.matchBody}>
        <span className={styles.matchName}>{product.name}</span>
        <span className={styles.matchSub}>{[product.brand, product.size].filter(Boolean).join(' · ') || 'On Instamart'}</span>
      </span>
      {product.price !== null && (
        <span className={styles.matchPrice}>
          {formatInr(product.price)}
          {discounted && <span className={styles.matchMrp}>{formatInr(product.mrp)}</span>}
        </span>
      )}
    </button>
  );
}

// Counts a stat number up from 0 to `target` over 600ms, eased — ported
// from animateStatNumbers() (templates/index.html:3664-3678). Re-runs
// whenever `target` changes (i.e. every toggle), matching the original
// re-calling animateStatNumbers() on every buildRecipeStatsHtml() rebuild.
//
// 2026-11: 600ms -> COUNT_UP_MS (350, inside the 400ms results budget), and no counting at all under prefers-reduced-motion:
// the final number is there from the first paint (a CSS media query cannot stop a script-driven count).
function StatNumber({ target, className }: { target: number; className?: string }) {
  const reduced = prefersReducedMotion();
  const [value, setValue] = useState(reduced ? target : 0);

  useEffect(() => {
    if (reduced) return; // shown straight from `target` below: no counting, no extra render
    // (the tab-visibility safety net below is part of the animated path only)
    let raf = 0;
    const duration = COUNT_UP_MS;
    const start = performance.now();
    function tick(now: number) {
      setValue(countUpValue(now - start, target, duration));
      if (now - start < duration) raf = requestAnimationFrame(tick);
    }
    raf = requestAnimationFrame(tick);
    // Safety net — confirmed live (2026-10-01 investigation, React fiber
    // inspection on production): requestAnimationFrame can be paused
    // indefinitely by the browser (backgrounded/hidden tab), which left
    // this exact counter frozen on a STALE target forever after a dish
    // switch — the new `target` prop reached the component correctly, but
    // tick() never got a single frame to run. setTimeout still fires in a
    // backgrounded tab (throttled, not paused), so this guarantees `value`
    // reaches the correct, current `target` within `duration`ms of real
    // time regardless of whether any rAF frame ran. Also makes rapid
    // successive dish switches safe: each switch's effect cleanup clears
    // BOTH the previous rAF and its setTimeout before the next one starts
    // (React's normal effect-cleanup-before-rerun contract), so only the
    // latest target's timer can ever fire.
    const settle = setTimeout(() => setValue(target), duration);
    return () => {
      cancelAnimationFrame(raf);
      clearTimeout(settle);
    };
  }, [target, reduced]);

  return <span className={className}>{reduced ? target : value}</span>;
}

// Ported from templates/index.html:3231-3261 (renderRecipeChecklistCard
// markup), 583-664 (CSS — see IngredientChecklistCard.module.css),
// 3490-3494 (buildRecipeStatsHtml), 3680-3707 (buildRecipeRowsHtml).
//
// The scroll-fix: .rows (styles.rows) is the internally-scrollable
// container (max-height 46vh/52vh, themed thin scrollbar) — a leaf inside
// this card, which is itself a sibling of ResultTabBar/StickySummaryBar
// (Task 7, position: sticky) under the page body, not a parent or child of
// them. A short checklist that fits within max-height never overflows, so
// no scrollbar/fade appears for it.
export function IngredientChecklistCard({ checklist, toggleChecklistItem, onOpenProduct }: IngredientChecklistCardProps) {
  const { entries } = useProductMatches(useSelectedAddressId());
  const rowsRef = useRef<HTMLDivElement>(null);
  const [hasMoreBelow, setHasMoreBelow] = useState(false);

  useEffect(() => {
    const el = rowsRef.current;
    if (!el) return;
    const update = () => setHasMoreBelow(el.scrollTop + el.clientHeight < el.scrollHeight - 1);
    update();
    el.addEventListener('scroll', update);
    const ro = new ResizeObserver(update);
    ro.observe(el);
    return () => {
      el.removeEventListener('scroll', update);
      ro.disconnect();
    };
  }, [checklist.length]); // re-measure when the row count changes, matching updateRecipeRowsFade() being re-run after toggleRecipeItem()

  if (!checklist.length) return null;

  const haveCount = checklist.filter(i => i.checked).length;
  const total = checklist.length;
  const toOrderCount = total - haveCount;

  return (
    <Card padding="none" className={styles.card}>
      <div className={styles.statsRow}>
        <p className={styles.statLine}>
          You already have <StatNumber target={haveCount} /> of <StatNumber target={total} /> ingredient{total === 1 ? '' : 's'}. Just{' '}
          <StatNumber target={toOrderCount} className={styles.statZ} /> item{toOrderCount === 1 ? '' : 's'} to order.
        </p>
      </div>
      <p className={styles.hookLine}>{buildRecipeHookText(checklist)}</p>
      <p className={styles.hintLine}>
        Checked items are already covered. Uncheck anything you&apos;d like to order, or check off what you don&apos;t need.
      </p>
      <div className={`${styles.rowsWrap} ${hasMoreBelow ? styles.hasMoreBelow : ''}`}>
        <div className={styles.rows} ref={rowsRef}>
          {checklist.map((ing, idx) => {
            let tag: ReactNode = null;
            if (ing.checked) {
              if (ing.foundInFridge) {
                tag = (
                  <span className={`${styles.rowTag} ${styles.rowTagFridge}`}>
                    <Camera /> in fridge
                  </span>
                );
              } else if (ing.isStaple) {
                tag = <span className={`${styles.rowTag} ${styles.rowTagStaple}`}>Staple</span>;
              }
            } else if (ing.isStaple) {
              tag = <span className={styles.rowTagWillOrder}>Will be ordered</span>;
            }

            // ui-ux-pro-max audit, phase 2: this row was a bare onClick div —
            // unreachable and unoperable by keyboard, with no indication of
            // its checked state to a screen reader. role="button" +
            // tabIndex + the Enter/Space handler fix that (WCAG 2.1.1, a
            // Level A failure — the more serious issue). Note this does put
            // a real <button> (ProductMatch, rendered only when unchecked)
            // inside a role="button" ancestor, which strict ARIA tooling
            // flags as nested-interactive; it stays reachable and operable
            // for both mouse and keyboard either way (its own stopPropagation
            // already keeps the two from fighting), and fixing the nesting
            // itself would mean restructuring this row's DOM shape, which is
            // out of this phase's layout/spacing/polish scope.
            return (
              <div
                key={idx}
                className={`${styles.row} ${ing.checked ? styles.checked : ''} ${ing.isStaple ? styles.isStaple : ''}`}
                role="button"
                tabIndex={0}
                aria-pressed={ing.checked}
                aria-label={`${ing.name}, ${ing.checked ? 'checked off' : 'not checked off'}`}
                onClick={() => toggleChecklistItem(idx)}
                onKeyDown={e => {
                  if (e.key === 'Enter' || e.key === ' ') {
                    e.preventDefault();
                    toggleChecklistItem(idx);
                  }
                }}
              >
                <span className={styles.rowCheckbox}>{ing.checked && <CircleCheck />}</span>
                <div className={styles.rowInfo}>
                  <div className={styles.rowName}>{ing.name}</div>
                  <div className={styles.rowQty}>{ing.quantity}</div>
                  {!ing.checked && (
                    <ProductMatch ingredient={ing.name} entry={entries.get(keyOf(ing.name))} onOpen={() => onOpenProduct(ing.name)} />
                  )}
                </div>
                <div className={styles.rowRight}>{tag}</div>
              </div>
            );
          })}
        </div>
        <div className={styles.rowsFade} />
      </div>
    </Card>
  );
}
