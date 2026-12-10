'use client';

import { useEffect, useRef } from 'react';

const MARK = { orderSheet: true };
// A sheet that closes leaves its history entry to a timer, so a sheet that opens right after it (Track order, Check my
// orders) can take the entry over instead of fighting the pending back().
let pendingPop: ReturnType<typeof setTimeout> | null = null;

/** While `active`, the phone's Back button closes the sheet instead of leaving the page. When `locked`, Back does nothing:
 *  the entry is put straight back, so Back can never walk away from a request in flight or an "unknown" outcome. */
export function useBackToClose(active: boolean, locked: boolean, onClose: () => void) {
  const lockedRef = useRef(locked);
  const closeRef = useRef(onClose);
  useEffect(() => { lockedRef.current = locked; closeRef.current = onClose; });

  useEffect(() => {
    if (!active) return;
    if (pendingPop) { clearTimeout(pendingPop); pendingPop = null; } else history.pushState(MARK, '');
    let entryGone = false; // Back already removed our entry
    const onPop = () => {
      if (lockedRef.current) { history.pushState(MARK, ''); return; }
      entryGone = true;
      closeRef.current();
    };
    window.addEventListener('popstate', onPop);
    return () => {
      window.removeEventListener('popstate', onPop);
      if (entryGone) return;
      pendingPop = setTimeout(() => { pendingPop = null; if (history.state?.orderSheet) history.back(); }, 0);
    };
  }, [active]);
}
