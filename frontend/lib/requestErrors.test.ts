import assert from 'node:assert/strict';
import { test } from 'node:test';
import { HttpError, errorMessage } from './requestErrors.ts';

const G = 'Something went wrong. Try again.';

test('429, 503 and 413 get their own wording', () => {
  assert.match(errorMessage(new HttpError(429), G), /^You've made a lot of requests in a short time\. Please wait a few minutes and try again\.$/);
  assert.equal(errorMessage(new HttpError(503), G), "We're busy right now. Please try again in a minute.");
  assert.equal(errorMessage(new HttpError(413), G), 'That upload is too large. Try a smaller photo.');
});

test('every other status, and non-HTTP errors, keep the generic message', () => {
  for (const s of [400, 401, 404, 415, 500, 502]) assert.equal(errorMessage(new HttpError(s), G), G);
  assert.equal(errorMessage(new TypeError('Failed to fetch'), G), G);
  assert.equal(errorMessage(undefined, G), G);
});

test('app copy has no em dash', () => {
  for (const s of [429, 503, 413]) assert.ok(!errorMessage(new HttpError(s), G).includes('—'));
});
