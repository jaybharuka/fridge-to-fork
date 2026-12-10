// Run: npm test. Logic behind the primitives in components/ui. Visuals are checked in /dev/ui, not here.
import assert from 'node:assert/strict';
import { describe, it } from 'node:test';
import { dragOffset, dragDismisses, sheetLocked, stepValue, tabKeyTarget, toastQueue, SWIPE_CLOSE_PX } from './uiLogic.ts';

describe('stepper bounds', () => {
  it('stays between min and max', () => {
    assert.equal(stepValue(1, 1, 0, 5), 2);
    assert.equal(stepValue(5, 1, 0, 5), 5);
    assert.equal(stepValue(0, -1, 0, 5), 0);
    assert.equal(stepValue(1, -1, 1, 5), 1);
  });
});

describe('tab keys', () => {
  it('arrows wrap, Home and End jump, other keys are left alone', () => {
    assert.equal(tabKeyTarget('ArrowRight', 0, 3), 1);
    assert.equal(tabKeyTarget('ArrowRight', 2, 3), 0);
    assert.equal(tabKeyTarget('ArrowLeft', 0, 3), 2);
    assert.equal(tabKeyTarget('Home', 2, 3), 0);
    assert.equal(tabKeyTarget('End', 0, 3), 2);
    assert.equal(tabKeyTarget('Tab', 0, 3), null);
  });
});

describe('toast queue', () => {
  const a = { id: 1, message: 'Removed Paneer Tikka' };
  const b = { id: 2, message: 'Removed Poha' };
  it('shows one at a time, in order', () => {
    let q = toastQueue([], { type: 'push', toast: a });
    q = toastQueue(q, { type: 'push', toast: b });
    assert.deepEqual(q.map(t => t.id), [1, 2]);
    q = toastQueue(q, { type: 'dismiss', id: 1 });
    assert.deepEqual(q.map(t => t.id), [2]);
  });
  it('does not queue the same message twice, and ignores a stale dismiss', () => {
    const q = toastQueue([a], { type: 'push', toast: { id: 3, message: a.message } });
    assert.deepEqual(q, [a]);
    assert.deepEqual(toastQueue(q, { type: 'dismiss', id: 99 }), [a]);
  });
});

describe('sheet drag', () => {
  const far = SWIPE_CLOSE_PX + 1;
  it('closes only on a long pull down that started with the content at the top', () => {
    assert.equal(dragDismisses(far, 0, true), true);
    assert.equal(dragDismisses(SWIPE_CLOSE_PX, 0, true), false);
    assert.equal(dragDismisses(-far, 0, true), false);
  });
  it('never fights scrolling inside the sheet', () => {
    assert.equal(dragDismisses(far, 1, true), false);
    assert.equal(dragOffset(far, 200, true), 0);
  });
  it('does not move or close while the sheet cannot be dismissed', () => {
    assert.equal(dragDismisses(far, 0, false), false);
    assert.equal(dragOffset(far, 0, false), 0);
  });
  it('follows the finger downwards only', () => {
    assert.equal(dragOffset(40, 0, true), 40);
    assert.equal(dragOffset(-40, 0, true), 0);
  });
});

describe('sheet lock', () => {
  it('locks while the order is being placed', () => {
    assert.equal(sheetLocked('placing', null), true);
  });
  it('locks on an outcome that says "check the Swiggy app": the order may exist', () => {
    assert.equal(sheetLocked('done', 'unknown'), true);
    assert.equal(sheetLocked('done', 'partial'), true);
  });
  it('stays open to close on every other stage and outcome', () => {
    for (const stage of ['searching', 'picking', 'building', 'reviewing', 'error']) assert.equal(sheetLocked(stage, null), false);
    for (const status of ['placed', 'failed', 'pending_payment']) assert.equal(sheetLocked('done', status), false);
  });
});
