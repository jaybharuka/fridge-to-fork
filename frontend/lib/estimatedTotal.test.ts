import { describe, it } from 'node:test';
import assert from 'node:assert/strict';
import { estimatedTotal } from './estimatedTotal.ts';

const opt = (price: number | null, available = true) => ({ price, available });
const ready = (...options: { price: number | null; available: boolean }[]) => ({ status: 'ready' as const, result: { options } });
const entries = (o: Record<string, unknown>) => new Map(Object.entries(o)) as never;

describe('estimatedTotal', () => {
  it('adds the first available product price of every item to order', () => {
    const e = entries({ onion: ready(opt(30)), rice: ready(opt(99, false), opt(120)) });
    assert.equal(estimatedTotal(['onion', 'rice'], e), 150);
  });
  it('is null (no total at all) when any item has no price yet, failed, or has no match', () => {
    assert.equal(estimatedTotal(['onion', 'rice'], entries({ onion: ready(opt(30)) })), null);
    assert.equal(estimatedTotal(['onion'], entries({ onion: { status: 'loading', result: null } })), null);
    assert.equal(estimatedTotal(['onion'], entries({ onion: { status: 'failed', result: null } })), null);
    assert.equal(estimatedTotal(['onion'], entries({ onion: ready() })), null);
    assert.equal(estimatedTotal(['onion'], entries({ onion: ready(opt(null)) })), null);
  });
  it('is null for nothing to order, never 0', () => {
    assert.equal(estimatedTotal([], entries({})), null);
  });
  it('matches names the way the product cache does (case-insensitive)', () => {
    assert.equal(estimatedTotal(['Onion'], entries({ onion: ready(opt(30)) })), 30);
  });
});
