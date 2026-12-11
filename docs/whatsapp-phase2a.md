# WhatsApp phase 2a: setup and behaviour

The bot reaches a reviewed Swiggy Instamart cart. It never places an order: nothing in `fridge_to_fork/wa/` imports or calls checkout (`tests/test_wa_no_checkout.py` enforces it).

## Setup
1. Create a Postgres database (Render Postgres or any). Set `DATABASE_URL` on the web service. Tables are created on startup (idempotent).
2. Generate a vault key (command in `.env.example`) and set `WA_VAULT_KEYS`.
3. `APP_BASE_URL` must be the public https URL (already used for web login). The same single registered `/auth/callback` is used.
4. Keep one instance (the duplicate-order guard is in memory).
5. `pip install` picks up `asyncpg` from `pyproject.toml`; regenerate `constraints.txt` on Linux, Python 3.11.

Without `DATABASE_URL` or `WA_VAULT_KEYS` the bot runs in phase 1 mode and says Swiggy features are unavailable.

## What is stored
Preferences, saved recipes (max 20), session step and facts (2 h), sealed Swiggy token (about 5 days), one-time login state, message ids for dedupe (8 days). Never message text, photos or raw phone numbers (keyed by HMAC hash). `delete my data` and `stop` remove everything for that user.

## What building a cart does
`build_cart` clears the user's real Swiggy cart, adds the chosen items and reads the cart back. So it asks first ("It replaces whatever is in your Swiggy cart now") and only then runs.

## Tests
`python -m pytest tests/test_wa_*.py tests/test_budget.py`. Postgres store tests: set `TEST_DATABASE_URL` to a scratch database.
