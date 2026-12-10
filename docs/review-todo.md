# Open review findings

From the security and code reviews of the `fix/cloud-run-prep` work (December 2026). None of these are fixed yet.

## Medium

- [x] No rate limit and no upload size caps: any signed-in user can drain the Gemini quota. (Fixed on `fix/scan-limits-and-open-routes`: `fridge_to_fork/scan_guard.py`.)
- [x] The YouTube, dish image, ingredient image and `/api/fridge-scans` routes are open without login. (All four now need a login; the frontend only calls the first three after the Connect gate.)
- [ ] Duplicate-order protection lives in one process's memory. A second server instance would not see it, so settle this before running more than one.

## Low

- [x] Another website could start a scan using a visitor's cookie (spends quota only). (A browser POST whose Origin is not the frontend's gets a 403.)
- [x] Uploads are read before the login check. (The guard runs before the body is read.)
- [ ] If the proxied and direct backend URLs point at servers with different `SECRET_KEY`s, "Connect Swiggy" keeps reappearing.
- [ ] An old page against a newer backend fails on replans until it is reloaded.
- [ ] With only one Gemini key, a location outage takes 5 or 6 requests instead of 2.
- [ ] After a failed plan, tapping Recipe still says "Still loading your recipe...".
- [ ] The container runs as root (the app writes its database inside `/app`).
- [ ] One code comment is stale (the review did not record which).
- [ ] No test would catch a break in: add-ons crashing after a plan, not saving a failed result, resetting the scan on a 401.
- [ ] `tests/test_step2_meal_planner.py` has 7 old failures, and `test_step1_fridge_vision.py` and `test_step3_order_router.py` fail to collect.

## Seen in production after the move to Oregon

- [ ] A photo scan took 70 s: the second vision pass hit three 504 timeouts (about 14 s each) before a fourth model answered. Vision took 56.55 s of its 60 s limit.
- [ ] `gemini-2.5-flash-lite` returns "not found" on keys 2 to 5.
