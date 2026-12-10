import Link from 'next/link';
import type { AnchorHTMLAttributes, ReactNode } from 'react';
import type { ButtonVariant } from './Button';
import styles from './Button.module.css';

interface ButtonLinkProps extends Omit<AnchorHTMLAttributes<HTMLAnchorElement>, 'href'> {
  href: string;
  variant?: ButtonVariant;
  icon?: ReactNode;
  /** Buttons are full-width by default, as Button is. */
  fullWidth?: boolean;
}

/** A link that looks and presses exactly like a Button: the same classes. Use it when the action is a navigation (home,
 *  a mailto, the OAuth redirect), so it stays a real link, with the keyboard and long-press behaviour of one. Same-site
 *  paths go through next/link; anything else (mailto:, https:) is a plain anchor. */
export function ButtonLink({ href, variant = 'primary', icon, fullWidth = true, className, children, ...rest }: ButtonLinkProps) {
  const classes = [styles.button, styles[variant], styles.link, fullWidth ? styles.fullWidth : '', className ?? ''].filter(Boolean).join(' ');
  const body = <>{icon}<span className={styles.label}>{children}</span></>;
  if (href.startsWith('/')) return <Link href={href} className={classes} {...rest}>{body}</Link>;
  return <a href={href} className={classes} {...rest}>{body}</a>;
}
