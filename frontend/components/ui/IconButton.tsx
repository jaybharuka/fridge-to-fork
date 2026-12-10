'use client';

import type { LucideIcon } from 'lucide-react';
import type { ButtonHTMLAttributes } from 'react';
import { Icon } from './Icon';
import styles from './primitives.module.css';

interface IconButtonProps extends Omit<ButtonHTMLAttributes<HTMLButtonElement>, 'type' | 'children' | 'aria-label'> {
  /** The accessible name. Required: the button has no visible text. */
  label: string;
  icon: LucideIcon;
}

export function IconButton({ label, icon, className, ...rest }: IconButtonProps) {
  return (
    <button type="button" className={[styles.iconButton, className].filter(Boolean).join(' ')} aria-label={label} {...rest}>
      <Icon icon={icon} size="md" />
    </button>
  );
}
