// Run: npm test
import assert from 'node:assert/strict';
import { describe, it } from 'node:test';
import { budgetStatus, cheaperOptions, parseRupees } from './budget.ts';
import type { InstamartCartItem, InstamartOption, InstamartSearchResult } from './instamart.ts';

const option = (spinId: string, price: number | null, extra: Partial<InstamartOption> = {}): InstamartOption => ({
  spinId, skuId: `sku-${spinId}`, name: spinId, brand: null, size: '200 g', price, mrp: null, imageUrl: null,
  available: true, maxQuantity: null, ...extra,
});
const inCart = (spinId: string, quantity = 1) => ({ spinId, quantity }) as InstamartCartItem;
const paneer: InstamartSearchResult = {
  ingredient: 'paneer', note: null,
  options: [option('dear', 120), option('mid', 95), option('cheap', 80), option('gone', 20, { available: false }), option('unpriced', null)],
};
const chosen = { paneer: { spinId: 'dear', quantity: 2 } };

describe('budget', () => {
  it('reads Swiggy money strings', () => {
    assert.equal(parseRupees('₹1,250.50'), 1250.5);
    assert.equal(parseRupees('Rs. 300'), 300);
    assert.equal(parseRupees('312'), 312);
    assert.equal(parseRupees(''), null);
    assert.equal(parseRupees(null), null);
    assert.equal(parseRupees('free'), null);
  });

  it('says nothing without a budget or a readable total', () => {
    assert.equal(budgetStatus('₹312', ''), null);
    assert.equal(budgetStatus('₹312', '0'), null);
    assert.equal(budgetStatus(null, '300'), null);
  });

  it('reports under budget, including exactly on it', () => {
    assert.deepEqual(budgetStatus('₹260', '300'), { over: false, difference: 40, budget: 300 });
    assert.deepEqual(budgetStatus('₹300', '300'), { over: false, difference: 0, budget: 300 });
  });

  it('reports over budget', () => {
    assert.deepEqual(budgetStatus('₹312.50', '300'), { over: true, difference: 12.5, budget: 300 });
  });

  it('suggests the cheapest in-stock priced option for each cart item', () => {
    const [swap, ...rest] = cheaperOptions([inCart('dear', 2)], [paneer], chosen);
    assert.equal(rest.length, 0);
    assert.equal(swap.ingredient, 'paneer');
    assert.equal(swap.to.spinId, 'cheap');
    assert.equal(swap.saving, 80);
    assert.equal(swap.quantity, 2);
  });

  it('suggests nothing when the cheapest is already chosen, or the item is not in the cart', () => {
    assert.deepEqual(cheaperOptions([inCart('cheap')], [paneer], { paneer: { spinId: 'cheap', quantity: 1 } }), []);
    assert.deepEqual(cheaperOptions([inCart('other')], [paneer], chosen), []);
  });

  it('takes the quantity from the cart when Swiggy capped the request', () => {
    const [swap] = cheaperOptions([inCart('dear', 2)], [paneer], { paneer: { spinId: 'dear', quantity: 5 } });
    assert.equal(swap.quantity, 2);
  });

  it('skips an option that cannot supply the quantity in the cart', () => {
    const limited = { ...paneer, options: [option('dear', 120), option('cheap', 80, { maxQuantity: 1 })] };
    assert.deepEqual(cheaperOptions([inCart('dear', 2)], [limited], chosen), []);
  });
});
