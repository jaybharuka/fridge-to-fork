'use client';

import { useId, useRef, type KeyboardEvent, type ReactNode } from 'react';
import { tabKeyTarget } from '@/lib/uiLogic';
import styles from './primitives.module.css';

export interface Tab { id: string; label: ReactNode; content: ReactNode }
interface SegmentedTabsProps { tabs: Tab[]; value: string; onChange: (id: string) => void; label: string }

/** Tabs with arrow-key navigation (one tab stop), a sliding indicator and a labelled panel. */
export function SegmentedTabs({ tabs, value, onChange, label }: SegmentedTabsProps) {
  const base = useId();
  const list = useRef<HTMLDivElement>(null);
  const index = Math.max(0, tabs.findIndex(t => t.id === value));

  const onKeyDown = (e: KeyboardEvent) => {
    const next = tabKeyTarget(e.key, index, tabs.length);
    if (next === null) return;
    e.preventDefault();
    onChange(tabs[next].id);
    list.current?.querySelectorAll<HTMLButtonElement>('[role="tab"]')[next]?.focus();
  };

  return (
    <div>
      <div ref={list} role="tablist" aria-label={label} className={styles.tabs} onKeyDown={onKeyDown}>
        <span className={styles.tabIndicator} aria-hidden="true" style={{ width: `calc((100% - 2 * var(--space-1)) / ${tabs.length})`, transform: `translateX(${index * 100}%)` }} />
        {tabs.map((t, i) => (
          <button
            key={t.id} type="button" role="tab" id={`${base}-tab-${t.id}`} aria-controls={`${base}-panel`}
            aria-selected={i === index} tabIndex={i === index ? 0 : -1} onClick={() => onChange(t.id)}
          >
            {t.label}
          </button>
        ))}
      </div>
      <div role="tabpanel" id={`${base}-panel`} aria-labelledby={`${base}-tab-${tabs[index].id}`} tabIndex={0} className={styles.tabPanel}>
        {tabs[index].content}
      </div>
    </div>
  );
}
