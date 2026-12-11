import type { Metadata } from 'next';
import Link from 'next/link';
import { StaticPage } from '@/components/shared/StaticPage';
import styles from '@/components/shared/StaticPage.module.css';

export const metadata: Metadata = {
  title: 'Fridge to Fork: Privacy',
  description: 'What Fridge to Fork uses, who handles it, what we keep, and how to clear it.',
};

const EMAIL = 'jaybharuka7@gmail.com';

export default function PrivacyPage() {
  return (
    <StaticPage title="Privacy" lead="What this app does with your information, in plain words.">
      <p className={styles.updated}>Last updated: 11 December 2026</p>

      <h2>What we use</h2>
      <ul>
        <li>Photos of your fridge, if you scan.</li>
        <li>The dish you type.</li>
        <li>Your diet and spice choices.</li>
      </ul>

      <h2>Who handles it</h2>
      <ul>
        <li>Google&apos;s AI reads your photos and dish text. Google handles them under Google&apos;s terms.</li>
        <li>YouTube provides the recipe videos and receives the dish name to find them.</li>
        <li>Swiggy handles orders, addresses and payment, under Swiggy&apos;s terms.</li>
      </ul>

      <h2>What we keep</h2>
      <ul>
        <li>We delete our temporary copy of a photo when the scan ends.</li>
        <li>Your saved recipes, preferences and address choice stay on your device.</li>
        <li>A sign-in cookie lasts at most 5 days.</li>
        <li>We have no account or profile for you.</li>
      </ul>

      <h2>Card, UPI and password details</h2>
      <p>We never see or store your card, UPI or password details.</p>

      <h2>YouTube</h2>
      <p>This app uses YouTube API Services.</p>
      <p>
        The YouTube player is loaded from YouTube&apos;s servers. YouTube may store data on your device and see your IP address,
        under its own policy. Read the{' '}
        <a href="https://www.google.com/policies/privacy" target="_blank" rel="noopener noreferrer">Google Privacy Policy</a>.
      </p>

      <h2>How to clear your data</h2>
      <ul>
        <li>Sign out from the account menu.</li>
        <li>Clear this site&apos;s data in your browser settings.</li>
        <li>Manage your orders in the Swiggy app.</li>
      </ul>

      <h2>Contact</h2>
      <p>
        Questions about your data: <a href={`mailto:${EMAIL}`}>{EMAIL}</a>. The rules for using the app are on the{' '}
        <Link href="/terms">Terms page</Link>.
      </p>
    </StaticPage>
  );
}
