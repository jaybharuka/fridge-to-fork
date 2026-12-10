/** The numbers behind "N of M ingredients in your kitchen". Counts only: no percentage and no "ready" claim to get wrong. */
export function kitchenSummary(checklist: { checked: boolean }[]) {
  const total = checklist.length;
  const have = checklist.filter(i => i.checked).length;
  return { have, total, noun: total === 1 ? 'ingredient' : 'ingredients', stocked: total > 0 && have === total };
}
