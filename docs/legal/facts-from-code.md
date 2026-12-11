# What the code actually does (basis for the Privacy and Terms drafts)

Written 2026-12-11 from the code on `main` (fe8fced). Nothing here is legal advice. Every claim in `/privacy` and `/terms`
must trace to a line below; anything the code cannot answer is a `[TO CONFIRM]` in the pages and in the list at the end.

## What we collect and send

| Data | Where it comes from | Where it goes | Code |
|---|---|---|---|
| Fridge photos (up to 3, JPEG, PNG or WebP) | The user's camera or files; resized in the browser first | The server, then Google Gemini (vision). A temporary file holds each photo until the scan ends, then it is deleted | `frontend/hooks/usePhotoUpload.ts`, `app.py` (`/api/scan`, `tmp_paths`, `os.unlink`), `fridge_to_fork/step1_fridge_vision.py` |
| Dish name typed by the user | Landing page | Gemini (planner); YouTube Data API (search text); Unsplash (search text); Gemini again for typeahead suggestions (`/api/dish-suggestions`) | `app.py` (`/api/youtube`, `/api/dish-image`, `/api/dish-suggestions`), `step2_meal_planner.py` |
| Ingredient names (detected or edited) | Scan result, checklist | Gemini (plan, top-up); Unsplash (`/api/ingredient-image`); Swiggy Instamart search | `app.py`, `fridge_to_fork/instamart.py` |
| Servings, diet (veg, jain, eggless) and spice choice | Landing page | Gemini prompts only | `app.py` (`diet`, `spice` form fields), `fridge_to_fork/prompt_rules.py` |
| Swiggy sign-in | OAuth 2.1 with PKCE on Swiggy's own page | The access token comes back to our server | `app.py` (`/auth/login`, `/auth/callback`) |
| Saved addresses, cart, orders, order history, tracking, support requests | Read from and sent to the user's own Swiggy account through the Swiggy MCP | Swiggy | `fridge_to_fork/instamart.py`, `food.py`, `swiggy_common.py` |
| Page views and basic device data | Visitor's browser | Vercel Web Analytics (`@vercel/analytics`) | `frontend/app/layout.tsx`, `frontend/package.json` |
| The visitor's IP address and request details | Any request | Render (backend host) and Vercel (frontend host), in their own logs. Type is self-hosted now, so Google no longer sees the visitor for fonts | `frontend/app/layout.tsx` (`next/font`) |

## Every third-party host the visitor's browser contacts (after the third-party compliance changes)

The browser talks directly to these. Server-side calls (Gemini, YouTube Data API, Unsplash API, Swiggy MCP) are in the first table
and never involve the browser. How this list was made: the built app was loaded against the mock backend (landing, results, the
order sheet) with every request host recorded: only the app's own origin and `images.unsplash.com` appeared, and no Google host.
The hosts the mock cannot reach (YouTube, TheMealDB, Swiggy, Google Maps) are read from the code, and the YouTube embed was loaded
bare in a headless browser to see what it contacts and stores.

| Host | When | What it receives | Code |
|---|---|---|---|
| The frontend host (Vercel) and `fridge-to-fork-us.onrender.com` (the backend, Render) | Every page and every API call | Normal request details (IP, user agent, the request itself) | `frontend/lib/backend.ts` |
| `www.youtube-nocookie.com` | A recipe video is shown on the results screen | The visitor's IP and request details, the page's origin as Referer (the API terms require it). A bare embed page sets **no cookies** on this host (checked in a headless browser, 2026-12-11), against five on `www.youtube.com`; it stores one item in the frame's own local storage. Google's own pages (`www.google.com`, `ssl.gstatic.com`, `jnn-pa.googleapis.com`, `fonts.gstatic.com`) are loaded inside that frame, by YouTube's player, not by our pages | `app.py` (`YOUTUBE_EMBED_BASE`), `YoutubeCarousel.tsx` |
| `i.ytimg.com` | Video thumbnails in the carousel, or as the recipe photo when nothing better is found | IP and request details | `YoutubeCarousel.tsx`, `lib/dishHeroImage.ts` |
| `images.unsplash.com` | Recipe photo, Popular dishes photos, ingredient photos | IP and request details; Unsplash's API terms say it may count views of the photos it serves | `DishHeroSection.tsx`, `PopularDishes.tsx`, `TopUpCard.tsx` |
| `unsplash.com` | Only when the visitor taps a photo credit link | Normal request, with `utm_source=fridge_to_fork` | `components/shared/UnsplashCredit.tsx` |
| `www.themealdb.com` | The recipe photo lookup, when Unsplash has nothing: the browser calls its API **with the dish name**, then loads the picture from the same host | The dish name, IP and request details. The app uses the shared test key `1` | `frontend/lib/dishHeroImage.ts` |
| Swiggy's image servers (host chosen by Swiggy in its responses) | Product and dish photos in the Instamart and Food sheets | IP and request details | `lib/instamart.ts`, `lib/food.ts` (`imageUrl`) |
| Vercel Web Analytics (same origin, `/_vercel/insights`) | If switched on in the Vercel project | Page views and basic device data | `frontend/app/layout.tsx` |
| `www.google.com/maps` | Only when the visitor taps "See rider on map" | Normal request; the link carries the rider's coordinates | `InstamartOrdersSheet.tsx` |
| Swiggy's payment and sign-in pages | Only when the visitor follows the sign-in or payment link | Whatever Swiggy collects there | `app.py` (`/auth/login`), `lib/pollPayment.ts` |

