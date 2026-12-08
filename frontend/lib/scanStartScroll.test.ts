// Run: npm test. Starting a scan from halfway down the landing page must not open the results page at that offset
// (the sticky header and tabs then cover the progress heading). page.tsx cannot be rendered under Node, so read it.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { it } from 'node:test';

it('starting a scan scrolls to the top, once the scan really starts', () => {
  const page = readFileSync(new URL('../app/page.tsx', import.meta.url), 'utf8').replaceAll('\r\n', '\n');
  const start = page.slice(page.indexOf('const handleGetRecipe'), page.indexOf('const handleResetToLanding'));
  const guard = start.indexOf('landingAction(');
  const scroll = start.indexOf("window.scrollTo({ top: 0, behavior: 'instant' })");
  assert.ok(scroll > guard && guard > 0, 'handleGetRecipe must scroll to the top after its enabled check');
  assert.ok(scroll < start.indexOf('startScan('));
});
