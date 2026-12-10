'use client';

import { Check } from 'lucide-react';
import type { ChecklistItem } from '@/lib/types';
import { useProductMatches } from '@/hooks/useInstamartProducts';
import { useSelectedAddressId } from '@/lib/addressStore';
import { formatInr, topAvailable } from '@/lib/instamart';
import { keyOf, type CacheEntry } from '@/lib/searchCache';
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

// One list per answer to "what do I do about this ingredient": what to order, and what is already covered. A row's own
// state is the only thing that decides its group (checked = covered), so tapping a row moves it to the other group.
// Where a covered row came from is plain text under its quantity, not a badge.
function coveredNote(ing: ChecklistItem): string | null {
  if (ing.foundInFridge) return 'In your fridge photo';
  if (ing.isStaple) return 'Kitchen staple';
  return null;
}

export function IngredientChecklistCard({ checklist, toggleChecklistItem, onOpenProduct }: IngredientChecklistCardProps) {
  const { entries } = useProductMatches(useSelectedAddressId());
  if (!checklist.length) return null;

  // Indexes into the full list: toggling and keys must keep using the original index.
  const indexed = checklist.map((ing, idx) => ({ ing, idx }));
  const toOrder = indexed.filter(r => !r.ing.checked);
  const inKitchen = indexed.filter(r => r.ing.checked);

  const renderRow = ({ ing, idx }: { ing: ChecklistItem; idx: number }) => {
    const note = ing.checked ? coveredNote(ing) : null;
    return (
      <li key={idx} className={`${styles.row} ${ing.checked ? styles.checked : ''}`}>
        <div
          className={styles.rowMain}
          role="button"
          tabIndex={0}
          aria-pressed={ing.checked}
          aria-label={`${ing.name}, ${ing.checked ? 'in your kitchen' : 'to order'}. Double tap to move it.`}
          onClick={() => toggleChecklistItem(idx)}
          onKeyDown={e => {
            if (e.key === 'Enter' || e.key === ' ') {
              e.preventDefault();
              toggleChecklistItem(idx);
            }
          }}
        >
          <span className={styles.rowCheckbox}>{ing.checked && <Check />}</span>
          <div className={styles.rowInfo}>
            <div className={styles.rowName}>{ing.name}</div>
            <div className={styles.rowQty}>{[ing.quantity, note].filter(Boolean).join(' · ')}</div>
          </div>
        </div>
        {!ing.checked && <ProductMatch ingredient={ing.name} entry={entries.get(keyOf(ing.name))} onOpen={() => onOpenProduct(ing.name)} />}
      </li>
    );
  };

  return (
    <div className={styles.groups}>
      <section aria-labelledby="group-to-order">
        <h2 id="group-to-order" className={styles.groupHead}>To order <span className={styles.groupCount}>{toOrder.length}</span></h2>
        {toOrder.length > 0 ? (
          <ul className={styles.rows}>{toOrder.map(renderRow)}</ul>
        ) : (
          <p className={styles.groupEmpty}>Nothing to order. Your kitchen has it all.</p>
        )}
      </section>
      <section aria-labelledby="group-in-kitchen">
        <h2 id="group-in-kitchen" className={styles.groupHead}>In your kitchen <span className={styles.groupCount}>{inKitchen.length}</span></h2>
        {inKitchen.length > 0 ? (
          <ul className={styles.rows}>{inKitchen.map(renderRow)}</ul>
        ) : (
          <p className={styles.groupEmpty}>Nothing marked as in your kitchen.</p>
        )}
      </section>
      <p className={styles.hint}>Tap an ingredient to move it between the two lists.</p>
    </div>
  );
}
