import type { Metadata } from 'next';
import Link from 'next/link';
import { StaticPage } from '@/components/shared/StaticPage';
import styles from '@/components/shared/StaticPage.module.css';

export const metadata: Metadata = {
  title: 'Fridge to Fork: Terms',
  description: 'The ground rules for using Fridge to Fork.',
};

const EMAIL = 'jaybharuka7@gmail.com';

export default function TermsPage() {
  return (
    <StaticPage title="Terms" lead="The ground rules for using this app.">
      <p className={styles.updated}>Last updated: 11 December 2026</p>

      <h2>About this app</h2>
      <p>Fridge to Fork is an independent project. It is not an official Swiggy product.</p>

      <h2>Orders belong to Swiggy</h2>
      <p>
        Swiggy handles orders, prices, availability, delivery, payment, refunds and support, under its own terms. Contact Swiggy
        for any problem with an order.
      </p>

      <h2>Check before you order</h2>
      <p>
        Ingredient detection and recipes can be wrong. Check the ingredients and your cart before you order. You are responsible
        for what you order.
      </p>

      <h2>As is</h2>
      <p>The app is provided as is, with no promises that it will work or stay available.</p>

      <h2>YouTube</h2>
      <p>
        By using the video features, you agree to be bound by the{' '}
        <a href="https://www.youtube.com/t/terms" target="_blank" rel="noopener noreferrer">YouTube Terms of Service</a>.
      </p>

      <h2>Changes</h2>
      <p>We may change the service or these terms.</p>

      <h2>Contact</h2>
      <p>
        Questions about these terms: <a href={`mailto:${EMAIL}`}>{EMAIL}</a>. How we handle your information is on the{' '}
        <Link href="/privacy">Privacy page</Link>.
      </p>
    </StaticPage>
  );
}
