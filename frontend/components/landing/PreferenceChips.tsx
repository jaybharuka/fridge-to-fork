'use client';

import { useSyncExternalStore } from 'react';
import { Check, ChevronDown } from 'lucide-react';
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

const capital = (word: string) => word[0].toUpperCase() + word.slice(1);

/** Optional diet and spice choices for the next recipe. Nothing chosen means no preference. Starts closed to keep the landing
 *  short; the closed row always says what is chosen, so a remembered choice is never applied out of sight. */
export function PreferenceChips() {
  const prefs = useSyncExternalStore(subscribePreferences, getPreferences, () => NO_PREFERENCES);
  const chosen = [
    ...DIETS.filter(d => prefs.diet.includes(d.value)).map(d => d.label),
    ...(prefs.spice ? [capital(prefs.spice)] : []),
  ].join(', ');
  return (
    <div className={styles.prefs}>
      <div className={styles.fieldLabel}>
        <span id="prefs-title">Food preferences</span>
        <span className={styles.optionalChip}>Optional</span>
      </div>
      <details className={styles.prefPanel}>
        <summary className={styles.prefSummary} aria-describedby="prefs-title">
          <span className={chosen ? styles.prefChosen : undefined}>{chosen || 'Choose diet and spice level'}</span>
          <ChevronDown aria-hidden="true" />
        </summary>
        <div className={styles.prefRows}>
          <div className={styles.prefRow} role="group" aria-labelledby="prefs-diet">
            <span id="prefs-diet" className={styles.prefRowLabel}>Diet</span>
            <div className={styles.prefChips}>
              {DIETS.map(d => (
                <Chip key={d.value} label={d.label} on={prefs.diet.includes(d.value)} onClick={() => savePreferences(toggleDiet(prefs, d.value))} />
              ))}
            </div>
          </div>
          <div className={styles.prefRow} role="group" aria-labelledby="prefs-spice">
            <span id="prefs-spice" className={styles.prefRowLabel}>Spice</span>
            <div className={styles.prefChips}>
              {SPICE_LEVELS.map(s => (
                <Chip key={s} label={capital(s)} on={prefs.spice === s} onClick={() => savePreferences(toggleSpice(prefs, s))} />
              ))}
            </div>
          </div>
        </div>
      </details>
      {chosen && (
        <p className={styles.prefHint}>
          {prefs.diet.includes('jain') ? 'Jain means vegetarian with no onion or garlic. ' : ''}
          The AI follows this, but please check the ingredients yourself.
        </p>
      )}
    </div>
  );
}
