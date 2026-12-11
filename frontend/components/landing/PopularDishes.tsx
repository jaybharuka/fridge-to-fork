'use client';

import { UtensilsCrossed } from 'lucide-react';
import { Icon } from '@/components/ui/Icon';
import styles from './landing.module.css';

interface PopularDishesProps {
  onSelectDish: (name: string) => void;
}

const DISHES = [
  { name: 'Butter Chicken', tag: 'North Indian' },
  { name: 'Matar Pulao', tag: 'Rice' },
  { name: 'Dal Makhani', tag: 'North Indian' },
  { name: 'Paneer Tikka', tag: 'Starter' },
  { name: 'Biryani', tag: 'Rice' },
  { name: 'Poha', tag: 'Breakfast' },
] as const;

function DishThumb() {
  return (
    <div className={styles.popularDishThumb}>
      <Icon icon={UtensilsCrossed} size="md" className={styles.popularDishIcon} />
    </div>
  );
}

// Ported from templates/index.html:1834-1880 (since retired): the quiet icon-in-a-box leads each row.
export function PopularDishes({ onSelectDish }: PopularDishesProps) {
  return (
    <div className={styles.popularDishesSection}>
      <h2 className={styles.popularDishesLabel}>Popular right now</h2>
      <ul className={styles.popularDishesGrid}>
        {DISHES.map(({ name, tag }) => (
          <li key={name}>
            <button type="button" className={styles.popularDishBtn} onClick={() => onSelectDish(name)}>
              <DishThumb />
              <span className={styles.popularDishInfo}>
                <span className={styles.popularDishName}>{name}</span>
                <span className={styles.popularDishTag}>{tag}</span>
              </span>
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}
