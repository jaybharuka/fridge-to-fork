// "Cook again": recipes the user bookmarked, in localStorage only. No prices and no cart data are kept: reopening one
// searches Instamart again.

import type { ChecklistItem } from './types';

export type SavedIngredient = Omit<ChecklistItem, 'estimated_price_inr'>;
export interface SavedRecipe {
  title: string;
  /** The quantities are scaled to this many people. */
  servings: number;
  ingredients: SavedIngredient[];
  /** "How to make it". Absent in entries saved before steps were kept. */
  steps?: string[];
  savedAt: string;
}

export const MAX_SAVED = 20;
const KEY = 'f2f_saved_recipes';
const EMPTY: SavedRecipe[] = [];

const same = (a: string, b: string) => a.trim().toLowerCase() === b.trim().toLowerCase();
const findSaved = (list: SavedRecipe[], title: string) => list.find(r => same(r.title, title));

export const stepsFrom = (recipe: SavedRecipe): string[] =>
  Array.isArray(recipe.steps) ? recipe.steps.filter(s => typeof s === 'string') : [];

/** The same version of a dish: same people, ingredients, quantities and steps. What is ticked off may differ. */
export function isSaved(list: SavedRecipe[], title: string, servings: number, checklist: ChecklistItem[], steps: string[] = []): boolean {
  const recipe = findSaved(list, title);
  const key = (items: { name: string; quantity: string }[], method: string[]) => JSON.stringify([items.map(i => [i.name, i.quantity]), method]);
  return !!recipe && recipe.servings === servings && key(recipe.ingredients, stepsFrom(recipe)) === key(checklist, steps);
}

export function readSaved(): SavedRecipe[] {
  try {
    const raw: unknown = JSON.parse(localStorage.getItem(KEY) ?? '[]');
    return Array.isArray(raw) ? raw.filter(r => typeof r?.title === 'string' && Array.isArray(r.ingredients)) : EMPTY;
  } catch {
    return EMPTY;
  }
}

let current: SavedRecipe[] | null = null;
const listeners = new Set<() => void>();

export const getSaved = (): SavedRecipe[] => (current ??= readSaved());
export const getServerSaved = (): SavedRecipe[] => EMPTY;

export function subscribeSaved(listener: () => void): () => void {
  listeners.add(listener);
  return () => { listeners.delete(listener); };
}

/** False when the browser would not store it, so the button never claims a save that did not happen. */
function write(next: SavedRecipe[]): boolean {
  try {
    localStorage.setItem(KEY, JSON.stringify(next));
  } catch {
    return false;
  }
  current = next;
  listeners.forEach(l => l());
  return true;
}

/** Newest first; saving the same title again replaces it; the oldest drop off past MAX_SAVED. */
export function saveRecipe(title: string, servings: number, checklist: ChecklistItem[], steps: string[] = []): boolean {
  const recipe: SavedRecipe = {
    title,
    servings,
    ingredients: checklist.map(({ name, quantity, foundInFridge, isStaple, checked }) => ({ name, quantity, foundInFridge, isStaple, checked })),
    steps,
    savedAt: new Date().toISOString(),
  };
  return write([recipe, ...readSaved().filter(r => !same(r.title, title))].slice(0, MAX_SAVED));
}

export const removeRecipe = (title: string): boolean => write(readSaved().filter(r => !same(r.title, title)));

export const checklistFrom = (recipe: SavedRecipe): ChecklistItem[] =>
  recipe.ingredients.map(i => ({ ...i, estimated_price_inr: 0 }));
