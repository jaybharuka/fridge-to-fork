# Deploying Fridge to Fork

Backend (FastAPI, `app.py`) → **Render**. Frontend (Next.js, `frontend/`) →
**Vercel**. Both have free tiers with no payment method required at signup.
(Railway was the original plan; its no-card free trial expired mid-setup, so
the backend moved to Render — `render.yaml` at the repo root is a Render
Blueprint, unrelated to the `Dockerfile` it also happens to use.)

## Current live deployment

- Backend: `https://fridge-to-fork-us.onrender.com` (Render service `fridge-to-fork-us`, Oregon region, free plan, auto-deploys `main`)
- Frontend: `https://fridge-to-fork-cyan.vercel.app` (Vercel, auto-assigned production alias)
  - `https://fridgetofork-app.vercel.app` also points here, but sits behind
    Vercel's account-wide Deployment Protection (redirects to a Vercel
    login) until you disable it: **dashboard → fridge-to-fork project →
    Settings → Deployment Protection → set to "Only Preview Deployments"**.

## 1. Backend on Render

**dashboard.render.com → New → Web Service → connect the GitHub repo**, then:
branch `main`, runtime Docker (`./Dockerfile`), region **Oregon**, free plan,
auto-deploy on, no health check path. This needs your own GitHub App
authorization click.

### Why Oregon

In December 2026 Google's Gemini API began refusing every request from the
original Singapore service (`400 FAILED_PRECONDITION: User location is not
supported`), with the same keys that worked elsewhere. A test service in
Oregon was accepted, so the backend moved there. Render cannot change a
service's region, so this is a new service with a new URL. The old
`fridge-to-fork` service is suspended, not deleted.

**`render.yaml` does not describe the live service.** It still declares the old
Singapore `fridge-to-fork` service through a Blueprint that tracks a branch
which no longer exists. Do not point that Blueprint at `main` or run a manual
sync.

### Environment variables (Render → service → Environment, not committed anywhere)

| Variable | Value |
|---|---|
| `GOOGLE_API_KEY` | your Gemini key |
| `GOOGLE_API_KEY_2` to `_5` | optional extra Gemini keys |
| `GEMINI_SUGGESTIONS_API_KEY` | your Gemini key |
| `YOUTUBE_API_KEY` | your YouTube Data API key |
| `UNSPLASH_ACCESS_KEY` | your Unsplash key |
| `SECRET_KEY` | fresh random value — `python -c "import secrets; print(secrets.token_urlsafe(32))"` |
| `DELIVERY_ADDRESS` | e.g. `Mumbai, India` |
| `APP_BASE_URL` | the Vercel frontend URL, e.g. `https://fridge-to-fork-cyan.vercel.app` |
| `FRONTEND_ORIGIN` | same Vercel frontend URL |

The server refuses to start on Render if `SECRET_KEY` is missing or is a value
from this repo. No Swiggy client ID is needed: the app registers itself.

Render injects `PORT` itself; the `Dockerfile`'s `CMD` already reads it.

**Free tier note:** Render's free web services **spin down after ~15
minutes of no inbound traffic** and take roughly 30-50s to cold-start back
up on the next request — this, stacked with the real 15-60s scan time, is
what produced the "taking longer than usual" false alarm on a live scan.
See §3 below for the mitigation.

## 2. Frontend on Vercel

