// Run: npm test. The component gallery must never ship.
import assert from 'node:assert/strict';
import { existsSync, readFileSync } from 'node:fs';
import { describe, it } from 'node:test';

const at = (rel: string) => new URL(rel, import.meta.url);

describe('component gallery', () => {
  it('is a route in development only', () => {
    assert.equal(existsSync(at('../app/dev/ui/page.dev.tsx')), true);
    assert.equal(existsSync(at('../app/dev/ui/page.tsx')), false);
    assert.equal(existsSync(at('../app/design-system')), false, 'the old public gallery is gone');
    assert.match(readFileSync(at('../next.config.js'), 'utf8'), /NODE_ENV === 'development' \? \['dev\.tsx'\] : \[\]/);
  });
  it('is not listed in a sitemap or the service worker', () => {
    assert.equal(existsSync(at('../app/sitemap.ts')), false);
    assert.doesNotMatch(readFileSync(at('../public/sw.js'), 'utf8'), /\/dev\//);
  });
});
