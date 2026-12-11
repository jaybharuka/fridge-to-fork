import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';

const root = join(import.meta.dirname, '..');
const read = (p: string) => readFileSync(join(root, p), 'utf8').replace(/\r\n/g, '\n');

test('the carousel says where the videos come from and lets the player show its own branding', () => {
  const src = read('components/results/YoutubeCarousel.tsx');
  assert.match(src, /Recipe videos from YouTube/);
  assert.doesNotMatch(src, /Watch recipe video/);
  assert.match(src, /referrerPolicy="strict-origin-when-cross-origin"/);
  assert.doesNotMatch(src, /modestbranding/);
});

test('a thumbnail used as the recipe photo is named as YouTube\'s', () => {
  assert.match(read('components/results/DishHeroSection.tsx'), /Thumbnail from YouTube/);
});
