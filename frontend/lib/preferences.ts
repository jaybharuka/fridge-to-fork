// Optional dietary preferences chosen on the landing page, remembered on this device and sent with /api/scan and
// /api/replan. The backend allowlists the same values (fridge_to_fork/prompt_rules.py).

export const DIETS = [
  { value: 'veg', label: 'Veg' },
  { value: 'jain', label: 'Jain', detail: 'no onion or garlic' },
  { value: 'eggless', label: 'Eggless' },
] as const;
export const SPICE_LEVELS = ['mild', 'medium', 'hot'] as const;

export type Diet = (typeof DIETS)[number]['value'];
export type Spice = (typeof SPICE_LEVELS)[number];
export interface Preferences { diet: Diet[]; spice: Spice | null }

export const NO_PREFERENCES: Preferences = { diet: [], spice: null };
const KEY = 'f2f_preferences';

export function readPreferences(): Preferences {
  try {
    const raw = JSON.parse(localStorage.getItem(KEY) ?? 'null') as Partial<Preferences> | null;
    return {
      diet: DIETS.map(d => d.value).filter(v => Array.isArray(raw?.diet) && raw.diet.includes(v)),
      spice: SPICE_LEVELS.find(s => s === raw?.spice) ?? null,
    };
  } catch {
    return NO_PREFERENCES;
  }
}

// The in-memory copy is what requests send, so a choice still applies when storage is unavailable (private mode).
let current: Preferences | null = null;
const listeners = new Set<() => void>();

export const getPreferences = (): Preferences => (current ??= readPreferences());

export function savePreferences(next: Preferences): void {
  current = next;
  try {
    localStorage.setItem(KEY, JSON.stringify(next));
  } catch {
    /* not remembered after a reload */
  }
  listeners.forEach(l => l());
}

export function subscribePreferences(listener: () => void): () => void {
  listeners.add(listener);
  return () => { listeners.delete(listener); };
}

export const toggleDiet = (p: Preferences, diet: Diet): Preferences => ({
  ...p,
  diet: p.diet.includes(diet) ? p.diet.filter(d => d !== diet) : [...p.diet, diet],
});

export const toggleSpice = (p: Preferences, spice: Spice): Preferences => ({ ...p, spice: p.spice === spice ? null : spice });

/** What to add to a request: nothing at all when nothing is chosen. */
export function preferenceFields(p: Preferences = getPreferences()): { diet?: Diet[]; spice?: Spice } {
  return { ...(p.diet.length ? { diet: p.diet } : {}), ...(p.spice ? { spice: p.spice } : {}) };
}
