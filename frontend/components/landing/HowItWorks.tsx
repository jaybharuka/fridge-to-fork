import styles from './landing.module.css';

// Only what the app really does, in the order it happens. No counts, times or savings: none of them are measured here.
const STEPS = [
  { title: 'Tell us what to cook', text: 'Type a dish, or photograph your fridge and we suggest one.' },
  { title: 'See what you have', text: 'We split the ingredients into what to order and what is already in your kitchen.' },
  { title: 'Order the rest', text: 'Pick real Instamart products and review the cart. Nothing is ordered until you confirm.' },
] as const;

export function HowItWorks() {
  return (
    <section className={styles.how} aria-labelledby="how-it-works">
      <h2 id="how-it-works" className={styles.sectionLabel}>How it works</h2>
      <ol className={styles.howList}>
        {STEPS.map(step => (
          <li key={step.title} className={styles.howStep}>
            <span className={styles.howTitle}>{step.title}</span>
            <span className={styles.howText}>{step.text}</span>
          </li>
        ))}
      </ol>
    </section>
  );
}
