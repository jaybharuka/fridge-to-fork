'use client';

import { FOOD_ORDERING_ENABLED, FOOD_UNAVAILABLE_MESSAGE } from '@/lib/features';
import { Bike } from 'lucide-react';
import { Button } from '@/components/ui/Button';
import styles from './actions.module.css';

interface ChoiceCardProps {
  recommendedMeal: string;
  reasoning: string;
  onOrderDish: () => void;
}

// Hides the reasoning for empty or internal-fallback-flavoured text, otherwise shows only the first sentence.
function isInternalReasoning(text: string): boolean {
  if (!text) return true;
  const blocked = ['fallback', 'local fallback', 'enable the live model', 'temporary'];
  const lower = text.toLowerCase();
  return blocked.some(b => lower.includes(b));
}

function firstSentence(text: string): string {
  const idx = text.indexOf('.');
  return idx === -1 ? text : text.slice(0, idx + 1);
}

/** The other way to get the dish: delivered from a restaurant. Ordering the missing groceries is the action bar's job, so
 *  this is a quiet secondary block, not a second big choice. */
export function ChoiceCard({ recommendedMeal, reasoning, onOrderDish }: ChoiceCardProps) {
  const mealName = recommendedMeal || 'this dish';
  const showReasoning = !!reasoning && !isInternalReasoning(reasoning);
  return (
    <section className={styles.food} aria-labelledby="food-option">
      <h2 id="food-option" className={styles.foodTitle}>Rather not cook?</h2>
      {showReasoning && <p className={styles.foodWhy}>{firstSentence(reasoning)}</p>}
      <Button variant="secondary" icon={<Bike />} disabled={!FOOD_ORDERING_ENABLED} onClick={onOrderDish}>
        Order the dish from Swiggy
      </Button>
      <p className={styles.foodNote}>
        {FOOD_ORDERING_ENABLED ? `Get ${mealName} delivered from a restaurant.` : FOOD_UNAVAILABLE_MESSAGE}
      </p>
      <p className={styles.attribution}>Powered by <strong>Swiggy</strong></p>
    </section>
  );
}
