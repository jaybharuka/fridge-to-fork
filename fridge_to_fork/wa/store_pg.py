"""Postgres implementation of the WhatsApp store (asyncpg). Same behaviour as store.MemoryStore; see that module for the contract.

The schema is created by migrate(), idempotent, run once at startup. Nothing here logs a row, a key or a query argument.
"""

from __future__ import annotations

import asyncio
import hmac
import json
import ssl as _ssl
from datetime import datetime, timedelta
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from .store import ATTEMPT_KEEP, EVENT_TTL, LINK_TTL, MAX_CODE_ATTEMPTS, MAX_SAVED, SESSION_TTL, utcnow

SCHEMA = """
CREATE TABLE IF NOT EXISTS wa_users (
    key_hash text PRIMARY KEY, prefs jsonb NOT NULL DEFAULT '{}'::jsonb,
    created_at timestamptz NOT NULL DEFAULT now(), last_seen timestamptz NOT NULL DEFAULT now());
CREATE TABLE IF NOT EXISTS wa_sessions (
    key_hash text PRIMARY KEY, state text NOT NULL, context jsonb NOT NULL DEFAULT '{}'::jsonb, updated_at timestamptz NOT NULL DEFAULT now());
CREATE TABLE IF NOT EXISTS wa_saved_recipes (
    id bigserial PRIMARY KEY, key_hash text NOT NULL, title_key text NOT NULL, recipe jsonb NOT NULL,
    saved_at timestamptz NOT NULL DEFAULT now(), UNIQUE (key_hash, title_key));
CREATE TABLE IF NOT EXISTS wa_swiggy_tokens (
    key_hash text PRIMARY KEY, sealed text NOT NULL, expires_at timestamptz NOT NULL);
CREATE TABLE IF NOT EXISTS wa_link_states (
    token_hash text PRIMARY KEY, key_hash text NOT NULL, purpose text NOT NULL, state_hash text, sealed_verifier text,
    code_hash text, sealed_token text, token_expires_at timestamptz, attempts int NOT NULL DEFAULT 0,
    expires_at timestamptz NOT NULL, used_at timestamptz, created_at timestamptz NOT NULL DEFAULT now());
CREATE INDEX IF NOT EXISTS wa_link_states_key ON wa_link_states (key_hash);
CREATE INDEX IF NOT EXISTS wa_link_states_state ON wa_link_states (state_hash);
CREATE TABLE IF NOT EXISTS wa_oauth_client (id int PRIMARY KEY DEFAULT 1 CHECK (id = 1), client_id text NOT NULL);
CREATE TABLE IF NOT EXISTS wa_events (wamid text PRIMARY KEY, seen_at timestamptz NOT NULL DEFAULT now());
CREATE TABLE IF NOT EXISTS wa_order_attempts (
    review_id text PRIMARY KEY, key_hash text NOT NULL, state text NOT NULL, info jsonb NOT NULL DEFAULT '{}'::jsonb, outcome jsonb,
    before_ids jsonb, order_ids jsonb NOT NULL DEFAULT '[]'::jsonb, created_at timestamptz NOT NULL, expires_at timestamptz NOT NULL,
    sent_at timestamptz, finished_at timestamptz);
CREATE INDEX IF NOT EXISTS wa_order_attempts_key ON wa_order_attempts (key_hash, state);
"""


POOL_MAX = 3  # small on purpose: Neon's free tier has few connections
RETRY_DELAYS = (0.5, 1.0, 2.0)  # a paused Neon database can refuse the first connection; waits between attempts
_LOCAL_HOSTS = ("localhost", "127.0.0.1", "::1", "")
_DROP_PARAMS = ("sslmode", "channel_binding")  # asyncpg would pass unknown parameters on as server settings and fail


