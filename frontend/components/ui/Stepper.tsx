'use client';

import { Minus, Plus } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { stepValue } from '@/lib/uiLogic';
import { Icon } from './Icon';
import styles from './primitives.module.css';

interface StepperProps {
  value: number;
  max: number;
  min?: number;
  onChange: (next: number) => void;
  /** What is being counted, for screen readers: "Malai Paneer". */
  label: string;
  /** With this set, a value of 0 shows one "Add" button that turns into the stepper. */
  addLabel?: string;
  disabled?: boolean;
}

export function Stepper({ value, max, min = 0, onChange, label, addLabel, disabled }: StepperProps) {
  const [direction, setDirection] = useState<'up' | 'down' | null>(null);
  const root = useRef<HTMLDivElement>(null);
  const pressed = useRef(false);
  const isAdd = !!addLabel && value === 0;

  // The pressed button can disappear (Add becomes the stepper, or the other way round): keep keyboard focus here.
  useEffect(() => {
    if (!pressed.current) return;
    pressed.current = false;
    const active = document.activeElement;
    if (root.current?.contains(active) && !active?.matches(':disabled')) return;
    // The last enabled button is "+" (or "Add"), so a second press never undoes the first; at the maximum it is "-".
    Array.from(root.current?.querySelectorAll<HTMLButtonElement>('button:not(:disabled)') ?? []).at(-1)?.focus();
  }, [value]);

  const step = (delta: number) => {
    pressed.current = true;
    setDirection(delta > 0 ? 'up' : 'down');
    onChange(stepValue(value, delta, min, max));
  };

  return (
    <div ref={root} className={styles.stepperSlot}>
      {isAdd ? (
        <button type="button" className={styles.add} onClick={() => step(1)} disabled={disabled} aria-label={`${addLabel} ${label}`}>{addLabel}</button>
      ) : (
        <div className={styles.stepper} role="group" aria-label={`Quantity of ${label}`}>
          <button type="button" aria-label={`Decrease quantity of ${label}`} onClick={() => step(-1)} disabled={disabled || value <= min}><Icon icon={Minus} /></button>
          <output aria-live="polite"><span key={value} data-direction={direction ?? undefined}>{value}</span></output>
          <button type="button" aria-label={`Increase quantity of ${label}`} onClick={() => step(1)} disabled={disabled || value >= max}><Icon icon={Plus} /></button>
        </div>
      )}
    </div>
  );
}
