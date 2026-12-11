// Type is set in rem so the browser's font-size setting scales it (a user who sets 20px or 24px gets bigger text, not the same text).
// This fails if a new px font-size or a fixed html font-size appears. Borders, radii, shadows and the 44px tap targets stay in px on
// purpose, and line-height stays unitless. The social preview image (app/opengraph-image.tsx) is a fixed-size picture, not page type.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, readdirSync, statSync } from 'node:fs';
import { join } from 'node:path';

const root = join(import.meta.dirname, '..');

function cssFiles(dir: string): string[] {
  return readdirSync(dir).flatMap(name => {
    const path = join(dir, name);
    if (name === 'node_modules' || name === '.next') return [];
    return statSync(path).isDirectory() ? cssFiles(path) : name.endsWith('.css') ? [path] : [];
  });
}

const files = [...cssFiles(join(root, 'app')), ...cssFiles(join(root, 'components'))];
const strip = (css: string) => css.replace(/\/\*[\s\S]*?\*\//g, '');

test('there are stylesheets to check', () => {
  assert.ok(files.length >= 15);
});

test('no font-size is set in px', () => {
  const bad = files.flatMap(f => (strip(readFileSync(f, 'utf8')).match(/font-size:\s*[0-9.]+px/g) ?? []).map(m => `${f}: ${m}`));
  assert.deepEqual(bad, []);
});

test('no font shorthand carries a px size', () => {
  const bad = files.flatMap(f => (strip(readFileSync(f, 'utf8')).match(/[^-\w]font:\s*[^;}]*[0-9.]+px/g) ?? []).map(m => `${f}: ${m}`));
  assert.deepEqual(bad, []);
});

test('the type tokens are rem and html has no fixed font-size', () => {
  const css = strip(readFileSync(join(root, 'app/globals.css'), 'utf8'));
  for (const [, name, value] of css.matchAll(/--(text-(?:xs|sm|base|md|lg|xl|2xl|3xl|4xl)):\s*([^;]+);/g)) {
    assert.match(value, /^[0-9.]+rem$/, `--${name} is ${value}`);
  }
  assert.ok(!/(^|[\s,}])html\s*(,[^{]*)?\{[^}]*font-size/.test(css), 'html sets a font-size');
  assert.ok(!/:root\s*\{[^}]*[^-]font-size/.test(css), ':root sets a font-size');
});

test('line-height is unitless or a ratio, never px, except the one 44px label in a 44px row', () => {
  const bad = files.flatMap(f => (strip(readFileSync(f, 'utf8')).match(/line-height:\s*[0-9.]+px/g) ?? []).map(m => `${f}: ${m}`));
  assert.ok(bad.length <= 1, bad.join('\n'));
});