**Dashboard (recommended — also gets auto-deploy on push):**
1. [vercel.com](https://vercel.com) → Add New → Project → import this
   GitHub repo.
2. **Root Directory must be set to `frontend`** — Vercel defaults to the
   repo root, which has no `package.json` and will fail to detect Next.js.
3. Settings → Environment Variables:
   - `BACKEND_URL` = the Render backend URL — used server-side, by
     `next.config.js`'s rewrite proxy for `/auth/*` and the non-streaming
     `/api/*` routes (dish-image, youtube, ingredient-image, dish-suggestions).
   - `NEXT_PUBLIC_BACKEND_URL` = **the same Render URL** — used client-side,
     by `useScanStream.ts`, to call `/api/scan` and `/api/order` directly
     instead of through the proxy (see §3). Must carry the `NEXT_PUBLIC_`
     prefix or Next.js won't bundle it into the browser build. Currently:
     **`https://fridge-to-fork-us.onrender.com`**
4. Set **both** variables for **Production** (and Preview, if you use preview
   deployments), with the same Render URL and no trailing slash. Then redeploy
   **without the build cache** (Deployments → the latest → Redeploy → untick
   "Use existing Build Cache"). Vercel doesn't hot-reload env vars into an
   already-built deployment, and `BACKEND_URL` is baked into the rewrites by
   `next build`, so a cached build keeps proxying to the old backend.

**CLI equivalent** (run from `frontend/`):
```bash
cd frontend
vercel env add NEXT_PUBLIC_BACKEND_URL production   # paste the Render URL when prompted
vercel --prod
```

Locally, both env vars are optional — `next.config.js` and
`useScanStream.ts` both default to `http://localhost:8000` /
same-origin-via-proxy when unset, so `npm run dev` needs no setup.

## 3. Fixed: SSE calls no longer go through Vercel's proxy

**The problem:** `/api/scan` and `/api/order` are long-running SSE streams
(15-60s: Gemini's two-pass vision + meal planning, worse right after a
Render cold start). Routing them through `next.config.js`'s rewrite proxy
risked hitting Vercel Hobby's serverless function execution limit (as short
as 10s) well before the real response finished — this is what a live user
hit: the "taking longer than usual" warning fired, then results actually
arrived 10-15s later once the (already-completed) response got through.

**The fix:** `useScanStream.ts`'s `startScan` and `placeOrder` now fetch
`${NEXT_PUBLIC_BACKEND_URL}/api/scan` / `/api/order` directly against
Render, bypassing the Vercel proxy entirely for these two calls.
`credentials: 'include'` (already in place) plus the CORS/`SessionMiddleware`
config in `app.py` (`FRONTEND_ORIGIN`, `same_site="none"`, `https_only=True`)
already support this cross-origin call — no backend change was needed.

