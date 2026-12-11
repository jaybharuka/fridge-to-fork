import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, readdirSync, statSync } from 'node:fs';
import { join } from 'node:path';

const root = join(import.meta.dirname, '..');
const read = (p: string) => readFileSync(join(root, p), 'utf8').replace(/\r\n/g, '\n');
const walk = (dir: string): string[] =>
  readdirSync(join(root, dir)).flatMap(n => (statSync(join(root, `${dir}/${n}`)).isDirectory() ? walk(`${dir}/${n}`) : [`${dir}/${n}`]));

test('the recipe photo waterfall is Unsplash, then the YouTube thumbnail, then the placeholder', () => {
  const src = read('lib/dishHeroImage.ts');
  assert.match(src, /Source 1 .* Unsplash/);
  assert.match(src, /Source 2 .* YouTube recipe video thumbnail/);
  assert.doesNotMatch(src, /Source 3/);
  assert.match(src, /source: 'youtube'/);
});

test('nothing in the app calls TheMealDB (its free key is for development use only)', () => {
  for (const file of [...walk('app'), ...walk('components'), ...walk('hooks'), ...walk('lib').filter(f => !f.endsWith('.test.ts')), ...walk('public')]) {
    if (!/\.(tsx?|js|css|html)$/.test(file)) continue;
    assert.doesNotMatch(read(file), /themealdb\.com|strMealThumb/i, file);
  }
});

test('a top-up card is named by its visible text, with no label that could disagree with it', () => {
  const src = read('components/results/TopUpCard.tsx');
  assert.doesNotMatch(src, /aria-label/);
  assert.match(src, /aria-pressed=\{selected\}/);
  assert.match(src, /alt=""/);
  assert.match(src, /topupSheetEmojiFallback\} aria-hidden="true"/);
});