def connection_args(dsn: str) -> tuple[str, dict]:
    """(dsn, asyncpg keyword arguments) for a Neon or ordinary Postgres string.
    Pooled host ("-pooler", PgBouncer in transaction mode): statement_cache_size=0, since prepared statements do not survive it.
    SSL is required for every non-local host (and wherever the string says sslmode=require or verify-*); the TLS context is passed explicitly."""
    parts = urlsplit(dsn)
    host = (parts.hostname or "").lower()
    query = parse_qsl(parts.query, keep_blank_values=True)
    mode = next((v for k, v in query if k == "sslmode"), "")
    kwargs: dict = {}
    if "-pooler" in host:
        kwargs["statement_cache_size"] = 0
    if mode in ("require", "verify-ca", "verify-full") or (host not in _LOCAL_HOSTS and mode not in ("disable", "allow")):
        kwargs["ssl"] = _ssl.create_default_context() if mode in ("verify-ca", "verify-full") else _require_ssl()
    kept = urlencode([(k, v) for k, v in query if k not in _DROP_PARAMS])
    return urlunsplit(parts._replace(query=kept)), kwargs


def _require_ssl() -> _ssl.SSLContext:
    """Encrypted but not certificate-verified: what libpq's sslmode=require means."""
    ctx = _ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = _ssl.CERT_NONE
    return ctx


async def with_retry(fn, delays=None):
    """Runs fn(); on a connection-type failure waits and tries again, then raises the last error."""
    waits = RETRY_DELAYS if delays is None else delays
    for wait in (*waits, None):
        try:
            return await fn()
        except (OSError, asyncio.TimeoutError, ConnectionError, EOFError) as e:
            last = e
        except Exception as e:  # asyncpg's own connection errors share a base we do not want to import at module load
            if not type(e).__module__.startswith("asyncpg") or not any(k in type(e).__name__ for k in ("Connect", "Interface", "Timeout", "Shutdown")):
                raise
            last = e
        if wait is None:
            raise last
        await asyncio.sleep(wait)


