import { ArrowLeft } from 'lucide-react';
import { AppHeader } from '@/components/results/AppHeader';
import { ButtonLink } from '@/components/ui/ButtonLink';
import styles from './StaticPage.module.css';

interface StaticPageProps {
  title: string;
  lead?: string;
  children: React.ReactNode;
  /** The way home is a real button on a page with nothing else to do (404, offline); a quieter one elsewhere. */
  homeIsPrimary?: boolean;
}

// Shared shell for About/Contact/FAQ/404 — reuses AppHeader (stateless
// chrome, no scan dependency) so these pages match the app's design system
// without touching the scan/order flow.
export function StaticPage({ title, lead, children, homeIsPrimary = false }: StaticPageProps) {
  return (
    <div>
      <AppHeader />
      <main id="main-content" className="wrap">
        <div className={styles.container}>
          <h1 className={styles.title}>{title}</h1>
          {lead && <p className={styles.lead}>{lead}</p>}
          <div className={styles.content}>{children}</div>
          <div className={styles.home}>
            <ButtonLink href="/" variant={homeIsPrimary ? 'primary' : 'quiet'} icon={<ArrowLeft size={16} aria-hidden />}>
              Back to Fridge to Fork
            </ButtonLink>
          </div>
        </div>
      </main>
    </div>
  );
}
