'use client';

import { CircleCheck } from 'lucide-react';
import type { TopUpSuggestion } from '@/lib/types';
import { getEmojiForIngredient } from '@/lib/foodEmoji';
import styles from './results.module.css';

interface TopUpCardProps {
  item: TopUpSuggestion;
  selected: boolean;
  onToggle: () => void;
}

// Ported from templates/index.html (since retired). The card shows an emoji for the ingredient (no photo).
// Click-to-add: the original vanilla app never wired a click handler on these cards; this is a genuinely new feature,
// not a preserved-behavior port. The button is named by its visible text (name and price); aria-pressed says whether
// it is chosen, and the emoji is decoration.
export function TopUpCard({ item, selected, onToggle }: TopUpCardProps) {
  return (
    <button
      type="button"
      className={`${styles.topupSheetCard} ${selected ? styles.selected : ''}`}
      onClick={onToggle}
      aria-pressed={selected}
    >
      <div className={styles.topupSheetImgWrap}>
        <div className={styles.topupSheetEmojiFallback} aria-hidden="true">{getEmojiForIngredient(item.name)}</div>
        {selected && (
          <div className={styles.topupSheetCheckBadge}>
            <CircleCheck />
          </div>
        )}
      </div>
      <div className={styles.topupSheetInfo}>
        <p className={styles.topupSheetName}>{item.name}</p>
        <p className={styles.topupSheetPrice}>~₹{item.estimated_price || 0}</p>
      </div>
    </button>
  );
}
