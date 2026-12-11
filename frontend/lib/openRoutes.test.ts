// The lookups that spend a third-party quota need the login now (backend: fix/scan-limits-and-open-routes). Source-reading, like the
// rest of this suite: each caller must send the bearer and must treat a refusal as "no result", never parse it as data.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';

const root = join(import.meta.dirname, '..');
const read = (p: string) => readFileSync(join(root, p), 'utf8').replace(/\r\n/g, '\n');

for (const [file, call] of [
  ['hooks/useYoutubeVideos.ts', '/api/youtube'],
  ['lib/dishHeroImage.ts', '/api/dish-image'],
  ['components/results/TopUpCard.tsx', '/api/ingredient-image'],
] as const) {
  test(`${file} sends the login and ignores a refusal`, () => {
    const src = read(file);
    const at = src.indexOf(call);
    assert.ok(at > 0, 'call site present');
    const near = src.slice(at, at + 400);
    assert.match(near, /headers: await authHeaders\(\)/);
    assert.match(src, /import \{ authHeaders \} from/);
    assert.match(near, /!(res|uRes)\.ok/);
  });
}
