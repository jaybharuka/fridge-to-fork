// Run before a release: exits 1 while /privacy or /terms is still a draft (an unfinished "[TO CONFIRM]", the draft notice, or noindex).
import { readFileSync } from 'node:fs';
import { join } from 'node:path';

const root = join(import.meta.dirname, '..');
const problems = [];
for (const page of ['app/privacy/page.tsx', 'app/terms/page.tsx']) {
  const src = readFileSync(join(root, page), 'utf8');
  const open = src.match(/\[TO CONFIRM[^\]]*\]/g) ?? [];
  if (open.length) problems.push(`${page}: ${open.length} unfinished [TO CONFIRM]`);
  if (src.includes('<LegalDraft')) problems.push(`${page}: still shows the draft notice`);
  if (/robots:\s*\{\s*index:\s*false/.test(src)) problems.push(`${page}: still noindex`);
}
if (problems.length) {
  console.error('Legal pages are not final:\n  ' + problems.join('\n  '));
  process.exit(1);
}
console.log('Legal pages are final.');
