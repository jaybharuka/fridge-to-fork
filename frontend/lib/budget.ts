// Budget on the Instamart cart review. Uses only what the app already holds: the cart's "to pay" string and the options
// the picker's search returned. It never changes anything itself and has no part in checkout.

import type { InstamartCartItem, InstamartOption, InstamartSearchResult } from './instamart';

/** "₹1,250.50" -> 1250.5; null when there is no number to compare. */
export function parseRupees(value: string | null): number | null {
  const match = value?.replace(/,/g, '').match(/\d+(\.\d+)?/);
  return match ? Number(match[0]) : null;
}

export interface BudgetStatus { over: boolean; difference: number; budget: number }

export function budgetStatus(total: string | null, budgetInput: string): BudgetStatus | null {
  const budget = parseRupees(budgetInput);
  const amount = parseRupees(total);
  if (!budget || amount === null) return null;
  return { over: amount > budget, difference: Math.round(Math.abs(amount - budget) * 100) / 100, budget };
}

export interface Swap {
  ingredient: string;
  from: InstamartOption;
  to: InstamartOption;
  /** What the cart holds now (Swiggy may have capped the request): the switch asks for exactly this many. */
  quantity: number;
  /** Price difference between the two search listings times the quantity; the real total comes from the rebuilt cart. */
  saving: number;
}

/** For each item in the cart, the cheapest in-stock option its own search returned, if cheaper than the chosen one. */
export function cheaperOptions(
  cartItems: InstamartCartItem[],
  results: InstamartSearchResult[],
  choices: Record<string, { spinId: string | null; quantity: number }>,
): Swap[] {
  const inCart = new Map(cartItems.map(i => [i.spinId, i.quantity]));
  return results.flatMap(result => {
    const from = result.options.find(o => o.spinId === choices[result.ingredient]?.spinId);
    const quantity = from ? inCart.get(from.spinId) : undefined;
    if (!from || from.price === null || !quantity) return [];
    let to: InstamartOption | null = null;
    for (const o of result.options) {
      const usable = o.available && o.price !== null && !inCart.has(o.spinId) && (o.maxQuantity ?? quantity) >= quantity;
      if (usable && o.price! < (to?.price ?? from.price)) to = o;
    }
    return to ? [{ ingredient: result.ingredient, from, to, quantity, saving: Math.round((from.price - to.price!) * quantity * 100) / 100 }] : [];
  });
}
