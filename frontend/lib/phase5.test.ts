// Run: npm test. Phase 5 (hardening): accessibility, tokens and motion rules that must stay true.
import assert from 'node:assert/strict';
import { readFileSync, readdirSync, statSync } from 'node:fs';
import { describe, it } from 'node:test';

const root = new URL('../', import.meta.url);
const src = (rel: string) => readFileSync(new URL(rel, root), 'utf8').replace(/\r\n/g, '\n');
const stripComments = (s: string) => s.replace(/\/\*[\s\S]*?\*\//g, '');

function walk(dir: string, out: string[] = []): string[] {
  for (const name of readdirSync(new URL(dir, root))) {
    if (name === 'node_modules' || name.startsWith('.')) continue;
    const rel = `${dir}${name}`;
    if (statSync(new URL(rel, root)).isDirectory()) walk(`${rel}/`, out);
    else out.push(rel);
  }
  return out;
}
const stylesheets = [...walk('app/'), ...walk('components/')].filter(f => f.endsWith('.css'));

describe('heading order', () => {
  it('a sheet title is an h2 and the outcome titles inside it are h3', () => {
    assert.match(src('components/ui/Sheet.tsx'), /<h2 className=\{styles\.title\}>/);
    for (const f of ['InstamartOrdersSheet', 'FoodOrdersSheet']) assert.match(src(`components/results/${f}.tsx`), /<h2 className=\{sheetStyles\.title\}>/);
    for (const f of ['InstamartOutcome', 'FoodOutcome', 'PaymentPending']) {
      const s = src(`components/results/${f}.tsx`);
      assert.doesNotMatch(s, /<h4/);
      assert.match(s, /<h3 className=\{styles\.outcomeTitle\}>/);
    }
  });
  it('the full-page scan failure and the recipe tab each carry the page h1', () => {
    assert.match(src('components/results/ScanStatusCard.tsx'), /resultsAlreadyShown \? <h2>\{title\}<\/h2> : <h1>\{title\}<\/h1>/);
    assert.match(src('components/results/Results.tsx'), /<h1 className="sr-only">\{dishName\}<\/h1>/);
  });
});

describe('hidden UI is inert', () => {
  it('the fridge lightbox is inert while closed', () => {
    assert.match(src('components/results/FridgeLightbox.tsx'), /inert=\{!open\}/);
  });
});

describe('names and focus', () => {
  it('the ingredient rows take their name from their visible text (label in name)', () => {
    const s = src('components/results/IngredientChecklistCard.tsx');
    assert.doesNotMatch(s, /aria-label=\{`\$\{ing\.name\}/);
    assert.match(s, /aria-describedby="checklist-hint"/);
    assert.match(s, /id="checklist-hint"/);
  });
  it('opening an orders sheet from the account menu parks focus on the button, so it comes back there', () => {
    const s = src('components/results/AccountMenu.tsx');
    assert.match(s, /function openList[\s\S]*?buttonRef\.current\?\.focus\(\);\s*setOpen\(false\)/);
  });
  it('the header logo is a real 44px target, not a borrowed hit area', () => {
    const css = src('components/results/results.module.css');
    assert.match(css, /button\.brand \{ min-height: var\(--tap\)/);
    assert.doesNotMatch(css, /button\.brand::after/);
  });
});

describe('stylesheets', () => {
  const all = stylesheets.map(f => ({ f, css: stripComments(src(f)) }));
  it('no backdrop blur anywhere (measured: it costs frames when a sheet opens)', () => {
    for (const { f, css } of all) assert.doesNotMatch(css, /backdrop-filter/, f);
  });
  it('disabled states keep their contrast: no opacity on a disabled control', () => {
    assert.doesNotMatch(stripComments(src('components/ui/primitives.module.css')), /:disabled \{[^}]*opacity/);
  });
  it('transitions and finite animations use the duration and easing tokens', () => {
    for (const { f, css } of all) {
      if (f.endsWith('globals.css')) continue;
      for (const m of css.matchAll(/(?:transition|animation)\s*:[^;{}]*;/g)) {
        if (m[0].includes('infinite')) continue; // ambient loops keep their own timing
        assert.doesNotMatch(m[0], /(?<![\w-])(ease|ease-in|ease-out|ease-in-out)(?![\w-])/, `${f}: ${m[0]}`);
        assert.doesNotMatch(m[0], /(?<![\w.-])(0?\.(1|12|15|2|25|3|35))s\b/, `${f}: ${m[0]}`);
      }
    }
  });
  it('the brand orange and white are tokens, not literals', () => {
    for (const { f, css } of all) {
      if (f.endsWith('globals.css')) continue;
      assert.doesNotMatch(css, /#fc8019\b/i, f);
      assert.doesNotMatch(css, /#(?:fff|ffffff)\b/i, f);
    }
  });
});

// WCAG contrast of the theme tokens, computed from app/globals.css so a later edit cannot quietly break it.
describe('colour contrast of the tokens', () => {
  const css = src('app/globals.css');
  const block = (sel: string) => {
    const i = css.indexOf(sel);
    const j = css.indexOf('{', i);
    let depth = 1;
    let k = j + 1;
    while (depth) { depth += (css[k] === '{' ? 1 : 0) - (css[k] === '}' ? 1 : 0); k++; }
    return css.slice(j + 1, k - 1);
  };
  const parse = (b: string) => Object.fromEntries([...b.matchAll(/(--[\w-]+)\s*:\s*([^;]+);/g)].map(m => [m[1], m[2].trim()]));
  const light = parse(block(':root'));
  const dark = { ...light, ...parse(block('[data-theme="dark"]')) };
  type Tokens = Record<string, string>;
  const resolve = (t: Tokens, v: string): string => {
    const name = t[v] ? v : null;
    const val = name ? t[name] : v;
    const m = /^var\((--[\w-]+)\)$/.exec(val);
    return m ? resolve(t, m[1]) : val;
  };
  const rgb = (v: string, over?: number[]): number[] => {
    if (v.startsWith('#')) {
      const h = v.slice(1);
      const full = h.length === 3 ? h.split('').map(c => c + c).join('') : h;
      return [0, 2, 4].map(i => parseInt(full.slice(i, i + 2), 16));
    }
    const p = /rgba?\(([^)]*)\)/.exec(v)![1].split(',').map(Number);
    return p.length === 4 && over ? [0, 1, 2].map(i => p[i] * p[3] + over[i] * (1 - p[3])) : p.slice(0, 3);
  };
  const lum = (c: number[]) => {
    const f = (x: number) => (x / 255 <= 0.03928 ? x / 255 / 12.92 : ((x / 255 + 0.055) / 1.055) ** 2.4);
    return 0.2126 * f(c[0]) + 0.7152 * f(c[1]) + 0.0722 * f(c[2]);
  };
  const ratio = (a: number[], b: number[]) => (Math.max(lum(a), lum(b)) + 0.05) / (Math.min(lum(a), lum(b)) + 0.05);
  const pairs: Array<[string, string, number]> = [
    ['--text-primary', '--bg', 4.5], ['--text-secondary', '--bg', 4.5], ['--text-muted', '--bg', 4.5], ['--text-muted', '--bg-card', 4.5], ['--text-muted', '--bg-secondary', 4.5],
    ['--accent-text', '--bg', 4.5], ['--accent-text', '--orange-light', 4.5], ['--success-text', '--success-tint', 4.5], ['--warn-text', '--warn-tint', 4.5], ['--red-text', '--red-tint', 4.5],
    ['--on-accent', '--orange', 4.5], ['--on-accent', '--orange-dark', 4.5], ['--bg', '--text-primary', 4.5], ['--toast-action', '--text-primary', 4.5],
    ['--border-control', '--bg', 3], ['--border-control', '--bg-card', 3], ['--focus-ring', '--bg', 3], ['--focus-ring', '--bg-secondary', 3], ['--accent-ui', '--bg', 3],
  ];
  for (const [name, t] of [['light', light], ['dark', dark]] as Array<[string, Tokens]>) {
    it(`every text, control and focus pair passes in the ${name} theme`, () => {
      const page = rgb(resolve(t, '--bg'));
      for (const [fg, bg, need] of pairs) {
        const b = rgb(resolve(t, bg), page);
        const r = ratio(rgb(resolve(t, fg), b), b);
        assert.ok(r >= need, `${name}: ${fg} on ${bg} is ${r.toFixed(2)}, needs ${need}`);
      }
    });
  }
});

describe('the visual regression suite stays out of the default run', () => {
  it('npm test only globs lib/ and hooks/, and the suite lives under tests/visual/', () => {
    const pkg = JSON.parse(src('package.json'));
    assert.doesNotMatch(pkg.scripts.test, /visual/);
    assert.match(pkg.scripts['test:visual'] ?? '', /tests\/visual\/visual_regression\.py/);
  });
});
