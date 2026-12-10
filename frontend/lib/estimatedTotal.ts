// The "Estimated" total on the results action bar. Pure, so it is unit tested in plain Node: see estimatedTotal.test.ts.

import type { CacheEntry } from './searchCache';

/** Sum of the first available Instamart product price for every item to order, or null unless ALL of them have one.
 *  A partial sum would read as the whole bill, so with any item unpriced (still loading, failed, no match) there is no
 *  total at all. One pack per item: the real quantity and price are only settled in the cart review. */
// Keys are lowercase, trimmed names: the same as searchCache's keyOf (not imported, so this stays runnable in plain Node).
export function estimatedTotal(names: string[], entries: ReadonlyMap<string, Pick<CacheEntry, 'status' | 'result'>>): number | null {
  if (names.length === 0) return null;
  let sum = 0;
  for (const name of names) {
    const price = entries.get(name.trim().toLowerCase())?.result?.options.find(o => o.available)?.price;
    if (price === null || price === undefined) return null;
    sum += price;
  }
  return sum;
}
