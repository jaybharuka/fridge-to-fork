'use client';

import { useCallback, useEffect, useState } from 'react';
import { UtensilsCrossed } from 'lucide-react';
import { fetchUnsplashDishImage } from '@/lib/dishHeroImage';
import type { UnsplashCredit } from '@/lib/unsplash';
import { UnsplashCredits, type CreditedPhoto } from '@/components/shared/UnsplashCredit';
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

// Module-level, so every mount of the landing page (e.g. "start over") reuses what a previous mount already found —
// these six dishes are fixed, not per-scan data, so a page-lifetime cache is enough (no need for pollution guards).
interface Thumb {
  url: string;
  credit: UnsplashCredit;
}
const imageCache = new Map<string, Thumb | null>();

/** Shows the dish photo and reports its credit upward, so the list can credit every photo it shows. */
function DishThumb({ name, onCredit }: { name: string; onCredit: (name: string, credit: UnsplashCredit) => void }) {
  const [thumb, setThumb] = useState<Thumb | null>(imageCache.get(name) ?? null);
  const url = thumb?.url ?? null;

  useEffect(() => {
    const cached = imageCache.get(name);
    if (cached) onCredit(name, cached.credit);
    if (imageCache.has(name)) return; // already resolved (found or not) by an earlier mount
    let cancelled = false;
    fetchUnsplashDishImage(name).then(found => {
      imageCache.set(name, found);
      if (cancelled || !found) return;
      setThumb(found);
      onCredit(name, found.credit);
    });
    return () => {
      cancelled = true;
    };
  }, [name, onCredit]);

  return (
    <div className={styles.popularDishThumb}>
      {url ? (
        <img src={url} alt="" className={styles.popularDishImg} />
      ) : (
        <Icon icon={UtensilsCrossed} size="md" className={styles.popularDishIcon} />
      )}
    </div>
  );
}

// Ported from templates/index.html:1834-1880; Phase 2 (2026-09) swaps the generic icon-in-a-box placeholder for a
// real photo via the same Unsplash source the recipe hero uses (fetchUnsplashDishImage), keeping the icon as the
// fallback shown until a photo resolves or if Unsplash has nothing for that name — same idiom as TopUpCard's own
// icon-then-photo swap, not a new pattern.
export function PopularDishes({ onSelectDish }: PopularDishesProps) {
  const [credits, setCredits] = useState<Record<string, UnsplashCredit>>({});
  const addCredit = useCallback((name: string, credit: UnsplashCredit) => setCredits(prev => (prev[name] === credit ? prev : { ...prev, [name]: credit })), []);
  const credited: CreditedPhoto[] = DISHES.filter(d => credits[d.name]).map(d => ({ label: d.name, credit: credits[d.name] }));
  return (
    <div className={styles.popularDishesSection}>
      <h2 className={styles.popularDishesLabel}>Popular right now</h2>
      <ul className={styles.popularDishesGrid}>
        {DISHES.map(({ name, tag }) => (
          <li key={name}>
            <button type="button" className={styles.popularDishBtn} onClick={() => onSelectDish(name)}>
              <DishThumb name={name} onCredit={addCredit} />
              <span className={styles.popularDishInfo}>
                <span className={styles.popularDishName}>{name}</span>
                <span className={styles.popularDishTag}>{tag}</span>
              </span>
            </button>
          </li>
        ))}
      </ul>
      <UnsplashCredits photos={credited} />
    </div>
  );
}
