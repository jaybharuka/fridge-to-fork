// Run: npm test. Wording that must never claim more than the data says.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { describe, it } from 'node:test';
import { errorCardText } from './scanView.ts';

const src = (rel: string) => readFileSync(new URL(rel, import.meta.url), 'utf8').replace(/\r\n/g, '\n');

describe('ingredient groups', () => {
  it('the checklist is two plainly named groups with real counts, and no percentage or "ready" claim', () => {
    const card = src('../components/results/IngredientChecklistCard.tsx');
    assert.match(card, />To order </);
    assert.match(card, />In your kitchen </);
    assert.match(card, /toOrder\.length/);
    assert.match(card, /inKitchen\.length/);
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
    assert.deepEqual(errorCardText(true), { title: "The scan didn't complete", body: 'We could not finish reading your photo. Nothing was ordered. Try again, or type a dish instead.' });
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