Left on the proxy, deliberately: `/auth/*` (needs the cookie to land on the
frontend's origin — see the `APP_BASE_URL` note below), `/api/dish-image`
(5s backend timeout), `/api/ingredient-image` (4s), `/api/dish-suggestions`.
`/api/youtube` is borderline — 4 parallel calls at a 10s httpx timeout each,
so a slow one could theoretically brush against Vercel's 10s Hobby limit —
not the reported bug, left as-is, worth revisiting if it ever surfaces.

**Why `APP_BASE_URL` = the frontend's URL, not the backend's:** the Swiggy
OAuth `redirect_uri` is built from `APP_BASE_URL`. Setting it to the
frontend origin means Swiggy redirects the browser to the frontend, which
Next.js proxies to the backend for `/auth/*` — so the session cookie lands
on the frontend's origin, and the post-login relative redirect
(`RedirectResponse("/")`) resolves back to the frontend. Same pattern as
local dev (`APP_BASE_URL=http://localhost:3000`, see `frontend/README.md`).

## 4. Reducing Render cold starts (mitigates, doesn't eliminate)

Render's free tier sleeps the service after ~15 min idle regardless of
anything below — there is no way to fully disable that on the free plan.
Pinging `/health` (already a trivial `{"status": "ok", ...}` handler, no
heavy logic) every ~10 minutes during hours you expect real traffic keeps
it warm through that window; it will still cold-start overnight or whenever
nobody's pinged it recently.

**Set up one of these — needs your own account, not scriptable from here:**

- **cron-job.org** (simplest): free account → Create Cronjob → URL
  `https://fridge-to-fork-us.onrender.com/health` → schedule "every 10
  minutes" → save. No code, no repo changes.
- **GitHub Actions**, if you'd rather keep it in-repo — add
  `.github/workflows/keep-warm.yml`:
  ```yaml
  name: keep-warm
  on:
    schedule:
      - cron: '*/10 * * * *'
  jobs:
    ping:
      runs-on: ubuntu-latest
      steps:
        - run: curl -sf https://fridge-to-fork-us.onrender.com/health
  ```
  (GitHub's schedule trigger is best-effort and can slip by several minutes
  under load — fine for this purpose, not a guarantee.)

Either way: this reduces *how often* a user eats a cold start, it does not
remove the possibility. The soft-notice/hard-notice UI change in
`PhotoScanScreen.tsx` (§5) is what actually makes an occasional slow scan
feel normal instead of broken.

## 5. Loading-screen pacing (UX fix)

> **Superseded (Phase 3, 2026-12).** The wait now shows real status lines and reassurance at 20s and 45s, and never says "almost there". The thresholds below describe the older design. Current rules: `docs/ui-defaults.md`.

`PhotoScanScreen.tsx`'s single 35s "This is taking longer than usual"
warning fired well inside normal scan time on the real deployment (cold
start + two-pass vision routinely lands in 15-60s) and read as a false
alarm. Replaced with two thresholds:

- **60s — soft notice:** "Still scanning, almost there", no warning icon,
  a quiet text-link "Try again" (not a filled button). Sub-status messages
  (now 7 phrases instead of 3, still cycling every 3.5s) keep rotating
  throughout, so the screen never goes quiet waiting for this.
- **90s — hard notice:** the original treatment — `CircleAlert` icon,
  "This is taking longer than usual", filled "Try again" button. Only
  fires once a scan is genuinely long enough to look like a stall.

A real `error` SSE event or network failure is unaffected — that's a
separate code path (`useScanStream`'s `phase === 'error'`), never routed
through this soft/hard notice UI.

## 6. Checks around a deploy (design and PWA)

**Before pushing**, from `frontend/`: `npx tsc --noEmit` (delete `.next` first if a stale generated type breaks it, then `npm run build`), `npm test`, `npm run lint` (baseline: 27 problems, 10 errors, all in older code), and the forbidden-file diff for anything touching checkout or order outcomes. For a visual change, also `npm run test:visual` against the mock backend (`tests/visual/README.md`) and look at the diffs.

**What the build bakes in.** `BACKEND_URL` is read when `next build` runs (it feeds the rewrites), so a local build for the mock needs `BACKEND_URL=http://127.0.0.1:8765 npm run build`. Vercel takes it from the project environment, as in section 2.

**The service worker** (`frontend/public/sw.js`) precaches the app shell and the `/offline` page, and answers a failed page load (navigations only) with `/offline`. It never touches API calls, scan streams or anything that is not a page load. Bump `CACHE_VERSION` whenever `SHELL_ASSETS` changes, so old caches are evicted. `app/manifest.ts` supplies the manifest (`id`, `scope`, icons, orientation).

**After a deploy**, with backend calls blocked and no scans or orders:
1. Render: the service is live on the new commit and `/health` returns 200.
2. Vercel: the deployment for that commit has completed.
3. At 390 px, dark and light: the Connect gate, the landing, `/about`, `/faq`, `/contact`, a bad address (404) and `/offline` load with no horizontal overflow and no page errors.
4. `/sw.js` serves the expected `CACHE_VERSION` and `/manifest.webmanifest` loads.

**Revert.** Each phase merged as a merge commit, so `git revert -m 1 <merge-hash>` undoes it as a unit.

## 7. Operating rules for the Oregon backend

**Keep the service at exactly one instance.** Some protection lives in one
process's memory: the duplicate-order guard (a replay cache keyed by idempotency
key, and one checkout at a time per account, `fridge_to_fork/swiggy_common.py`),
and, once merged, the per-user scan limits. A second instance would not see the
first one's record, so an order could be placed twice. On Render: Scaling →
instances = 1, and leave `WEB_CONCURRENCY` unset or `1`. Do not turn on
autoscaling. Moving to more than one instance needs the guard moved to a shared
store first (`docs/review-todo.md`).

**Pinned dependencies.** `google-genai` is pinned to `==2.29.0` in
`pyproject.toml`: 3.x defaults to Gemini's v1 API and broke every call on
2026-12-07. The `Dockerfile` also installs with `-c constraints.txt`, which fixes
every other package to the version the live service runs, on
`python:3.11.18-slim`. To change a dependency: edit `pyproject.toml`, regenerate
`constraints.txt` from a clean `pip install .` on Python 3.11 on Linux
(`pip freeze` minus `fridge-to-fork`), deploy, and run one real scan.

**The Gemini location error.** If Google refuses requests from where the server
runs, every scan fails with the generic "The scan didn't complete. This is not
your photo." message, and the logs show:

```
[Gemini] gemini-2.5-flash on key1 failed (location): ...User location is not supported for the API use.
[Gemini] gemini-2.5-flash on key2 failed (location): ...
[Gemini] location not supported on 2 keys: stopping this call (kind=location)
[STEP1 FAILED] no vision answer (location), stopping the scan
```

The call stops after two different keys on purpose (no key or model helps), so a
location outage costs 2 requests, not 20. It is not a quota problem and not the
photo. This is what happened to the Singapore service in December 2026; the fix
was a new service in another region (Oregon), see "Why Oregon" above.
