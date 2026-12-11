'use client';

import Link from 'next/link';
import { Link2, LoaderCircle } from 'lucide-react';
import { useEffect, useState } from 'react';
import styles from './ConnectGate.module.css';

interface ConnectGateProps {
  /** Still finding out whether a Swiggy session exists (first paint / cold server). */
  checking: boolean;
  /** Fired just before navigating to Swiggy, so the caller can stash in-progress work to resume. */
  onConnectClick: () => void;
}

// Swiggy is required to use the app: real Instamart prices and ordering both
// need it. Everything behind this (dish input, Get Recipe, fridge scan) isn't
// rendered at all until a session exists, so nothing can be used around it.
export function ConnectGate({ checking, onConnectClick }: ConnectGateProps) {
  const [slow, setSlow] = useState(false);
  useEffect(() => {
    if (!checking) return;
    // The free-tier backend can take a while to wake up; say so instead of looking frozen.
    const timer = setTimeout(() => setSlow(true), 5000);
    return () => clearTimeout(timer);
  }, [checking]);

  return (
    <section className={styles.gate} aria-labelledby="connect-gate-title">
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img src="/logo-mark.png" alt="" className={styles.logo} width={56} height={56} />
      {checking ? (
        <>
          <h1 id="connect-gate-title" className={styles.title}>Fridge to Fork</h1>
          <p className={styles.body} role="status">
            <LoaderCircle className={styles.spin} aria-hidden /> Checking your Swiggy connection…
          </p>
          {slow && <p className={styles.hint}>This can take a moment while the server wakes up.</p>}
        </>
      ) : (
        <>
          <h1 id="connect-gate-title" className={styles.title}>Connect Swiggy to start cooking</h1>
          <p className={styles.body}>Once you are connected you can:</p>
          <ul className={styles.perks}>
            <li>Scan your fridge, or type a dish, and get a recipe</li>
            <li>See what you already have and what is missing</li>
            <li>Order the missing items from Instamart at real prices, after you review the cart</li>
            <li>Save recipes to cook again</li>
          </ul>
          <a className={styles.cta} href="/auth/login?next=/" onClick={onConnectClick}>
            <Link2 aria-hidden /> Connect with Swiggy
          </a>
          <p className={styles.hint}>You&apos;ll sign in on Swiggy. Nothing is ordered until you confirm it.</p>
          <p className={styles.hint}>
            See how your information is used on the <Link href="/privacy">Privacy page</Link>, and the ground rules on the{' '}
            <Link href="/terms">Terms page</Link>.
          </p>
        </>
      )}
    </section>
  );
}
