import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { parseCredit } from './unsplash.ts';

const good = {
  photographer: 'Annie Spratt',
  photographer_url: 'https://unsplash.com/@anniespratt?utm_source=fridge_to_fork&utm_medium=referral',
  photo_url: 'https://unsplash.com/photos/abc123?utm_source=fridge_to_fork&utm_medium=referral',
  unsplash_url: 'https://unsplash.com/?utm_source=fridge_to_fork&utm_medium=referral',
};
const root = join(import.meta.dirname, '..');
const read = (p: string) => readFileSync(join(root, p), 'utf8').replace(/\r\n/g, '\n');

test('a complete credit is accepted as is', () => {
  assert.deepEqual(parseCredit(good), good);
});

test('a credit missing the name or any link is refused, so such a photo is never shown', () => {
  for (const k of Object.keys(good)) assert.equal(parseCredit({ ...good, [k]: '' }), null, k);
  assert.equal(parseCredit(null), null);
  assert.equal(parseCredit(undefined), null);
  assert.equal(parseCredit('Annie'), null);
});

test('only https unsplash.com links are accepted (no javascript: or look-alike hosts)', () => {
  for (const bad of ['javascript:alert(1)', 'http://unsplash.com/x', 'https://unsplash.com.evil.example/x', 'https://evil.example/unsplash.com']) {
    assert.equal(parseCredit({ ...good, photographer_url: bad }), null, bad);
  }
});

test('every place that shows an Unsplash photo reads the credit and shows it', () => {
  const hero = read('components/results/DishHeroSection.tsx');
  assert.match(hero, /<UnsplashCredit credit=\{hero\.credit\} \/>/);
  assert.match(hero, /!swiggyVisible/, 'no credit once the Swiggy photo covers the Unsplash one');
  assert.match(read('lib/dishHeroImage.ts'), /parseCredit\(uData\.credit\)/);
  assert.match(read('components/results/TopUpCard.tsx'), /parseCredit\(data\.credit\)/);
  assert.match(read('components/landing/PopularDishes.tsx'), /<UnsplashCredits photos=/);
  assert.match(read('components/results/InstamartOrderSheet.tsx'), /<UnsplashCredits photos=/);
});

test('the credit wording is "Photo by {name} on Unsplash" and "Photos from Unsplash" with a "Photo credits" disclosure', () => {
  const src = read('components/shared/UnsplashCredit.tsx');
  assert.match(src, /Photo by\{' '\}/);
  assert.match(src, /Photos from\{' '\}/);
  assert.match(src, /<summary>Photo credits<\/summary>/);
  assert.equal(src.includes('—'), false);
});
