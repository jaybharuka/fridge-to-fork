// Run: npm test. The order sheets cannot be rendered in Node (CSS modules), so the safety wiring is checked in the source:
// Back and every other way out is stopped while an order is placing or its outcome is "unknown". The behaviour itself is
// driven in a browser against the mock backend (Back x3 during placing and on unknown, see the Phase 2 report).
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { describe, it } from 'node:test';
import { fileURLToPath } from 'node:url';

const FRONTEND = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const read = (rel: string) => fs.readFileSync(path.join(FRONTEND, rel), 'utf8');

describe('Back button and the order sheets', () => {
  it('Sheet hands Back to the history hook with the same lock as backdrop and swipe', () => {
    assert.match(read('components/ui/Sheet.tsx'), /useBackToClose\(open, !dismissable, onClose\)/);
  });
  for (const file of ['InstamartOrderSheet', 'FoodOrderSheet']) {
    it(`${file} locks the sheet while placing or unknown, and pins its action in the footer`, () => {
      const src = read(`components/results/${file}.tsx`);
      assert.match(src, /const locked = sheetLocked\(state\.stage, state\.outcome\?\.status \?\? null\)/);
      assert.match(src, /dismissable=\{!locked\}/);
      assert.match(src, /footer=\{pickFooter \|\| reviewFooter \|\| undefined\}/);
    });
  }
  it('the hook puts the entry straight back when locked, so Back cannot walk away', () => {
    const src = read('hooks/useBackToClose.ts');
    assert.match(src, /if \(lockedRef\.current\) \{ history\.pushState\(MARK, ''\); return; \}/);
  });
});

describe('small tap targets', () => {
  it('both pickers use the 44px Stepper, not the old 32px one', () => {
    for (const f of ['InstamartPicker', 'FoodPicker']) assert.match(read(`components/results/${f}.tsx`), /<Stepper /);
    assert.doesNotMatch(read('components/results/instamart.module.css'), /^\.stepper/m);
  });
  it('Skip, Remove and the other picker actions are real 44px buttons', () => {
    assert.match(read('components/results/instamart.module.css'), /\.tapBtn \{[^}]*min-height: var\(--tap\)/);
  });
});
