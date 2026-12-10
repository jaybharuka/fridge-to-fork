// Run: npm test. Wording that must never claim more than the data says.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { describe, it } from 'node:test';
import { kitchenSummary } from './kitchenSummary.ts';
import { errorCardText } from './scanView.ts';

const list = (have: number, total: number) => Array.from({ length: total }, (_, i) => ({ checked: i < have }));
const src = (rel: string) => readFileSync(new URL(rel, import.meta.url), 'utf8').replace(/\r\n/g, '\n');

describe('kitchen summary', () => {
  it('states the real count, and 0 of N never reads as ready', () => {
    assert.deepEqual(kitchenSummary(list(0, 2)), { have: 0, total: 2, noun: 'ingredients', stocked: false });
    for (let total = 1; total <= 8; total++) {
      for (let have = 0; have < total; have++) {
        const s = kitchenSummary(list(have, total));
        assert.equal(s.have, have);
        assert.equal(s.total, total);
        assert.equal(s.stocked, false, `${have} of ${total} is not stocked`);
      }
    }
  });
  it('is stocked only when nothing is missing', () => {
    assert.equal(kitchenSummary(list(3, 3)).stocked, true);
    assert.equal(kitchenSummary(list(1, 1)).noun, 'ingredient');
    assert.equal(kitchenSummary([]).stocked, false);
  });
  it('no percentage or "ready" claim is left in the summary', () => {
    const card = src('../components/results/IngredientChecklistCard.tsx');
    assert.match(card, /ingredient\w*\}? in your kitchen|\{noun\} in your kitchen/);
    for (const file of [card, src('../hooks/useRecipeChecklist.ts')]) assert.doesNotMatch(file, /% ready|Almost there|You already have/);
  });
});

describe('error card text', () => {
  it('a typed dish never says a scan failed', () => {
    for (const detail of [undefined, "We couldn't plan a dish just now. Please try again in a few minutes."]) {
      assert.deepEqual(errorCardText(false, detail), { title: "We couldn't plan that dish", body: 'Please try again in a few minutes. Nothing was ordered.' });
    }
  });
  it('a photo scan keeps the scan wording and the server explanation', () => {
    assert.deepEqual(errorCardText(true), { title: 'Something went wrong', body: "The scan didn't complete. Please try again." });
    assert.equal(errorCardText(true, "We couldn't read that photo, try another").body, "We couldn't read that photo, try another");
  });
});

describe('sheet buttons and offers', () => {
  it('buttons inherit the app font', () => {
    assert.match(src('../app/globals.css'), /\nbutton \{ font: inherit; \}/);
  });
  it('unavailable offers say so instead of vanishing; an empty list stays hidden', () => {
    const coupons = src('../components/results/CouponSection.tsx');
    assert.match(coupons, /if \(!coupons\.available\) return <p[^>]*>Offers aren&apos;t available right now\.<\/p>;/);
    assert.match(coupons, /if \(coupons\.items\.length === 0\) return null;/);
  });
});
