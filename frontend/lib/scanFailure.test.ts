// Run: npm test. An outage must read as "the scan failed", never as an empty fridge or a ticked "Fridge scanned".
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { describe, it } from 'node:test';
import { initialState, reducer } from '../hooks/scanReducer.ts';
import { showsOnlyErrorCard, showsPhotoScan, showsPlanningProgress } from './scanView.ts';

const SCAN_FAILED = "The scan didn't complete. This is not your photo. Please try again in a few minutes.";
const photoScan = reducer(initialState, { type: 'SCAN_START', hasPhoto: true });

describe('a failed vision scan', () => {
  const failed = reducer(photoScan, { type: 'error', kind: 'scan_failed', message: SCAN_FAILED });

  it('is the error card with the explanation, and never an empty fridge', () => {
    assert.deepEqual(failed.scanOutcome, { kind: 'error', message: SCAN_FAILED, detail: SCAN_FAILED });
    assert.equal(failed.step1Received, false);
    assert.equal(showsPhotoScan(true, false, failed.phase, failed.step1Received), false);
    assert.equal(showsOnlyErrorCard(failed.phase, false), true);
  });

  it('shows no checklist, so nothing says "Fridge scanned"', () => {
    assert.equal(showsPlanningProgress(failed), false);
  });
});

describe('the planning checklist', () => {
  it('waits for the real fridge result in photo mode', () => {
    assert.equal(showsPlanningProgress(photoScan), false);
    assert.equal(showsPlanningProgress(reducer(photoScan, { type: 'step1', raw_description: '', ingredients: [] })), true);
  });

  it('still shows in recipe mode, and stops when planning fails', () => {
    const planning = reducer(reducer(initialState, { type: 'SCAN_START', hasPhoto: false }), { type: 'step1', raw_description: '', ingredients: [] });
    assert.equal(showsPlanningProgress(planning), true);
    const failed = reducer(planning, { type: 'error', kind: 'plan_failed', message: 'x' });
    assert.equal(showsPlanningProgress(failed), false);
    assert.equal(failed.scanOutcome?.kind === 'error' && failed.scanOutcome.detail, 'x');
  });
});

describe('other errors', () => {
  it('keep the generic card text', () => {
    const state = reducer(photoScan, { type: 'error', message: 'Unable to complete analysis.' });
    assert.equal(state.scanOutcome?.kind === 'error' && state.scanOutcome.detail, undefined);
  });

  it('the card shows the explanation with a Try again button, and the page uses the checklist rule', () => {
    const card = readFileSync(new URL('../components/results/ScanStatusCard.tsx', import.meta.url), 'utf8');
    assert.match(card, /resultsAlreadyShown && !result\.detail/);
    assert.match(card, /errorCardText\(hasPhoto, result\.detail\)/);
    assert.match(card, /Try again/);
    const results = readFileSync(new URL('../components/results/Results.tsx', import.meta.url), 'utf8');
    assert.match(results, /showsPlanningProgress\(state\) && <PlanningProgress/);
  });
});
