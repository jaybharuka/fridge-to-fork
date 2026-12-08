// Run: npm test. The scan routes need a Swiggy session: a 401 must lead to the Connect screen, not an error card.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { it } from 'node:test';
import { getAuthState, rejectedByLogin } from './auth.ts';

it('a 401 disconnects (which shows the Connect screen); anything else does not', () => {
  const before = getAuthState().status;
  assert.equal(rejectedByLogin({ status: 500 }), false);
  assert.equal(getAuthState().status, before);
  assert.equal(rejectedByLogin({ status: 401 }), true);
  assert.equal(getAuthState().status, 'disconnected');
});

it('every scan and replan request sends the session and handles its refusal', () => {
  const hook = readFileSync(new URL('../hooks/useScanStream.ts', import.meta.url), 'utf8');
  const requests = hook.split('await fetch(').slice(1);
  assert.equal(requests.length, 3);
  for (const request of requests) {
    const call = request.slice(0, request.indexOf('if (!res.ok)'));
    assert.match(call, /authHeaders\(\)/);
    assert.match(call, /credentials: 'include'/);
    assert.match(call, /rejectedByLogin\(res\)/);
  }
});
