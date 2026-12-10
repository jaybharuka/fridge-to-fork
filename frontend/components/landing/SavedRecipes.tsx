'use client';

import { useRef, useSyncExternalStore } from 'react';
import { Trash2 } from 'lucide-react';
import { getSaved, getServerSaved, removeRecipe, subscribeSaved, type SavedRecipe } from '@/lib/savedRecipes';
import styles from './landing.module.css';

function summary(recipe: SavedRecipe): string {
  const missing = recipe.ingredients.filter(i => !i.checked).length;
  const date = new Date(recipe.savedAt);
  const saved = Number.isNaN(date.getTime()) ? '' : ` · saved ${date.toLocaleDateString('en-IN', { day: 'numeric', month: 'short' })}`;
  return `${missing === 0 ? 'Nothing was missing' : `${missing} to buy`}${saved}`;
}

/** "Cook again": the recipes bookmarked on this device. */
export function SavedRecipes({ onOpen }: { onOpen: (recipe: SavedRecipe) => void }) {
  const saved = useSyncExternalStore(subscribeSaved, getSaved, getServerSaved);
  const heading = useRef<HTMLHeadingElement>(null);
  return (
    <section className={styles.saved} aria-labelledby="cook-again">
      <h2 id="cook-again" ref={heading} tabIndex={-1} className={styles.sectionLabel}>Cook again</h2>
      {saved.length === 0 ? (
        <p className={styles.savedEmpty}>Nothing saved yet. Tap Save on a recipe to keep it here.</p>
      ) : (
        <ul className={styles.savedList}>
          {saved.map(recipe => (
            <li key={recipe.title} className={styles.savedRow}>
              <button type="button" className={styles.savedOpen} onClick={() => onOpen(recipe)}>
                <span className={styles.savedTitle}>{recipe.title}</span>
                <span className={styles.savedMeta}>{summary(recipe)}</span>
              </button>
              <button
                type="button"
                className={styles.savedDelete}
                aria-label={`Delete ${recipe.title}`}
                // The row (and the focused button) disappears: keep keyboard users in this section.
                onClick={() => { if (removeRecipe(recipe.title)) heading.current?.focus(); }}
              >
                <Trash2 aria-hidden="true" />
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
