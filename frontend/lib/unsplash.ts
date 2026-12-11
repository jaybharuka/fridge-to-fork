// What the backend sends with every Unsplash photo (app.py _unsplash_credit): the pieces of "Photo by {name} on Unsplash".
// Unsplash's API Guidelines require the photographer, a link to their profile and Unsplash, on every display of a photo;
// every link already carries utm_source=fridge_to_fork&utm_medium=referral from the server.
export interface UnsplashCredit {
  photographer: string;
  photographer_url: string;
  photo_url: string;
  unsplash_url: string;
}

const isUnsplashLink = (v: unknown): v is string => {
  if (typeof v !== 'string') return false;
  try {
    const u = new URL(v);
    return u.protocol === 'https:' && u.hostname === 'unsplash.com';
  } catch {
    return false;
  }
};

/** Reads the `credit` field of an image answer; null when anything is missing, so a photo without a proper credit is never shown. */
export function parseCredit(raw: unknown): UnsplashCredit | null {
  const c = raw as Partial<Record<keyof UnsplashCredit, unknown>> | null | undefined;
  if (!c || typeof c.photographer !== 'string' || !c.photographer.trim()) return null;
  if (!isUnsplashLink(c.photographer_url) || !isUnsplashLink(c.photo_url) || !isUnsplashLink(c.unsplash_url)) return null;
  return {
    photographer: c.photographer.trim(),
    photographer_url: c.photographer_url,
    photo_url: c.photo_url,
    unsplash_url: c.unsplash_url,
  };
}
