"""POST and GET /wa/webhook: the server-to-server door Meta calls. Not behind the web login or the Origin check (Meta sends neither); what
guards it instead, in this order, is the kill switch (404 when WA_ENABLED is off), the HMAC signature of the raw body (403), the
allow-list (a stranger gets no reply and no Gemini call), de-duplication by message id, and per-sender rate limits (no reply).

The request is answered 200 as soon as the body is verified and parsed; the messages are processed afterwards, one sender's messages in
the order they arrived. Nothing here logs a body, a phone number or a token: only config.tag(sender), a hash prefix.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import time

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, PlainTextResponse

from .. import scan_guard
from . import config
from .bot import Bot
from .graph import GraphClient
from .limits import SeenIds, SlidingLimiter
from .messages import Incoming, id_kinds, parse_payload
from .state import SessionStore
from .store import MemoryStore, make_store

MAX_BODY_BYTES = 1024 * 1024
DB_RETRY_SECONDS = 60


class Channel:
    """Everything the WhatsApp channel keeps in memory. One per process (the service must run a single instance)."""

    def __init__(self, graph: GraphClient | None = None, *, scan_kwargs: dict | None = None, db=None, swiggy=None, ordering=None, notice_delay: float | None = None) -> None:
        self.graph = graph or GraphClient()
        self.seen = SeenIds()
        self.limiter = SlidingLimiter()
        self.store = SessionStore()
        self.slots = scan_guard.Slots()
        self.db = db or make_store()
        self._primary = self.db  # the configured store; self.db is a MemoryStore while it is unreachable
        self._retry_at = 0.0
        extra = {} if notice_delay is None else {"notice_delay": notice_delay}
        self.bot = Bot(self.graph, self.store, limiter=self.limiter, slots=self.slots, persist_store=self.db, swiggy=swiggy, ordering=ordering, scan_kwargs=scan_kwargs, **extra)
        self.tasks: set[asyncio.Task] = set()
        self._ready = False
        self._ready_lock: asyncio.Lock | None = None
        self._last_purge = 0.0

    async def ready(self) -> None:
        """Creates the tables once. If the database cannot be reached the channel carries on in phase 1 mode (memory only, no Swiggy), logs one
        warning, and tries the database again at most once a minute, so a database that was only briefly down comes back without a restart."""
        if self._ready:
            return
        if self._ready_lock is None:
            self._ready_lock = asyncio.Lock()
        async with self._ready_lock:
            if self._ready or time.monotonic() < self._retry_at:
                return
            primary = self._primary
            try:
                await primary.migrate()
            except Exception as e:  # a database outage must not stop the bot answering
                self._retry_at = time.monotonic() + DB_RETRY_SECONDS
                if self.db is primary:
                    print(f"[WA] WARNING database unreachable ({type(e).__name__}); answering in phase 1 mode (no Swiggy, nothing saved) and retrying every {DB_RETRY_SECONDS}s")
                    self.db = MemoryStore()
                    self.bot.db = self.db
                return
            try:  # a checkout that was running when the last process died is now unknown: never retried, reconciled via the orders list
                await primary.mark_stale_sent(set(self.bot.ordering.live))
            except Exception as e:  # noqa: BLE001
                print(f"[WA] stale-attempt sweep failed {type(e).__name__}")
            self.db = primary
            self.bot.db = primary
            self._ready = True
            print("[WA] database ready")

    async def _housekeeping(self) -> None:
        now = time.monotonic()
        if now - self._last_purge > 3600:
            self._last_purge = now
            try:
                await self.db.purge()
            except Exception as e:
                print(f"[WA] purge failed {type(e).__name__}")

    def accept(self, payload: dict) -> list[asyncio.Task]:
        """Filters a verified webhook body and starts processing what passes. Returns the tasks (the route ignores them, tests wait)."""
        started = []
        for inc in parse_payload(payload):
            if not config.allowed_users().intersection(inc.ids or (inc.sender,)):  # any identifier in the payload may be the listed one
                print(f"[WA] sender={config.tag(inc.sender)} ids={id_kinds(inc.ids)} not on the allow-list: ignored")
                if config.log_rejected_ids():  # owner setup only: shows the raw ids so they can be copied into WA_ALLOWED_USERS
                    print(f"[WA] rejected sender ids (owner setup flag is on): {', '.join(inc.ids)}")
                continue
            if not self.seen.first_time(inc.wamid):
                continue
            if not self.limiter.check(f"msg:{inc.sender}", config.messages_per_minute(), 60.0):
                print(f"[WA] sender={config.tag(inc.sender)} message rate limited: no reply")
                continue
            task = asyncio.create_task(self._process(inc))  # created in arrival order; the per-sender lock is the first thing it awaits
            self.tasks.add(task)
            task.add_done_callback(self.tasks.discard)
            started.append(task)
        return started

    async def _process(self, inc: Incoming) -> None:
        try:
            await self.ready()
            await self._housekeeping()
            async with self.bot.lock(inc.sender):
                try:
                    fresh = await self.db.first_time(inc.wamid)  # also survives a restart: Meta re-sends what it thinks was not answered
                except Exception as e:
                    print(f"[WA] dedupe store failed {type(e).__name__}")
                    fresh = True
                if fresh:
                    await self.bot.handle(inc)
        except asyncio.CancelledError:
            raise
        except Exception as e:  # one bad message must not take the channel down; the type is enough to find it
            print(f"[WA] sender={config.tag(inc.sender)} handler crashed {type(e).__name__}")

    def reset(self) -> None:
        """Forgets everything (tests)."""
        self.seen.reset()
        self.limiter.reset()
        for key in list(self.store._sessions):
            self.store.drop(key)
        self.slots.in_use = 0


_channel: Channel | None = None


def get_channel() -> Channel:
    global _channel
    if _channel is None:
        _channel = Channel()
    return _channel


def set_channel(channel: Channel | None) -> None:
    """Swaps the process-wide channel (tests put one with a fake Meta and fake Gemini steps here)."""
    global _channel
    _channel = channel


def signature_ok(raw: bytes, header: str | None) -> bool:
    """X-Hub-Signature-256 is 'sha256=' plus the hex HMAC-SHA256 of the raw body under the app secret. No secret set means nothing passes."""
    secret = config.app_secret()
    if not secret or not header or not header.startswith("sha256="):
        return False
    expected = hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected.encode(), header[len("sha256="):].encode())


def _require_enabled() -> None:
    if not config.enabled():
        raise HTTPException(status_code=404)


def make_router() -> APIRouter:
    router = APIRouter(prefix="/wa", dependencies=[Depends(_require_enabled)], include_in_schema=False)

    @router.get("/webhook")
    async def verify(request: Request):
        q = request.query_params
        expected = config.verify_token()
        given = q.get("hub.verify_token", "")
        if q.get("hub.mode") == "subscribe" and expected and hmac.compare_digest(given.encode(), expected.encode()):
            return PlainTextResponse(q.get("hub.challenge", ""))
        return PlainTextResponse("forbidden", status_code=403)

    @router.post("/webhook")
    async def receive(request: Request):
        declared = request.headers.get("content-length", "")
        if declared.isdigit() and int(declared) > MAX_BODY_BYTES:
            return JSONResponse({"ok": False}, status_code=413)
        raw = await request.body()
        if len(raw) > MAX_BODY_BYTES:
            return JSONResponse({"ok": False}, status_code=413)
        if not signature_ok(raw, request.headers.get("x-hub-signature-256")):
            print("[WA] webhook refused: bad or missing signature")
            return JSONResponse({"ok": False}, status_code=403)
        try:
            payload = json.loads(raw)
        except ValueError:
            return JSONResponse({"ok": True})  # signed but not JSON: nothing to do, and no reason for Meta to retry
        get_channel().accept(payload)
        return JSONResponse({"ok": True})

    return router
