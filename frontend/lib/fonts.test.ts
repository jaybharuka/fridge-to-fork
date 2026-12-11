import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, readdirSync, statSync } from 'node:fs';
import { join } from 'node:path';

const root = join(import.meta.dirname, '..');
const read = (p: string) => readFileSync(join(root, p), 'utf8').replace(/\r\n/g, '\n');
function walk(dir: string): string[] {
  return readdirSync(join(root, dir)).flatMap(name => {
    const rel = `${dir}/${name}`;
    return statSync(join(root, rel)).isDirectory() ? walk(rel) : [rel];
  });
}

test('type is self-hosted through next/font with the weights the design uses', () => {
  const layout = read('app/layout.tsx');
  assert.match(layout, /from "next\/font\/google"/);
  assert.match(layout, /Rubik\(\{ subsets: \["latin", "latin-ext"\], weight: \["500", "600", "700", "800"\]/);
  assert.match(layout, /Nunito_Sans\(\{ subsets: \["latin", "latin-ext"\], weight: \["400", "500", "600", "700", "800"\]/);
  const css = read('app/globals.css');
  assert.match(css, /--font-heading: var\(--font-rubik\)/);
  assert.match(css, /--font-body: var\(--font-nunito-sans\)/);
});

test('no source file asks the browser to contact Google Fonts', () => {
  for (const file of [...walk('app'), ...walk('components'), ...walk('public'), ...walk('lib').filter(f => !f.endsWith('.test.ts'))]) {
    if (!/\.(tsx?|css|js|html)$/.test(file)) continue;
    const src = read(file);
    assert.doesNotMatch(src, /fonts\.googleapis\.com|fonts\.gstatic\.com/, file);
  }
});
