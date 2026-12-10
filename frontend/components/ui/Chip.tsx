'use client';

import { Check } from 'lucide-react';
import type { ReactNode } from 'react';
import { Icon } from './Icon';
import styles from './primitives.module.css';

interface ChipProps { selected: boolean; onClick: () => void; disabled?: boolean; children: ReactNode }

/** A toggle. Chosen shows as a tint, an edge and a tick, so it never rests on colour alone and orange fills stay for actions. */
export function Chip({ selected, onClick, disabled, children }: ChipProps) {
  return (
    <button type="button" className={styles.chip} aria-pressed={selected} onClick={onClick} disabled={disabled}>
      {selected && <Icon icon={Check} size="xs" />}
      {children}
    </button>
  );
}