**No longer contacted:** `fonts.googleapis.com` and `fonts.gstatic.com`. Rubik and Nunito Sans are self-hosted by `next/font` and
served from the frontend's own origin (the built output was searched for both host names: none).

## What changed in this pass

- YouTube videos: Made For Kids status is looked up (`videos.list`, `part=status`) for every video before it is embedded, and a Made
  For Kids video, or one whose status could not be read, is not shown (`fridge_to_fork/youtube_lookup.py`). Search and status
  answers are kept in server memory for 6 and 12 hours (at most 500 and 2000 entries), never on disk.
- The embed uses `www.youtube-nocookie.com`, without `modestbranding`, so YouTube's own branding stays visible.
- Unsplash photos carry the photographer's name, profile link and photo link with `utm_source=fridge_to_fork&utm_medium=referral`;
  a photo the API does not credit is not used. Nothing from Unsplash is stored on our side.

## What we store, and where

- **Session cookie** (`session`, set by the backend, signed, HttpOnly, Secure, SameSite=None, 5 days): holds the **sealed** Swiggy token
  (Fernet encryption, 5 day maximum age) and short-lived sign-in values (PKCE verifier, state, redirect path). `app.py`
  (`SessionMiddleware`, `_SESSION_MAX_AGE`), `fridge_to_fork/token_vault.py`.
- **The page's bearer**: `/auth/session-token` hands the same sealed blob to the page, which keeps it in memory only (not in browser
  storage). `frontend/lib/auth.ts`.
- **Browser storage on the user's device** (never sent to us): `theme` and `f2f_preferences` (diet and spice), `f2f_saved_recipes`
  (saved recipes), `f2f_address_id` and `f2f_address_coords` (which address was chosen), localStorage; and `f2f_pending_order`
  and `f2f_results_snapshot` (sessionStorage, for the sign-in redirect and for navigating to About or FAQ and back). `frontend/lib/*.ts`.
- **Server memory only**: the rate-limit counters (keyed by a hash of the Swiggy token), a replay cache of recent checkout results
  (6 hours, keyed by idempotency key) and a one-checkout-at-a-time marker per account (hash). Lost on every restart.
  `fridge_to_fork/scan_guard.py`, `swiggy_common.py`.
- **SQLite file** `fridge_to_fork.db` (path from `FRIDGE_DB_PATH`) on Render's ephemeral disk: tables `canonical_ingredients` (a seeded
  ingredient list), `fridge_scans` and `fridge_items`. The live scan flow does not write to them; only the `/api/fridge-scans` routes
  do, nothing in the frontend calls those, and they now need a login. The disk is wiped on each deploy. `fridge_to_fork/db.py`,
  `scan_routes.py`.
- **Server logs** (Render): timings, model names, key labels ("key1"), error kinds, checkout lines with order ids and codes. The
  code comments say no names, phones or addresses are logged. Rate-limit lines carry the first 8 characters of a hash. `swiggy_common.py`
  (`log_checkout`), `scan_guard.py`.

## What we do not do (checked in code)

- **No payment details.** Card and UPI details are never handled by us: payment happens on Swiggy's side (the app opens Swiggy's
  payment link and polls for the result). `frontend/lib/pollPayment.ts`, `fridge_to_fork/instamart.py`.
- **No passwords.** Sign-in is on Swiggy's page; we receive a token, never a password.
- **No photo storage.** The temporary file is deleted at the end of the scan (`app.py`, the `finally` that unlinks `tmp_paths`).
- **No user accounts or profiles of our own, no advertising, no sale of data**: nothing in the code does any of these.
- **No tracking cookies of ours.** The only cookie is the session cookie above.

## How a user clears their data

- Sign out (`/auth/logout`) clears the session cookie. There is no server-side revocation: a copied sealed token keeps working until it
  expires (5 days at most). `token_vault.py` says so.
- Clear the site's browser storage to remove saved recipes, preferences, theme and address choice.
- Orders, addresses and history belong to the user's Swiggy account and are managed there.

## Swiggy's role

- Orders are placed with Swiggy through its MCP (Builders Club). Swiggy sets the prices, availability, delivery, payment, refunds
  and support. The app is independent and not an official Swiggy product (`frontend/app/faq/page.tsx`, `about/page.tsx`).

## Things the code cannot answer (shown as `[TO CONFIRM]` in the pages)

1. Who operates the service (name, entity, address).
2. Governing law and where disputes are heard.
3. Whether the Gemini keys are on a free or paid tier. Google's own terms differ on whether content may be used to improve its
   products; the quota errors seen in logs name a free tier.
4. How long Render and Vercel keep logs.
5. Whether Vercel Web Analytics is switched on in the Vercel project (the package is in the code).
6. A minimum age.
7. How quickly an email about data will be answered.

## Wording elsewhere that disagrees with the code

- `frontend/app/faq/page.tsx`, "Is my fridge photo stored?" still says photos may go to "AWS Rekognition if it's configured". That
  detector was deleted; photos go to Gemini only. Proposed replacement is in the report, not applied.