class PgStore:
    persistent = True

    def __init__(self, dsn: str, *, retry_delays=None) -> None:
        self._dsn = dsn
        self._pool = None
        self._delays = retry_delays
        self.clock = utcnow

    async def _p(self):
        if self._pool is None:
            import asyncpg

            async def init(conn):
                await conn.set_type_codec("jsonb", encoder=json.dumps, decoder=json.loads, schema="pg_catalog")

            dsn, kwargs = connection_args(self._dsn)

            async def make():
                return await asyncpg.create_pool(dsn, min_size=1, max_size=POOL_MAX, init=init, command_timeout=15, timeout=10,
                                                 max_inactive_connection_lifetime=240, **kwargs)  # drop idle connections before Neon pauses

            self._pool = await with_retry(make, self._delays)
        return self._pool

    async def close(self) -> None:
        if self._pool is not None:
            await self._pool.close()
            self._pool = None

    async def migrate(self) -> None:
        async def run():
            await (await self._p()).execute(SCHEMA)

        await with_retry(run, self._delays)  # the first query is where a just-woken database most often fails once

    async def first_time(self, wamid: str) -> bool:
        return await (await self._p()).fetchval(
            "INSERT INTO wa_events (wamid, seen_at) VALUES ($1, $2) ON CONFLICT DO NOTHING RETURNING true", wamid, self.clock()) is True

    async def get_prefs(self, kh: str) -> dict:
        return dict(await (await self._p()).fetchval("SELECT prefs FROM wa_users WHERE key_hash=$1", kh) or {})

    async def set_prefs(self, kh: str, prefs: dict) -> None:
        now = self.clock()
        await (await self._p()).execute(
            "INSERT INTO wa_users (key_hash, prefs, created_at, last_seen) VALUES ($1,$2,$3,$3) "
            "ON CONFLICT (key_hash) DO UPDATE SET prefs=$2, last_seen=$3", kh, prefs, now)

    async def last_seen(self, kh: str) -> datetime | None:
        return await (await self._p()).fetchval("SELECT last_seen FROM wa_users WHERE key_hash=$1", kh)

    async def touch(self, kh: str) -> None:
        now = self.clock()
        await (await self._p()).execute(
            "INSERT INTO wa_users (key_hash, created_at, last_seen) VALUES ($1,$2,$2) ON CONFLICT (key_hash) DO UPDATE SET last_seen=$2", kh, now)

    async def load_session(self, kh: str) -> dict | None:
        row = await (await self._p()).fetchrow("SELECT state, context, updated_at FROM wa_sessions WHERE key_hash=$1", kh)
        if row is None:
            return None
        if self.clock() - row["updated_at"] > SESSION_TTL:
            await self.drop_session(kh)
            return None
        return {"state": row["state"], "context": dict(row["context"]), "updated_at": row["updated_at"]}

    async def save_session(self, kh: str, state: str, context: dict) -> None:
        await (await self._p()).execute(
            "INSERT INTO wa_sessions (key_hash, state, context, updated_at) VALUES ($1,$2,$3,$4) "
            "ON CONFLICT (key_hash) DO UPDATE SET state=$2, context=$3, updated_at=$4", kh, state, context, self.clock())

    async def drop_session(self, kh: str) -> None:
        await (await self._p()).execute("DELETE FROM wa_sessions WHERE key_hash=$1", kh)

    async def list_saved(self, kh: str) -> list[dict]:
        rows = await (await self._p()).fetch("SELECT id, recipe, saved_at FROM wa_saved_recipes WHERE key_hash=$1 ORDER BY id", kh)
        return [{"id": str(r["id"]), "recipe": dict(r["recipe"]), "saved_at": r["saved_at"]} for r in rows]

    async def add_saved(self, kh: str, recipe: dict) -> str:
        key = str(recipe.get("title", "")).strip().lower()
        async with (await self._p()).acquire() as conn, conn.transaction():
            await conn.execute("SELECT pg_advisory_xact_lock(hashtext($1))", kh)
            if await conn.fetchval("SELECT 1 FROM wa_saved_recipes WHERE key_hash=$1 AND title_key=$2", kh, key):
                await conn.execute("UPDATE wa_saved_recipes SET recipe=$3 WHERE key_hash=$1 AND title_key=$2", kh, key, recipe)
                return "dup"
            if await conn.fetchval("SELECT count(*) FROM wa_saved_recipes WHERE key_hash=$1", kh) >= MAX_SAVED:
                return "full"
            await conn.execute("INSERT INTO wa_saved_recipes (key_hash, title_key, recipe, saved_at) VALUES ($1,$2,$3,$4)", kh, key, recipe, self.clock())
            return "ok"

    async def delete_saved(self, kh: str, saved_id: str) -> bool:
        if not saved_id.isdigit():
            return False
        return (await (await self._p()).execute("DELETE FROM wa_saved_recipes WHERE key_hash=$1 AND id=$2", kh, int(saved_id))).endswith(" 1")

    async def put_token(self, kh: str, sealed: str, expires_at: datetime) -> None:
        await (await self._p()).execute(
            "INSERT INTO wa_swiggy_tokens (key_hash, sealed, expires_at) VALUES ($1,$2,$3) "
            "ON CONFLICT (key_hash) DO UPDATE SET sealed=$2, expires_at=$3", kh, sealed, expires_at)

    async def get_token(self, kh: str) -> str | None:
        row = await (await self._p()).fetchrow("SELECT sealed, expires_at FROM wa_swiggy_tokens WHERE key_hash=$1", kh)
        if row is None:
            return None
        if row["expires_at"] <= self.clock():
            await self.delete_token(kh)
            return None
        return row["sealed"]

    async def delete_token(self, kh: str) -> None:
        await (await self._p()).execute("DELETE FROM wa_swiggy_tokens WHERE key_hash=$1", kh)

    async def create_link(self, token_hash: str, kh: str, purpose: str) -> None:
        async with (await self._p()).acquire() as conn, conn.transaction():
            await conn.execute("DELETE FROM wa_link_states WHERE key_hash=$1", kh)
            await conn.execute("INSERT INTO wa_link_states (token_hash, key_hash, purpose, expires_at) VALUES ($1,$2,$3,$4)",
                               token_hash, kh, purpose, self.clock() + LINK_TTL)

    async def begin_oauth(self, token_hash: str, state_hash: str, sealed_verifier: str) -> str | None:
        now = self.clock()
        return await (await self._p()).fetchval(
            "UPDATE wa_link_states SET used_at=$4, state_hash=$2, sealed_verifier=$3 "
            "WHERE token_hash=$1 AND used_at IS NULL AND expires_at > $4 RETURNING key_hash", token_hash, state_hash, sealed_verifier, now)

    async def has_state(self, state_hash: str) -> bool:
        return await (await self._p()).fetchval("SELECT true FROM wa_link_states WHERE state_hash=$1", state_hash) is True

    async def take_state(self, state_hash: str) -> dict | None:
        row = await (await self._p()).fetchrow(
            "WITH old AS (SELECT key_hash, sealed_verifier FROM wa_link_states WHERE state_hash=$1 AND expires_at > $2 "
            "AND sealed_verifier IS NOT NULL FOR UPDATE) "
            "UPDATE wa_link_states s SET sealed_verifier=NULL FROM old WHERE s.state_hash=$1 RETURNING old.key_hash, old.sealed_verifier",
            state_hash, self.clock())
        return None if row is None else {"key_hash": row["key_hash"], "sealed_verifier": row["sealed_verifier"]}

    async def finish_oauth(self, state_hash: str, code_hash: str, sealed_token: str, token_expires_at: datetime) -> bool:
        res = await (await self._p()).execute(
            "UPDATE wa_link_states SET code_hash=$2, sealed_token=$3, token_expires_at=$4, expires_at=$5 WHERE state_hash=$1",
            state_hash, code_hash, sealed_token, token_expires_at, self.clock() + LINK_TTL)
        return res.endswith(" 1")

    async def has_pending_code(self, kh: str) -> bool:
        return await (await self._p()).fetchval(
            "SELECT true FROM wa_link_states WHERE key_hash=$1 AND code_hash IS NOT NULL AND expires_at > $2", kh, self.clock()) is True

    async def check_code(self, kh: str, code_hash: str) -> tuple[str, object]:
        async with (await self._p()).acquire() as conn, conn.transaction():
            row = await conn.fetchrow(
                "SELECT token_hash, code_hash, sealed_token, token_expires_at, attempts, expires_at FROM wa_link_states "
                "WHERE key_hash=$1 AND code_hash IS NOT NULL ORDER BY created_at DESC LIMIT 1 FOR UPDATE", kh)
            if row is None:
                return "none", 0
            if row["expires_at"] <= self.clock():
                await conn.execute("DELETE FROM wa_link_states WHERE token_hash=$1", row["token_hash"])
                return "none", 0
            if hmac.compare_digest(row["code_hash"], code_hash):
                await conn.execute("DELETE FROM wa_link_states WHERE token_hash=$1", row["token_hash"])
                return "ok", (row["sealed_token"], row["token_expires_at"])
            attempts = row["attempts"] + 1
            if attempts >= MAX_CODE_ATTEMPTS:
                await conn.execute("DELETE FROM wa_link_states WHERE token_hash=$1", row["token_hash"])
                return "locked", 0
            await conn.execute("UPDATE wa_link_states SET attempts=$2 WHERE token_hash=$1", row["token_hash"], attempts)
            return "wrong", MAX_CODE_ATTEMPTS - attempts

    async def cancel_links(self, kh: str) -> None:
        await (await self._p()).execute("DELETE FROM wa_link_states WHERE key_hash=$1", kh)

    async def get_client_id(self) -> str | None:
        return await (await self._p()).fetchval("SELECT client_id FROM wa_oauth_client WHERE id=1")

    async def set_client_id(self, client_id: str) -> None:
        await (await self._p()).execute(
            "INSERT INTO wa_oauth_client (id, client_id) VALUES (1,$1) ON CONFLICT (id) DO UPDATE SET client_id=$1", client_id)


    # ---- order attempts (see store.MemoryStore for the contract) --------------------------------------------------------------
    async def stage_attempt(self, kh: str, review_id: str, info: dict, expires_at: datetime) -> None:
        await (await self._p()).execute(
            "INSERT INTO wa_order_attempts (review_id, key_hash, state, info, created_at, expires_at) VALUES ($1,$2,'staged',$3,$4,$5)",
            review_id, kh, info, self.clock(), expires_at)

    @staticmethod
    def _attempt(r) -> dict | None:
        return None if r is None else dict(r)

    async def get_attempt(self, kh: str, review_id: str) -> dict | None:
        return self._attempt(await (await self._p()).fetchrow("SELECT * FROM wa_order_attempts WHERE review_id=$1 AND key_hash=$2", review_id, kh))

    async def send_attempt(self, kh: str, review_id: str, before_ids: list[str] | None) -> str:
        now = self.clock()
        async with (await self._p()).acquire() as conn, conn.transaction():
            await conn.execute("SELECT pg_advisory_xact_lock(hashtext($1))", "wa_order:" + kh)  # one user's checks and sets never interleave
            row = await conn.fetchrow("SELECT state, expires_at FROM wa_order_attempts WHERE review_id=$1 AND key_hash=$2 FOR UPDATE", review_id, kh)
            if row is None:
                return "missing"
            if row["state"] != "staged":
                return "used"
            if row["expires_at"] <= now:
                await conn.execute("UPDATE wa_order_attempts SET state='expired' WHERE review_id=$1", review_id)
                return "expired"
            if await conn.fetchval("SELECT 1 FROM wa_order_attempts WHERE key_hash=$1 AND state IN ('sent','unknown') LIMIT 1", kh):
                return "blocked"
            await conn.execute("UPDATE wa_order_attempts SET state='sent', sent_at=$2, before_ids=$3 WHERE review_id=$1", review_id, now, before_ids)
            return "ok"

    async def finish_attempt(self, kh: str, review_id: str, state: str, outcome: dict, order_ids: list[str]) -> bool:
        return await (await self._p()).fetchval(
            "UPDATE wa_order_attempts SET state=$3, outcome=$4, order_ids=$5, finished_at=$6 "
            "WHERE review_id=$1 AND key_hash=$2 AND state='sent' RETURNING true", review_id, kh, state, outcome, order_ids, self.clock()) is True

    async def resolve_attempt(self, kh: str, review_id: str, state: str, order_ids: list[str]) -> bool:
        return await (await self._p()).fetchval(
            "UPDATE wa_order_attempts SET state=$3, order_ids=$4, finished_at=$5 "
            "WHERE review_id=$1 AND key_hash=$2 AND state='unknown' RETURNING true", review_id, kh, state, order_ids, self.clock()) is True

    async def cancel_attempt(self, kh: str, review_id: str) -> bool:
        return await (await self._p()).fetchval(
            "UPDATE wa_order_attempts SET state='cancelled' WHERE review_id=$1 AND key_hash=$2 AND state='staged' RETURNING true", review_id, kh) is True

    async def blocking_attempt(self, kh: str) -> dict | None:
        return self._attempt(await (await self._p()).fetchrow(
            "SELECT * FROM wa_order_attempts WHERE key_hash=$1 AND state IN ('sent','unknown') ORDER BY created_at DESC LIMIT 1", kh))

    async def mark_stale_sent(self, live: set[str]) -> int:
        rows = await (await self._p()).fetch(
            "UPDATE wa_order_attempts SET state='unknown', finished_at=$2 WHERE state='sent' AND NOT (review_id = ANY($1::text[])) RETURNING 1",
            sorted(live), self.clock())
        return len(rows)

    async def count_orders_since(self, kh: str, since: datetime) -> int:
        return await (await self._p()).fetchval(
            "SELECT count(*) FROM wa_order_attempts WHERE key_hash=$1 AND state IN ('sent','placed','unknown','cleared') AND sent_at >= $2", kh, since)

    async def delete_user(self, kh: str) -> None:
        async with (await self._p()).acquire() as conn, conn.transaction():
            for table in ("wa_users", "wa_sessions", "wa_saved_recipes", "wa_swiggy_tokens", "wa_link_states"):
                await conn.execute(f"DELETE FROM {table} WHERE key_hash=$1", kh)  # table names are the constants above
            await conn.execute("DELETE FROM wa_order_attempts WHERE key_hash=$1 AND state NOT IN ('sent','unknown')"
                " AND NOT (state IN ('placed','cleared') AND sent_at >= $2)", kh, self.clock() - timedelta(hours=24))  # a possible order, and the last day's orders (the daily cap), are kept

    async def purge(self) -> None:
        now = self.clock()
        pool = await self._p()
        await pool.execute("DELETE FROM wa_events WHERE seen_at < $1", now - EVENT_TTL)
        await pool.execute("DELETE FROM wa_sessions WHERE updated_at < $1", now - SESSION_TTL)
        await pool.execute("DELETE FROM wa_swiggy_tokens WHERE expires_at <= $1", now)
        await pool.execute("DELETE FROM wa_link_states WHERE expires_at <= $1", now)
        await pool.execute("DELETE FROM wa_order_attempts WHERE state NOT IN ('sent','unknown') AND created_at < $1", now - ATTEMPT_KEEP)
