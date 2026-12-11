"""What the WhatsApp channel remembers between messages, behind one small interface: MemoryStore (tests, and phase 1 mode when DATABASE_URL
is unset) and PgStore (store_pg.py, production). Both behave the same; tests/test_wa_store.py runs every test against each.

No message text, no photo, no phone number and no BSUID is ever stored: a user is the keyed hash in vault.key_hash(). `persistent` says
whether anything survives a restart; features that hold a Swiggy token require it.
"""

from __future__ import annotations

import hmac
import time
from collections.abc import Callable
from datetime import datetime, timedelta, timezone

SESSION_TTL = timedelta(hours=2)
EVENT_TTL = timedelta(days=8)
LINK_TTL = timedelta(minutes=10)
MAX_SAVED = 20
MAX_CODE_ATTEMPTS = 5


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class MemoryStore:
    persistent = False

    def __init__(self, clock: Callable[[], datetime] = utcnow, *, persistent: bool = False) -> None:
        self.clock = clock
        self.persistent = persistent  # tests say True to exercise the Swiggy features, which need a store that outlives a restart
        self.events: dict[str, datetime] = {}
        self.users: dict[str, dict] = {}
        self.sessions: dict[str, dict] = {}
        self.saved: dict[str, list[dict]] = {}
        self.tokens: dict[str, dict] = {}
        self.links: dict[str, dict] = {}   # by token_hash
        self.client_id: str | None = None
        self._saved_seq = 0

    async def close(self) -> None:
        return None

    async def migrate(self) -> None:
        return None

    # ---- webhook de-duplication ---------------------------------------------------------------------------------------------
    async def first_time(self, wamid: str) -> bool:
        if wamid in self.events:
            return False
        self.events[wamid] = self.clock()
        return True

    # ---- users and preferences ----------------------------------------------------------------------------------------------
    async def get_prefs(self, kh: str) -> dict:
        return dict((self.users.get(kh) or {}).get("prefs") or {})

    async def set_prefs(self, kh: str, prefs: dict) -> None:
        now = self.clock()
        user = self.users.setdefault(kh, {"created_at": now})
        user["prefs"], user["last_seen"] = dict(prefs), now

    async def last_seen(self, kh: str) -> datetime | None:
        return (self.users.get(kh) or {}).get("last_seen")

    async def touch(self, kh: str) -> None:
        now = self.clock()
        self.users.setdefault(kh, {"created_at": now, "prefs": {}})["last_seen"] = now

    # ---- sessions -----------------------------------------------------------------------------------------------------------
    async def load_session(self, kh: str) -> dict | None:
        row = self.sessions.get(kh)
        if row is None:
            return None
        if self.clock() - row["updated_at"] > SESSION_TTL:
            del self.sessions[kh]
            return None
        return {"state": row["state"], "context": dict(row["context"]), "updated_at": row["updated_at"]}

    async def save_session(self, kh: str, state: str, context: dict) -> None:
        self.sessions[kh] = {"state": state, "context": dict(context), "updated_at": self.clock()}

    async def drop_session(self, kh: str) -> None:
        self.sessions.pop(kh, None)

    # ---- saved recipes ------------------------------------------------------------------------------------------------------
    async def list_saved(self, kh: str) -> list[dict]:
        return [dict(r) for r in self.saved.get(kh, [])]

    async def add_saved(self, kh: str, recipe: dict) -> str:
        """'ok', 'dup' (same title already saved: it is replaced by this version) or 'full' (20 saved)."""
        rows = self.saved.setdefault(kh, [])
        title = str(recipe.get("title", "")).strip().lower()
        for row in rows:
            if str(row["recipe"].get("title", "")).strip().lower() == title:
                row["recipe"] = dict(recipe)
                return "dup"
        if len(rows) >= MAX_SAVED:
            return "full"
        self._saved_seq += 1
        rows.append({"id": str(self._saved_seq), "recipe": dict(recipe), "saved_at": self.clock()})
        return "ok"

    async def delete_saved(self, kh: str, saved_id: str) -> bool:
        rows = self.saved.get(kh, [])
        kept = [r for r in rows if r["id"] != saved_id]
        self.saved[kh] = kept
        return len(kept) != len(rows)

    # ---- Swiggy tokens (sealed by the caller) -------------------------------------------------------------------------------
    async def put_token(self, kh: str, sealed: str, expires_at: datetime) -> None:
        self.tokens[kh] = {"sealed": sealed, "expires_at": expires_at}

    async def get_token(self, kh: str) -> str | None:
        row = self.tokens.get(kh)
        if row is None:
            return None
        if row["expires_at"] <= self.clock():
            del self.tokens[kh]  # deleted at expiry
            return None
        return row["sealed"]

    async def delete_token(self, kh: str) -> None:
        self.tokens.pop(kh, None)

    # ---- login links --------------------------------------------------------------------------------------------------------
    async def create_link(self, token_hash: str, kh: str, purpose: str) -> None:
        for h in [h for h, r in self.links.items() if r["key_hash"] == kh]:  # a new link replaces the user's older ones
            del self.links[h]
        self.links[token_hash] = {
            "key_hash": kh, "purpose": purpose, "state_hash": None, "sealed_verifier": None, "code_hash": None, "sealed_token": None,
            "token_expires_at": None, "attempts": 0, "expires_at": self.clock() + LINK_TTL, "used_at": None,
        }

    async def begin_oauth(self, token_hash: str, state_hash: str, sealed_verifier: str) -> str | None:
        """Spends the one-time link token (once only) and ties the OAuth state to it. Returns the user's key hash, or None."""
        row = self.links.get(token_hash)
        if row is None or row["used_at"] is not None or row["expires_at"] <= self.clock():
            return None
        row.update(used_at=self.clock(), state_hash=state_hash, sealed_verifier=sealed_verifier)
        return row["key_hash"]

    def _by_state(self, state_hash: str) -> dict | None:
        return next((r for r in self.links.values() if r["state_hash"] == state_hash), None)

    async def has_state(self, state_hash: str) -> bool:
        return self._by_state(state_hash) is not None

    async def take_state(self, state_hash: str) -> dict | None:
        """The pending login for this OAuth state (once: the verifier is cleared as it is handed out)."""
        row = self._by_state(state_hash)
        if row is None or row["expires_at"] <= self.clock() or row["sealed_verifier"] is None:
            return None
        verifier, row["sealed_verifier"] = row["sealed_verifier"], None
        return {"key_hash": row["key_hash"], "sealed_verifier": verifier}

    async def finish_oauth(self, state_hash: str, code_hash: str, sealed_token: str, token_expires_at: datetime) -> bool:
        row = self._by_state(state_hash)
        if row is None:
            return False
        row.update(code_hash=code_hash, sealed_token=sealed_token, token_expires_at=token_expires_at, expires_at=self.clock() + LINK_TTL)
        return True

    async def has_pending_code(self, kh: str) -> bool:
        return any(r["key_hash"] == kh and r["code_hash"] and r["expires_at"] > self.clock() for r in self.links.values())

    async def check_code(self, kh: str, code_hash: str) -> tuple[str, object]:
        """('ok', (sealed_token, token_expires_at)) | ('wrong', attempts_left) | ('locked', 0) | ('none', 0). Single use; constant-time."""
        for token_hash, row in list(self.links.items()):
            if row["key_hash"] != kh or not row["code_hash"]:
                continue
            if row["expires_at"] <= self.clock():
                del self.links[token_hash]
                continue
            if hmac.compare_digest(row["code_hash"], code_hash):
                del self.links[token_hash]
                return "ok", (row["sealed_token"], row["token_expires_at"])
            row["attempts"] += 1
            if row["attempts"] >= MAX_CODE_ATTEMPTS:
                del self.links[token_hash]
                return "locked", 0
            return "wrong", MAX_CODE_ATTEMPTS - row["attempts"]
        return "none", 0

    async def cancel_links(self, kh: str) -> None:
        for h in [h for h, r in self.links.items() if r["key_hash"] == kh]:
            del self.links[h]

    # ---- the OAuth client registration --------------------------------------------------------------------------------------
    async def get_client_id(self) -> str | None:
        return self.client_id

    async def set_client_id(self, client_id: str) -> None:
        self.client_id = client_id

    # ---- erasing ------------------------------------------------------------------------------------------------------------
    async def delete_user(self, kh: str) -> None:
        for table in (self.users, self.sessions, self.saved, self.tokens):
            table.pop(kh, None)
        await self.cancel_links(kh)

    async def purge(self) -> None:
        now = self.clock()
        for wamid in [w for w, t in self.events.items() if now - t > EVENT_TTL]:
            del self.events[wamid]
        for kh in [k for k, r in self.sessions.items() if now - r["updated_at"] > SESSION_TTL]:
            del self.sessions[kh]
        for kh in [k for k, r in self.tokens.items() if r["expires_at"] <= now]:
            del self.tokens[kh]
        for h in [h for h, r in self.links.items() if r["expires_at"] <= now]:
            del self.links[h]


def make_store():
    """PgStore when DATABASE_URL is set, else a MemoryStore (phase 1 mode: nothing survives a restart, no Swiggy features)."""
    import os

    url = os.environ.get("DATABASE_URL", "").strip()
    if not url:
        return MemoryStore()
    from .store_pg import PgStore

    return PgStore(url)
