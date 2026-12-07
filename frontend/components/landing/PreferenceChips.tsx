'use client';

import { useSyncExternalStore } from 'react';
import { Check } from 'lucide-react';
import {
  DIETS, getPreferences, NO_PREFERENCES, savePreferences, SPICE_LEVELS, subscribePreferences, toggleDiet, toggleSpice,
} from '@/lib/preferences';
import styles from './landing.module.css';

function Chip({ on, label, onClick }: { on: boolean; label: string; onClick: () => void }) {
  return (
    <button type="button" className={`${styles.prefChip} ${on ? styles.active : ''}`} aria-pressed={on} onClick={onClick}>
      {on && <Check aria-hidden="true" />}
      {label}
    </button>
  );
}

/** Optional diet and spice choices for the next recipe. Nothing chosen means no preference. */
export function PreferenceChips() {
  const prefs = useSyncExternalStore(subscribePreferences, getPreferences, () => NO_PREFERENCES);
  return (
    <div className={styles.prefs}>
      <div className={styles.fieldLabel}>
        <span>Food preferences</span>
        <span className={styles.optionalChip}>Optional</span>
      </div>
      <div className={styles.prefRow} role="group" aria-label="Diet">
        {DIETS.map(d => (
          <Chip key={d.value} label={d.label} on={prefs.diet.includes(d.value)} onClick={() => savePreferences(toggleDiet(prefs, d.value))} />
        ))}
      </div>
      <div className={styles.prefRow} role="group" aria-label="Spice level">
        <span className={styles.prefRowLabel}>Spice</span>
        {SPICE_LEVELS.map(s => (
          <Chip key={s} label={s[0].toUpperCase() + s.slice(1)} on={prefs.spice === s} onClick={() => savePreferences(toggleSpice(prefs, s))} />
        ))}
      </div>
      {(prefs.diet.length > 0 || prefs.spice) && (
        <p className={styles.prefHint}>
          {prefs.diet.includes('jain') ? 'Jain means vegetarian with no onion or garlic. ' : ''}
          The AI follows this, but please check the ingredients yourself.
        </p>
      )}
    </div>
  );
}
