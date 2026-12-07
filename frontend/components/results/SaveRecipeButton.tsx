'use client';

import { useState, useSyncExternalStore } from 'react';
import { Bookmark, BookmarkCheck } from 'lucide-react';
import { getSaved, getServerSaved, isSaved, removeRecipe, saveRecipe, subscribeSaved } from '@/lib/savedRecipes';
import type { ChecklistItem } from '@/lib/types';
import styles from './results.module.css';

interface SaveRecipeButtonProps {
  title: string;
  servings: number;
  checklist: ChecklistItem[];
  steps: string[];
}

/** Bookmark on the dish photo. Tapping again removes it. */
export function SaveRecipeButton({ title, servings, checklist, steps }: SaveRecipeButtonProps) {
  const saved = isSaved(useSyncExternalStore(subscribeSaved, getSaved, getServerSaved), title, servings, checklist, steps);
  const [failed, setFailed] = useState(false);
  const Icon = saved ? BookmarkCheck : Bookmark;
  return (
    <button
      type="button"
      className={styles.saveRecipe}
      aria-pressed={saved}
      onClick={() => setFailed(!(saved ? removeRecipe(title) : saveRecipe(title, servings, checklist, steps)))}
    >
      <Icon aria-hidden="true" />
      <span aria-live="polite">{failed ? "Couldn't save" : saved ? 'Saved' : 'Save'}</span>
    </button>
  );
}
