// Which screen a scan leaves on show. Pure (no React) so it is unit tested in plain Node: see scanView.test.ts.

import type { ScanState } from '../hooks/scanReducer';

/**
 * True when the scan failed before the user ever saw results: the screen must be the error card and nothing else.
 *
 * `Results` is mounted during the 'error' phase because the error card lives inside it. Without this, anything the stream
 * had already delivered (2026-10-02: a plan built on an empty fridge, "9 of 17 ingredients · 8 to order") rendered behind the
 * card, a plausible-looking order list with no fridge data behind it. When results WERE already on screen
 * (`resultsAlreadyShown`), a late error is shown as a strip above content the user has really seen, so that case is left alone.
 */
export function showsOnlyErrorCard(phase: ScanState['phase'], resultsAlreadyShown: boolean): boolean {
  return phase === 'error' && !resultsAlreadyShown;
}

/** The planning wait (PlanningProgress): only while a plan is being written and nothing has failed. In photo mode it also needs the real
 *  step1 to have arrived, so it does not show behind the photo scan screen. */
export function showsPlanningProgress(state: Pick<ScanState, 'hasPhoto' | 'step1Received' | 'awaitingChoice' | 'scanError' | 'recommendedMeal'>): boolean {
  return !state.recommendedMeal && !state.awaitingChoice && !state.scanError && (!state.hasPhoto || state.step1Received);
}

/** Whether the fridge-photo scan screen  is up: from the tap until its reveal ends. An error before step1 never
 *  sets step1Received, so the screen, gives way to the error card. */
export function showsPhotoScan(hasPhoto: boolean, revealed: boolean, phase: ScanState['phase'], step1Received: boolean): boolean {
  return hasPhoto && !revealed && (phase === 'photo-scanning' || step1Received);
}

/** What the full error card says. Without a photo nothing was scanned, so it must not say a scan failed. */
export function errorCardText(hasPhoto: boolean, detail?: string): { title: string; body: string } {
  return hasPhoto
    ? { title: "The scan didn't complete", body: detail ?? 'We could not finish reading your photo. Nothing was ordered. Try again, or type a dish instead.' }
    : { title: "We couldn't plan that dish", body: 'Please try again in a few minutes. Nothing was ordered.' };
}
