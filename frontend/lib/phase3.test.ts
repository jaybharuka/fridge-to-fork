// Run: npm test. Phase 3 (landing, scan wait, results, failure states): what the copy and the wait screens must never claim.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { describe, it } from 'node:test';

const src = (rel: string) => readFileSync(new URL(`../${rel}`, import.meta.url), 'utf8').replace(/\r\n/g, '\n');
const strings = (file: string) => [...file.matchAll(/>([^<>{}\n]*[A-Za-z][^<>{}\n]*)</g)].map(m => m[1]).concat([...file.matchAll(/(['"`])((?:(?!\1)[^\\n]){6,})\1/g)].map(m => m[2]));

describe('landing', () => {
  it('has no repeated "Optional" badges', () => {
    for (const f of ['components/landing/Landing.tsx', 'components/landing/PhotoUploadArea.tsx', 'components/landing/PreferenceChips.tsx']) {
      assert.doesNotMatch(src(f), />\s*Optional\s*</, f);
    }
  });
  it('popular dishes use one quiet icon, not a letter per dish', () => {
    const f = src('components/landing/PopularDishes.tsx');
    assert.match(f, /UtensilsCrossed/);
    assert.doesNotMatch(f, /charAt\(0\)|\[0\]\.toUpperCase|emoji/);
  });
  it('how it works is our own words: no numbers, no em dashes, three steps', () => {
    const f = src('components/landing/HowItWorks.tsx');
    assert.equal((f.match(/title:/g) ?? []).length, 3);
    for (const line of f.split('\n').filter(l => /title:|text:/.test(l))) assert.doesNotMatch(line, /\d|—/, line);
  });
});

describe('the Connect gate', () => {
  it('says what you get after connecting, including scanning and saved recipes', () => {
    const f = src('components/auth/ConnectGate.tsx');
    assert.match(f, /Scan your fridge/);
    assert.match(f, /Save recipes/);
    assert.match(f, /Nothing is ordered until you confirm/);
  });
});

describe('the scan wait is honest', () => {
  const files = ['components/loading/LoadingOverlay.tsx', 'components/loading/PlanningProgress.tsx', 'components/loading/PhotoScanScreen.tsx', 'components/loading/usePlanningProgress.ts'];
  it('has no clock-driven bar, steps or percentage', () => {
    for (const f of files) {
      const s = src(f);
      assert.doesNotMatch(s, /easedProgress|STEP_AT_MS|scanBarPercent|role="progressbar"|aria-valuenow|LOADING_STAGES/, f);
    }
    for (const css of ['components/loading/loading.module.css', 'components/loading/planning.module.css']) {
      assert.doesNotMatch(src(css), /loadingBar|photoScanBar|barFill|Particle|\.steps\b/, css);
    }
  });
  it('never says the wait is nearly over', () => {
    for (const f of files) for (const t of strings(src(f))) assert.doesNotMatch(t, /almost|nearly|a few more seconds|just a moment/i, `${f}: ${t}`);
  });
  it('slow-wait lines come from elapsed time, with the thresholds in one place per screen', () => {
    for (const f of ['components/loading/LoadingOverlay.tsx', 'components/loading/PlanningProgress.tsx']) {
      assert.match(src(f), /SLOW_AT_MS = 20000/);
      assert.match(src(f), /VERY_SLOW_AT_MS = 45000/);
    }
  });
  it('only animates transform and opacity in the wait css', () => {
    assert.doesNotMatch(src('components/loading/planning.module.css'), /background-position|stroke-dashoffset|width: \$/);
  });
});

describe('results', () => {
  it('splits the ingredients into "To order" and "In your kitchen"', () => {
    const f = src('components/results/IngredientChecklistCard.tsx');
    assert.match(f, />To order </);
    assert.match(f, />In your kitchen </);
    assert.doesNotMatch(f, /rowTag|Will be ordered|ResizeObserver/);
  });
  it('the action bar labels the total "Estimated", says nothing is ordered, and is inert when hidden', () => {
    const f = src('components/results/ActionBar.tsx');
    assert.match(f, /Estimated \{formatInr\(total\)\}/);
    assert.match(f, /total !== null &&/);
    assert.match(f, /Nothing is ordered yet\./);
    assert.match(f, /inert=\{!shown\}/);
    assert.match(f, /Order missing items/);
  });
  it('the bar is hidden under every sheet and the photo scan screen', () => {
    const f = src('components/results/Results.tsx');
    assert.match(f, /barVisible = tab === 'order' && state\.awaitingChoice && fridgeVisible && !orderSheetOpen && !foodSheetOpen && !lightboxOpen/);
  });
  it('invents no delivery time', () => {
    assert.doesNotMatch(src('components/results/ChoiceCard.tsx'), /\d+ min/);
  });
  it('keeps "Powered by Swiggy" and the Food flag', () => {
    const f = src('components/results/ChoiceCard.tsx');
    assert.match(f, /Powered by <strong>Swiggy<\/strong>/);
    assert.match(f, /disabled=\{!FOOD_ORDERING_ENABLED\}/);
  });
});

describe('failure states', () => {
  it('the card is a title, one line and one action, with the icon sized by the Icon primitive', () => {
    const f = src('components/results/ScanStatusCard.tsx');
    assert.match(f, /<Icon icon=\{CircleAlert\} size="xl"/);
    assert.match(f, /<Button onClick=\{onRetry\}>Try again<\/Button>/);
  });
});

describe('screen changes', () => {
  it('are plain CSS on opacity and transform, off under reduced motion', () => {
    const css = src('app/globals.css');
    assert.match(css, /@keyframes screenIn \{ from \{ opacity: 0; transform: translateY\(12px\); \} \}/);
    assert.match(css, /\.screen-in \{ animation: screenIn [^;]*backwards; \}/);
    assert.match(css, /prefers-reduced-motion: reduce\) \{ \.screen-in \{ animation: none; \} \}/);
  });
});
