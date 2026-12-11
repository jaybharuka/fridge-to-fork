import type { UnsplashCredit as Credit } from '@/lib/unsplash';
import styles from './UnsplashCredit.module.css';

const external = { target: '_blank', rel: 'noopener noreferrer' } as const;

/** "Photo by {name} on Unsplash", the photographer linking to their profile and Unsplash to its home page. */
export function UnsplashCredit({ credit, className = '' }: { credit: Credit; className?: string }) {
  return (
    <p className={`${styles.credit} ${styles.hero} ${className}`}>
      Photo by{' '}
      <a href={credit.photographer_url} {...external}>
        {credit.photographer}
      </a>{' '}
      on{' '}
      <a href={credit.unsplash_url} {...external}>
        Unsplash
      </a>
    </p>
  );
}

export interface CreditedPhoto {
  label: string;
  credit: Credit;
}

/** Under a list of small photos: "Photos from Unsplash" once, and a "Photo credits" disclosure with one line per photo. */
export function UnsplashCredits({ photos }: { photos: CreditedPhoto[] }) {
  if (!photos.length) return null;
  return (
    <div className={`${styles.credit} ${styles.list}`}>
      <div className={styles.line}>
        <span>
          Photos from{' '}
          <a href={photos[0].credit.unsplash_url} {...external}>
            Unsplash
          </a>
        </span>
        <details>
          <summary>Photo credits</summary>
          <ul>
            {photos.map(({ label, credit }) => (
              <li key={label}>
                {label}: photo by{' '}
                <a href={credit.photographer_url} {...external}>
                  {credit.photographer}
                </a>{' '}
                on{' '}
                <a href={credit.photo_url} {...external}>
                  Unsplash
                </a>
              </li>
            ))}
          </ul>
        </details>
      </div>
    </div>
  );
}
