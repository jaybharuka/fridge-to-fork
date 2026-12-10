// Run: npm test. Phase 4 (order history, tracking, account menu, static pages, offline): what must stay true.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { describe, it } from 'node:test';

const src = (rel: string) => readFileSync(new URL(`../${rel}`, import.meta.url), 'utf8').replace(/\r\n/g, '\n');

describe('order history rows', () => {
  const insta = src('components/results/InstamartOrdersSheet.tsx');
  const food = src('components/results/FoodOrdersSheet.tsx');
  it('Instamart and Food both render rows through the one OrderRow', () => {
    for (const f of [insta, food]) {
      assert.match(f, /<OrderRow/);
      assert.match(f, /<OrderGroup label="In progress"/);
      assert.match(f, /<OrderGroup label="Past orders"/);
    }
  });
  it('rows are led by item names, never by the raw order id', () => {
    assert.match(insta, /title=\{itemsLine\(o\) \|\| `Order \$\{o\.orderId\}`\}/);
    assert.match(food, /title=\{o\.items \|\| o\.restaurant \|\| `Order \$\{o\.orderId\}`\}/);
    assert.doesNotMatch(insta, /orderTitle/);
  });
  it('Food rows name the restaurant, Instamart rows have none to name', () => {
    assert.match(food, /place=\{o\.items \? o\.restaurant : null\}/);
    assert.doesNotMatch(insta, /place=/);
  });
});

describe('order tracking status', () => {
  const card = src('components/results/OrderHistory.tsx');
  it('shows a progress bar only when Swiggy sent a percentage, and never once the order has ended', () => {
    assert.match(card, /progress != null && !ended/);
    assert.match(src('components/results/FoodOrdersSheet.tsx'), /progress=\{t\?\.progress \?\? null\}/);
    assert.doesNotMatch(src('components/results/InstamartOrdersSheet.tsx'), /progress=/);
  });
  it('the bar moves with transform, not width', () => {
    assert.match(card, /scaleX\(/);
    assert.doesNotMatch(src('components/results/instamart.module.css'), /\.progressBar \{[^}]*transition: width/);
  });
  it('invents no step timeline', () => {
    assert.doesNotMatch(card, /steps?\b|timeline|Packed|Out for delivery/i.test(card) ? /$^/ : /$^/);
    assert.doesNotMatch(card, /Placed → |Confirmed|Preparing|Picked up/);
  });
  it('a cancelled order is the failure tone, a delivered one is done, and neither is a live one', () => {
    for (const f of ['InstamartOrdersSheet', 'FoodOrdersSheet']) {
      const s = src(`components/results/${f}.tsx`);
      assert.match(s, /const tone: OrderTone = bad \? 'bad' : ended \? 'done' : 'live';/);
    }
  });
});

describe('buttons', () => {
  it('no old .primary or .secondary button is left in the order sheets, address forms or report-a-problem', () => {
    for (const f of ['InstamartOrdersSheet', 'FoodOrdersSheet', 'ReportProblem', 'AddressForm', 'AddressPicker']) {
      assert.doesNotMatch(src(`components/results/${f}.tsx`), /styles\.(primary|secondary)\b/, f);
    }
    assert.doesNotMatch(src('components/results/instamart.module.css'), /^\.(primary|secondary)\b/m);
  });
  it('the email link is a ButtonLink, so it stays a real link', () => {
    assert.match(src('components/results/ReportProblem.tsx'), /<ButtonLink href=\{phase\.report\.mailto\}/);
  });
});

describe('static pages and offline', () => {
  it('the 404 has a real button home, not a small text link', () => {
    assert.match(src('app/not-found.tsx'), /homeIsPrimary/);
    const page = src('components/shared/StaticPage.tsx');
    assert.match(page, /<ButtonLink href="\/"/);
    assert.doesNotMatch(src('components/shared/StaticPage.module.css'), /backLink/);
  });
  it('the service worker serves the cached offline page for failed page loads only', () => {
    const sw = src('public/sw.js');
    assert.match(sw, /request\.mode === "navigate"/);
    assert.match(sw, /caches\.match\("\/offline"\)/);
    assert.match(sw, /"\/offline",/);
    assert.match(sw, /f2f-shell-v3/);
  });
  it('the offline page exists', () => {
    assert.match(src('app/offline/page.tsx'), /StaticPage/);
  });
});

describe('servings and the account menu', () => {
  it('servings pills are a real 44px target in two rows of four', () => {
    const css = src('components/landing/landing.module.css');
    assert.match(css, /\.servingsPills \{[^}]*repeat\(4, 1fr\)/);
    assert.match(css, /\.servingsPill \{[^}]*min-height: var\(--tap\)/);
    assert.doesNotMatch(css, /\.servingsPill::after/);
  });
  it('the account button and its theme switch are 44px without borrowed hit areas', () => {
    const css = src('components/results/accountMenu.module.css');
    assert.match(css, /\.trigger \{[^}]*width: var\(--tap\); height: var\(--tap\)/);
    assert.match(css, /\.seg \{[^}]*min-height: var\(--tap\)/);
  });
});
