// Run: npm test   (node --experimental-strip-types --test lib/*.test.ts)
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { afterEach, describe, it } from 'node:test';
import { COUNT_UP_MS, countUpValue, prefersReducedMotion } from './motion.ts';

const css = (rel: string) => readFileSync(new URL(rel, import.meta.url), 'utf8').replace(/\r\n/g, '\n');
const g = globalThis as { window?: unknown };

describe('prefersReducedMotion', () => {
  afterEach(() => { delete g.window; });

  it('is false on the server (no window)', () => {
    assert.equal(prefersReducedMotion(), false);
  });
  it('is false when matchMedia is missing', () => {
    g.window = {};
    assert.equal(prefersReducedMotion(), false);
  });
  it('follows the reduce media query', () => {
    g.window = { matchMedia: (q: string) => ({ matches: q.includes('reduce') }) };
    assert.equal(prefersReducedMotion(), true);
    g.window = { matchMedia: () => ({ matches: false }) };
    assert.equal(prefersReducedMotion(), false);
  });
});

describe('countUpValue', () => {
  it('starts at 0, ends exactly on the target, and never overshoots', () => {
    assert.equal(countUpValue(0, 12), 0);
    assert.equal(countUpValue(COUNT_UP_MS, 12), 12);
    assert.equal(countUpValue(COUNT_UP_MS * 5, 12), 12);
    for (let t = 0; t <= COUNT_UP_MS; t += 10) assert.ok(countUpValue(t, 12) <= 12);
  });
  it('is monotonic', () => {
    let last = -1;
    for (let t = 0; t <= COUNT_UP_MS; t += 7) {
      const v = countUpValue(t, 9);
      assert.ok(v >= last);
      last = v;
    }
  });
  it('stays inside the 400ms results budget', () => {
    assert.ok(COUNT_UP_MS <= 400);
  });
});

// Guards on the stylesheets, so a later edit cannot quietly break the motion rules in docs/ui-defaults.md.
describe('motion rules in the stylesheets', () => {
  it('the headline glint is dark theme only, only when motion is allowed, and never hides the title otherwise', () => {
    const src = css('../components/landing/landing.module.css');
    const at = src.indexOf('animation: heroGlint');
    assert.ok(at > 0, 'heroGlint animation exists');
    const before = src.slice(0, at);
    assert.ok(before.lastIndexOf('@media (prefers-reduced-motion: no-preference)') > before.lastIndexOf('}\n}'), 'animation sits inside the no-preference media block');
    assert.ok(before.lastIndexOf('@supports') > -1);
    // the one rule that animates is scoped to the dark theme, so the light title stays static
    assert.ok(before.lastIndexOf(":global([data-theme='dark']) .heroTitle {") > before.lastIndexOf('}'), 'the animating rule is the dark-theme one');
    assert.doesNotMatch(src, /data-theme='light'\]\) \.heroTitle \{ --hero-/);
    // transparent text only ever appears together with that animation, inside the same guarded block
    assert.equal(src.split('-webkit-text-fill-color: transparent').length - 1, 1);
    assert.match(src, /animation: heroGlint[^;]*\b1 both;/, 'plays once');
  });

  it('a covered Results page pauses its endless loops and is not painted', () => {
    const tsx = readFileSync(new URL('../components/results/Results.tsx', import.meta.url), 'utf8');
    assert.match(tsx, /data-covered=\{fridgeVisible \? undefined : ''\}/, 'Results marks itself covered while the scan screen is up');
    const results = css('../components/results/results.module.css');
    assert.match(results, /:global\(\[data-covered\]\) \{ visibility: hidden; \}/);
    assert.match(results, /:global\(\[data-covered\]\) \.fridgeSummaryHeader \{ visibility: visible; \}/);
    // every endless loop in the loading UI is paused while covered
    const planning = css('../components/loading/planning.module.css');
    for (const sel of ['.ring span']) {
      assert.ok(planning.includes(`:global([data-covered]) ${sel}`), `planning: ${sel} paused while covered`);
    }
    assert.match(css('../components/results/IngredientChecklistCard.module.css'), /:global\(\[data-covered\]\) \.matchLoading \{ animation-play-state: paused; \}/);
  });

  it('the scan line animates a transform, not top, and only hints will-change while scanning', () => {
    const src = css('../components/loading/loading.module.css');
    const frames = /@keyframes photoScanSweep \{([\s\S]*?)\n\}/.exec(src)?.[1] ?? '';
    assert.match(frames, /transform: translateY\(100%\)/);
    assert.doesNotMatch(frames, /\btop:/, 'no layout property in the scan line keyframes');
    assert.match(src, /\.photoScanLine:not\(\.stopped\) \{ will-change: transform, opacity; \}/);
    assert.match(src, /@media \(prefers-reduced-motion: reduce\) \{ \.photoScanLine \{ display: none; \} \}/);
  });

  it('the scan wait lines never claim the scan is nearly done, and settle on the last line', () => {
    const src = readFileSync(new URL('../components/loading/PhotoScanScreen.tsx', import.meta.url), 'utf8');
    const list = /const PHOTO_SCAN_SUB_MESSAGES = \[([\s\S]*?)\];/.exec(src)?.[1] ?? '';
    assert.ok(list.includes('Thorough scans can take up to a minute'));
    assert.doesNotMatch(list, /almost|few more seconds|nearly|done/i);
    assert.match(src, /Math\.min\(i \+ 1, PHOTO_SCAN_SUB_MESSAGES\.length - 1\)/, 'stops on the last line instead of wrapping');
  });

  it('the results rows finish staggering within 400ms', () => {
    const src = css('../components/results/IngredientChecklistCard.module.css');
    // A duration is a literal in seconds or one of the --dur-* tokens in globals.css.
    const tokens = css('../app/globals.css');
    const ms = (v: string) => (v.startsWith('var(') ? Number(new RegExp(String.raw`${v.slice(4, -1)}:\s*(\d+)ms`).exec(tokens)?.[1]) : Number(v.replace('s', '')) * 1000);
    const run = ms(/\.rows > \.row \{ animation: rowIn (var\(--[\w-]+\)|[\d.]+s)/.exec(src)?.[1] ?? '');
    const delays = [...src.matchAll(/\.rows > \.row:nth-child\([^)]*\) \{ animation-delay: (var\(--[\w-]+\)|[\d.]+s)/g)].map(m => ms(m[1]));
    assert.ok(run > 0 && delays.length > 0);
    assert.ok(run + Math.max(...delays) <= 400 + 1e-6, `rows end at ${run + Math.max(...delays)}ms`);
    assert.match(src, /@media \(prefers-reduced-motion: reduce\) \{ \.rows > \.row \{ animation: none; \} \}/);
  });
});
