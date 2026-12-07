// Run: npm test
import assert from 'node:assert/strict';
import { beforeEach, describe, it } from 'node:test';
import { NO_PREFERENCES, preferenceFields, readPreferences, savePreferences, toggleDiet, toggleSpice } from './preferences.ts';

const store = new Map<string, string>();
(globalThis as { localStorage?: unknown }).localStorage = {
  getItem: (k: string) => store.get(k) ?? null,
  setItem: (k: string, v: string) => void store.set(k, v),
};

describe('dietary preferences', () => {
  beforeEach(() => { store.clear(); savePreferences(NO_PREFERENCES); store.clear(); });

  it('defaults to no preference and sends nothing', () => {
    assert.deepEqual(readPreferences(), NO_PREFERENCES);
    assert.deepEqual(preferenceFields(NO_PREFERENCES), {});
  });

  it('is remembered in localStorage', () => {
    savePreferences({ diet: ['veg', 'eggless'], spice: 'hot' });
    assert.deepEqual(readPreferences(), { diet: ['veg', 'eggless'], spice: 'hot' });
    assert.deepEqual(preferenceFields(readPreferences()), { diet: ['veg', 'eggless'], spice: 'hot' });
  });

  it('drops anything stored that is not a known value, and survives broken JSON', () => {
    store.set('f2f_preferences', JSON.stringify({ diet: ['veg', 'keto', 7], spice: 'volcanic' }));
    assert.deepEqual(readPreferences(), { diet: ['veg'], spice: null });
    store.set('f2f_preferences', '{not json');
    assert.deepEqual(readPreferences(), NO_PREFERENCES);
  });

  it('does not throw when storage does', () => {
    const real = globalThis.localStorage;
    (globalThis as { localStorage?: unknown }).localStorage = {
      getItem: () => { throw new Error('blocked'); },
      setItem: () => { throw new Error('blocked'); },
    };
    assert.deepEqual(readPreferences(), NO_PREFERENCES);
    assert.doesNotThrow(() => savePreferences({ diet: ['jain'], spice: null }));
    (globalThis as { localStorage?: unknown }).localStorage = real;
  });

  it('toggles a diet chip, and tapping the chosen spice level clears it', () => {
    const veg = toggleDiet(NO_PREFERENCES, 'veg');
    assert.deepEqual(veg.diet, ['veg']);
    assert.deepEqual(toggleDiet(veg, 'veg').diet, []);
    const hot = toggleSpice(veg, 'hot');
    assert.equal(hot.spice, 'hot');
    assert.equal(toggleSpice(hot, 'mild').spice, 'mild');
    assert.equal(toggleSpice(hot, 'hot').spice, null);
  });
});
