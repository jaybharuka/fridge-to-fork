// /privacy and /terms are short pages for end users. These tests keep them final (no draft marker, no open "[TO CONFIRM]", indexable),
// keep both linked from where a visitor looks for them, keep the copy free of em dashes, and keep out details about how the app is built.
// `npm run check:legal` is the release gate.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';

const root = join(import.meta.dirname, '..');
const read = (p: string) => readFileSync(join(root, p), 'utf8').replace(/\r\n/g, '\n');
const PAGES = ['app/privacy/page.tsx', 'app/terms/page.tsx'];

for (const page of PAGES) {
  test(`${page}: final, with no open [TO CONFIRM], no draft notice and not hidden from search`, () => {
    const src = read(page);
    assert.doesNotMatch(src, /\[TO CONFIRM/);
    assert.doesNotMatch(src, /LegalDraft|robots:/);
  });

  test(`${page}: sentence-case headings, a last-updated date, the contact email of the Contact page, no em dashes`, () => {
    const src = read(page);
    for (const [, h] of src.matchAll(/<h2>([^<]+)<\/h2>/g)) {
      assert.ok(!/^[A-Z][a-z]+( [A-Z][a-z]+)+$/.test(h), `Title Case heading: ${h}`);
    }
    assert.match(src, /Last updated: \d{1,2} [A-Z][a-z]+ \d{4}/);
    const email = /CONTACT_EMAIL = '([^']+)'/.exec(read('app/contact/page.tsx'))![1];
    assert.ok(src.includes(`EMAIL = '${email}'`), 'uses the Contact page email');
    assert.ok(!src.includes('—') && !src.includes('–'), 'em or en dash');
  });

  test(`${page}: says nothing about how the app is built`, () => {
    const src = read(page);
    for (const word of ['Gemini', 'Render', 'Vercel', 'Rekognition', 'Builders Club', 'MCP', 'Fonts', 'governing law']) {
      assert.ok(!src.toLowerCase().includes(word.toLowerCase()), `mentions ${word}`);
    }
  });
}

test('privacy and terms are linked from the footer, the Connect gate and the FAQ', () => {
  for (const file of ['components/shared/Footer.tsx', 'components/auth/ConnectGate.tsx', 'app/faq/page.tsx']) {
    const src = read(file);
    assert.match(src, /href="\/privacy"/, `${file} -> /privacy`);
    assert.match(src, /href="\/terms"/, `${file} -> /terms`);
  }
});

test('the privacy page carries the YouTube API Services line with the Google Privacy Policy link, and no false promises', () => {
  const src = read('app/privacy/page.tsx');
  assert.match(src, /This app uses YouTube API Services\./);
  assert.match(src, /href="https:\/\/www\.google\.com\/policies\/privacy"/);
  assert.match(src, /We have no account or profile for you/);
  assert.doesNotMatch(src, /no cookies|never share|do not share|don&apos;t share/i);
});

test('the terms say what is required, plainly', () => {
  const src = read('app/terms/page.tsx');
  for (const phrase of ['independent project', 'not an official Swiggy product', 'Swiggy handles orders, prices, availability, delivery, payment, refunds and support',
    'can be wrong', 'You are responsible', 'provided as is', 'bound by the', 'We may change the service or these terms']) {
    assert.ok(src.replace(/\s+/g, ' ').includes(phrase), `terms lack: ${phrase}`);
  }
  assert.match(src, /href="https:\/\/www\.youtube\.com\/t\/terms"/);
});

test('the FAQ photo answer says photos go to Google and our copy is deleted', () => {
  const src = read('app/faq/page.tsx');
  assert.ok(src.includes("No. Your photos are resized on your device and sent to Google's AI to identify ingredients. We delete our temporary copy when the scan ends and don't keep them. Google handles photos under its own terms."));
  assert.doesNotMatch(src, /Rekognition/);
});

test('the check:legal gate exists and is not part of the default test run', () => {
  const pkg = JSON.parse(read('package.json'));
  assert.equal(pkg.scripts['check:legal'], 'node scripts/check-legal-final.mjs');
  assert.ok(!/check-legal/.test(pkg.scripts.test));
});
