import type { ChecklistItem } from '@/lib/types';

// Direct ports of templates/index.html:3720-3724 (toggleRecipeItem's "missing" filter, generalized here as
// getItemsToOrder for reuse by ChoiceCard/InstamartOrderSheet).
// escapeHtml calls in the original are dropped since React auto-escapes
// text content — these functions return plain strings for React to render
// as text nodes, not dangerouslySetInnerHTML.

export function getItemsToOrder(checklist: ChecklistItem[]): ChecklistItem[] {
  return checklist.filter(i => !i.checked);
}

export function buildMissingSummaryText(items: ChecklistItem[]): string {
  const names = items.map(i => i.name);
  if (!names.length) return 'Nothing. You have everything.';
  return names.length > 3 ? `${names.slice(0, 3).join(', ')} + ${names.length - 3} more` : names.join(', ');
}
