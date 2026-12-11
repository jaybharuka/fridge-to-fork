// Dish hero image: a YouTube recipe video's thumbnail, if one loads. Text and the placeholder show immediately (no
// network wait, handled by the caller); the picture is best-effort. Never throws: if the thumbnail is missing or
// times out, callers get `null` and keep showing the placeholder initial. (The Swiggy photo, when there is one, is
// layered over this by DishHeroSection.)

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

/** A picture and where it came from, so the screen can name its source. */
export interface HeroImage {
  url: string;
  source: 'youtube';
}

// Cache keyed on dish name, storing the resolved image (or null if the thumbnail failed).
const dishImageCache = new Map<string, HeroImage | null>();

/**
 * Resolves a dish's hero image from its first YouTube recipe thumbnail, or null if there is none or it fails to load.
 *
 * `fetchYoutubeFirstThumbnail` is injected so it can share a cache with the YouTube carousel.
 */
export async function resolveDishHeroImage(
  dishName: string,
  fetchYoutubeFirstThumbnail: () => Promise<string>
): Promise<HeroImage | null> {
  if (dishImageCache.has(dishName)) return dishImageCache.get(dishName)!;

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
