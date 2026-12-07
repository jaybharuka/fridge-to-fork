// Run: npm test
import assert from 'node:assert/strict';
import { beforeEach, describe, it } from 'node:test';
import { checklistFrom, isSaved, MAX_SAVED, readSaved, removeRecipe, saveRecipe, stepsFrom } from './savedRecipes.ts';
import type { ChecklistItem } from './types.ts';

const store = new Map<string, string>();
const memory = {
  getItem: (k: string) => store.get(k) ?? null,
  setItem: (k: string, v: string) => void store.set(k, v),
};
const use = (storage: unknown) => { (globalThis as { localStorage?: unknown }).localStorage = storage; };

const checklist: ChecklistItem[] = [
  { name: 'paneer', quantity: '200g', estimated_price_inr: 90, foundInFridge: false, isStaple: false, checked: false },
  { name: 'tomato', quantity: '2', estimated_price_inr: 20, foundInFridge: true, isStaple: false, checked: true },
];

describe('saved recipes', () => {
  beforeEach(() => { store.clear(); use(memory); });

  it('starts empty', () => assert.deepEqual(readSaved(), []));

  it('saves title, ingredients, have/missing and date, but no prices', () => {
    assert.equal(saveRecipe('Paneer Tikka', 3, checklist), true);
    const [saved] = readSaved();
    assert.equal(saved.title, 'Paneer Tikka');
    assert.equal(saved.servings, 3);
    assert.ok(!Number.isNaN(Date.parse(saved.savedAt)));
    assert.deepEqual(saved.ingredients.map(i => [i.name, i.checked]), [['paneer', false], ['tomato', true]]);
    assert.ok(!JSON.stringify(saved).includes('price'));
    assert.deepEqual(checklistFrom(saved).map(i => i.estimated_price_inr), [0, 0]);
  });

  it('keeps the cooking steps, so a reopened recipe is complete', () => {
    saveRecipe('Poha', 2, checklist, ['Rinse the poha.', 'Temper and mix.']);
    assert.deepEqual(stepsFrom(readSaved()[0]), ['Rinse the poha.', 'Temper and mix.']);
    assert.equal(isSaved(readSaved(), 'Poha', 2, checklist, ['Rinse the poha.', 'Temper and mix.']), true);
    assert.equal(isSaved(readSaved(), 'Poha', 2, checklist, ['Another method.']), false);
  });

  it('opens an entry saved before steps were stored, with no steps', () => {
    const old = { title: 'Old Poha', servings: 2, savedAt: '2026-12-08T00:00:00Z', ingredients: [{ name: 'poha', quantity: '1 cup', checked: false }] };
    store.set('f2f_saved_recipes', JSON.stringify([old, { ...old, title: 'Odd', steps: 'not a list' }]));
    const [first, odd] = readSaved();
    assert.deepEqual(stepsFrom(first), []);
    assert.deepEqual(stepsFrom(odd), []);
    assert.equal(checklistFrom(first).length, 1);
    assert.equal(isSaved(readSaved(), 'Old Poha', 2, checklistFrom(first), []), true);
  });

  it('replaces a recipe saved again under the same title', () => {
    saveRecipe('Poha', 2, checklist);
    saveRecipe('poha ', 4, checklist);
    assert.equal(readSaved().length, 1);
    assert.equal(readSaved()[0].servings, 4);
  });

  it('counts as saved only for the same servings and ingredients, whatever is ticked', () => {
    saveRecipe('Poha', 2, checklist);
    const ticked = checklist.map(i => ({ ...i, checked: !i.checked }));
    assert.equal(isSaved(readSaved(), 'poha', 2, ticked), true);
    assert.equal(isSaved(readSaved(), 'Poha', 6, checklist), false);
    assert.equal(isSaved(readSaved(), 'Poha', 2, checklist.slice(1)), false);
  });

  it('keeps the newest 20 and drops the oldest', () => {
    for (let i = 0; i <= MAX_SAVED; i++) saveRecipe(`Dish ${i}`, 2, checklist);
    const titles = readSaved().map(r => r.title);
    assert.equal(titles.length, 20);
    assert.equal(titles[0], 'Dish 20');
    assert.ok(!titles.includes('Dish 0'));
  });

  it('deletes one', () => {
    saveRecipe('Poha', 2, checklist);
    saveRecipe('Upma', 2, checklist);
    removeRecipe('Poha');
    assert.deepEqual(readSaved().map(r => r.title), ['Upma']);
  });

  it('ignores broken or foreign data', () => {
    store.set('f2f_saved_recipes', '{nope');
    assert.deepEqual(readSaved(), []);
    store.set('f2f_saved_recipes', JSON.stringify([null, { title: 5 }, { title: 'Ok', ingredients: [] }]));
    assert.deepEqual(readSaved().map(r => r.title), ['Ok']);
  });

  it('reports a failed save instead of pretending', () => {
    use({ getItem: () => null, setItem: () => { throw new Error('quota'); } });
    assert.equal(saveRecipe('Poha', 2, checklist), false);
  });
});
