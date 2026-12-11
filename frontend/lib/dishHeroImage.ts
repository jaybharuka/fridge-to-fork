// Dish hero image waterfall — ported from templates/index.html:3591-3652
// (tryLoadImage, loadDishHeroImage). Text/placeholder show immediately (no
// network wait, handled by the caller); the real photo is best-effort from
// two sources tried in order until one actually loads: Unsplash first
// (better quality/framing for a hero image than a YouTube thumbnail), then a
// YouTube recipe video's thumbnail as the last resort before the
// placeholder. (TheMealDB used to be the middle step; dropped 2026-12 because its
// free key is for development use only.) Never throws — if every source fails or times out, callers
// get `null` and keep showing the placeholder initial.

import { authHeaders } from './auth';
import { parseCredit, type UnsplashCredit } from './unsplash';

function tryLoadImage(url: string): Promise<boolean> {
  return new Promise(resolve => {
    const img = new Image();
    let settled = false;
    const finish = (ok: boolean) => {
      if (!settled) {
        settled = true;
        resolve(ok);
      }
    };
    img.onload = () => finish(true);
    img.onerror = () => finish(false);
    img.src = url;
    setTimeout(() => finish(false), 5000);
  });
}

interface DishImageResponse {
  found?: boolean;
  image_url?: string;
  credit?: unknown;
}

/** A picture and where it came from, so the screen can credit its source: Unsplash needs the photographer, YouTube needs to be
 *  named for a thumbnail. */
export type HeroImage =
  | { url: string; source: 'unsplash'; credit: UnsplashCredit }
  | { url: string; source: 'youtube' };

// Cache keyed on dish name, storing the final resolved image URL (or null
// if the waterfall exhausted every source). Broader than the old
// cachedYoutubeDish/cachedYoutubeData pattern (which only cached the
// YouTube leg) but still satisfies "cached per dish name" — the injected
// fetchYoutubeFirstThumbnail is expected to be backed by its own shared
// cache (Task 12) so this cache and that one don't need to be the same Map.
const dishImageCache = new Map<string, HeroImage | null>();

/**
 * Resolves a dish's hero image via an Unsplash → YouTube thumbnail
 * waterfall, returning the first URL that actually loads, or null if both
 * sources fail/time out.
 *
 * `fetchYoutubeFirstThumbnail` is injected rather than called directly so
 * it can share a cache with the YouTube carousel (Task 12) — mirrors the
 * old code's cachedYoutubeDish/cachedYoutubeData sharing between
 * loadDishHeroImage() and fetchYoutubeVideos().
 */
/** Just the Unsplash leg, verified-loadable — shared by resolveDishHeroImage's waterfall below and by the landing
 *  page's "Popular right now" cards (Phase 2), which don't need the YouTube fallback: Unsplash alone is
 *  reliably enough for well-known, commonly-photographed dishes. Not cached here — callers that want caching (both
 *  do) use their own cache keyed the way they need. */
export async function fetchUnsplashDishImage(dishName: string): Promise<Extract<HeroImage, { source: 'unsplash' }> | null> {
  try {
    const uRes = await fetch(`/api/dish-image?dish=${encodeURIComponent(dishName)}`, { headers: await authHeaders() });
    if (!uRes.ok) return null;
    const uData: DishImageResponse = await uRes.json();
    const credit = parseCredit(uData.credit);
    if (uData.found && uData.image_url && credit && (await tryLoadImage(uData.image_url))) {
      return { url: uData.image_url, source: 'unsplash', credit };
    }
  } catch {
    /* fall through */
  }
  return null;
}

export async function resolveDishHeroImage(
  dishName: string,
  fetchYoutubeFirstThumbnail: () => Promise<string>
): Promise<HeroImage | null> {
  if (dishImageCache.has(dishName)) return dishImageCache.get(dishName)!;

  // Source 1 — Unsplash
  const unsplash = await fetchUnsplashDishImage(dishName);
  if (unsplash) {
    dishImageCache.set(dishName, unsplash);
    return unsplash;
  }

  // Source 2 — YouTube recipe video thumbnail
  try {
    const thumb = await fetchYoutubeFirstThumbnail();
    if (thumb && (await tryLoadImage(thumb))) {
      const image: HeroImage = { url: thumb, source: 'youtube' };
      dishImageCache.set(dishName, image);
      return image;
    }
  } catch {
    /* fall through */
  }

  dishImageCache.set(dishName, null);
  return null;
}
