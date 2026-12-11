# Visual regression

Screenshots of the key screens on the **mock backend**, compared with baselines. It never calls Gemini or Swiggy, places no orders, and is **not** part of `npm test` or `pytest`: it is slow (about 25 minutes for the full matrix) and pixel comparisons are sensitive to the machine.

What it covers: 23 screens (Connect gate, landing, preferences open, account menu, results Order and Recipe tabs, Instamart picker, cart review, outcomes placed, unknown and failed, Food picker, order history in progress, empty and failed, tracking for Instamart delivered and Food in progress, About, FAQ, Privacy, Terms, 404, offline) at 390 and 320 wide, dark and light: 92 images. Shots are 1x with reduced motion on, so a run is deterministic.

## Setup (once)

```bash
pip install playwright pillow
playwright install chromium
```

These are test tools, not project dependencies: they are not in `pyproject.toml` or `package.json`.

## Run

Three terminals, from the repo root.

```bash
# 1. the mock backend (real app.py with Gemini and Swiggy faked; outbound lookups are refused)
MOCK_MODE=ok python tests/visual/mock_backend.py

# 2. the frontend, built against it (BACKEND_URL is baked in at build time)
cd frontend && BACKEND_URL=http://127.0.0.1:8765 npm run build && npx next start -p 3100

# 3. the suite
cd frontend && npm run test:visual                        # compare against the baselines
npm run test:visual -- --only landing,cart                # a subset (names are prefixes)
npm run test:visual -- --url http://localhost:3100        # another port
```

A screen fails when more than 0.2% of its pixels change by more than 24 levels per channel. A failure leaves the new image and a red diff in `tests/visual/out/`.

## Update the baselines

After an intended visual change, look at the diffs, then:

```bash
cd frontend && npm run test:visual -- --update            # all screens
npm run test:visual -- --update --only landing            # one group
```

Baselines are written to `tests/visual/baseline/` (about 3.6 MB, PNG). That folder and `out/` are gitignored on purpose: they are cheap to regenerate, and they differ a little between machines, operating systems and Chromium builds. Generate them on the machine that will compare them, before making a change, so the comparison shows only your change.
