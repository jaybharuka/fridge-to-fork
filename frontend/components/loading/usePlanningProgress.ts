'use client';

import { useEffect, useState } from 'react';

/** Milliseconds since `active` last turned true (0 while inactive). Ticks a few times a second: enough for a smooth-looking
 *  bar (the fill has its own CSS transition) without re-rendering every frame. Purely a clock: it reads nothing from the scan. */
export function useElapsed(active: boolean, tickMs = 250): number {
  const [elapsed, setElapsed] = useState(0);
  useEffect(() => {
    if (!active) return;
    const start = performance.now();
    const id = setInterval(() => setElapsed(performance.now() - start), tickMs);
    return () => {
      clearInterval(id);
      setElapsed(0);
    };
  }, [active, tickMs]);
  return elapsed;
}
