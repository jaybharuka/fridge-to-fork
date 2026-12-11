"""
Guards for the routes that spend Gemini quota: /api/scan, /api/scan/vision-only, /api/replan and /api/dish-suggestions.

Why this exists (2026-12 review): any signed-in user could drain the Gemini quota (no rate limit, no upload caps), the upload was
read before the login check, and a scan could be started from another website with a visitor's cookie.

It is one pure ASGI middleware (not BaseHTTPMiddleware, which would buffer the SSE stream), and it must sit INSIDE the session
middleware so it can read the login, and inside the CORS middleware so its 401/429/413 answers carry CORS headers and the page
can read them. In this order, all before a single byte of the upload is read:

  1. a browser POST whose Origin is not the frontend's is refused (403): the cookie alone cannot start a scan from another site
  2. no valid login: 401 (same body as app._login_required)
  3. per-user rate limit: 429 with Retry-After. The key is a SHA-256 of the Swiggy access token, never the token and never the IP
     (every user shares Render's IPs). In memory: correct only while the service runs ONE instance, the same constraint as the
     duplicate-order guard
  4. global cap on concurrent scans: 503 with Retry-After
  5. body size: a Content-Length over the cap is refused unread; a body without one is counted as it arrives and cut off

Per-file checks (type from the real bytes, size, count) need the parsed upload, so they run in the handlers: see check_upload.
Nothing here logs a token, a cookie or a photo.
"""

from __future__ import annotations

import hashlib
import os
import threading
import time
from collections import deque
from typing import Awaitable, Callable

from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

MAX_PHOTOS = 3
TEN_MINUTES, ONE_DAY = 600.0, 86400.0


def _env_int(name: str, default: int) -> int:
    try:
        value = int(os.environ.get(name, ""))
    except ValueError:
        return default
    return value if value > 0 else default


def limits_from_env() -> dict[str, tuple[int, int]]:
    """bucket -> (per 10 minutes, per day). Conservative on purpose; each is an env var so it can be tuned without a deploy of code.
    A scan is the expensive one (up to 3 photos, 2 passes each, plan and top-up); a replan is mostly cheap and a user may
    switch dishes often; the suggestions route is a single small call."""
    return {
        "scan": (_env_int("SCAN_LIMIT_PER_10_MIN", 6), _env_int("SCAN_LIMIT_PER_DAY", 30)),
        "replan": (_env_int("REPLAN_LIMIT_PER_10_MIN", 20), _env_int("REPLAN_LIMIT_PER_DAY", 100)),
        "suggest": (_env_int("SUGGEST_LIMIT_PER_10_MIN", 30), _env_int("SUGGEST_LIMIT_PER_DAY", 200)),
    }


# method, path -> bucket
GUARDED = {
    ("POST", "/api/scan"): "scan",
    ("POST", "/api/scan/vision-only"): "scan",
    ("POST", "/api/replan"): "replan",
    ("GET", "/api/dish-suggestions"): "suggest",
}
# only the three that run a whole Gemini pipeline hold a concurrency slot
HOLDS_SLOT = {"scan", "replan"}
# A request that ends with one of these never got as far as Gemini, or died on our side, so it does not use up the user's allowance.
# Gemini-side failures (a scan that reports scan_failed, a 502 or 503 from the planner) still count: they cost real calls.
REFUND_STATUSES = frozenset({400, 401, 403, 413, 415, 500})
JSON_BODY_LIMIT = 256 * 1024  # /api/replan sends dish and ingredient lists, never a file


class RateLimiter:
    """Sliding windows of timestamps per (bucket, user). Thread-safe; memory is bounded by users x day limit and idle users
    are swept."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._lock = threading.Lock()
        self._hits: dict[tuple[str, str], deque[float]] = {}
        self._checks = 0

    def check(self, bucket: str, user: str, per_10_min: int, per_day: int) -> float | None:
        """Records a hit and returns None, or returns the seconds until a hit would be allowed (and records nothing)."""
        now = self._clock()
        with self._lock:
            self._checks += 1
            if self._checks % 500 == 0:
                self._sweep(now)
            hits = self._hits.setdefault((bucket, user), deque())
            while hits and hits[0] <= now - ONE_DAY:
                hits.popleft()
            recent = [t for t in hits if t > now - TEN_MINUTES]
            if len(recent) >= per_10_min:
                return max(1.0, recent[0] + TEN_MINUTES - now)
            if len(hits) >= per_day:
                return max(1.0, hits[0] + ONE_DAY - now)
            hits.append(now)
            return None

    def refund(self, bucket: str, user: str) -> None:
        """Gives back the newest hit (the request that was just turned away by our own checks or crashed on our side)."""
        with self._lock:
            hits = self._hits.get((bucket, user))
            if hits:
                hits.pop()

    def _sweep(self, now: float) -> None:
        for key in [k for k, h in self._hits.items() if not h or h[-1] <= now - ONE_DAY]:
            del self._hits[key]

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


class Slots:
    """A non-blocking counter: a request either gets a slot or is turned away at once (a queue would hold sockets open)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.in_use = 0

    def take(self, limit: int) -> bool:
        with self._lock:
            if self.in_use >= limit:
                return False
            self.in_use += 1
            return True

    def release(self) -> None:
        with self._lock:
            self.in_use = max(0, self.in_use - 1)


def user_key(access_token: str) -> str:
    return hashlib.sha256(access_token.encode()).hexdigest()[:32]


def refusal(status: int, code: str, message: str, retry_after: float | None = None) -> JSONResponse:
    headers = {"Retry-After": str(int(retry_after) + (1 if retry_after % 1 else 0))} if retry_after else None
    return JSONResponse({"ok": False, "error": {"code": code, "message": message}}, status_code=status, headers=headers)


RATE_LIMITED_MESSAGE = "You've made a lot of requests in a short time. Please wait a few minutes and try again."
BUSY_MESSAGE = "We're busy right now. Please try again in a minute."
TOO_LARGE_MESSAGE = "That upload is too large. Try a smaller photo."
AUTH_REQUIRED_MESSAGE = "Connect your Swiggy account to continue."


class ScanGuard:
    def __init__(
        self,
        app: ASGIApp,
        *,
        access_token: Callable[[Request], str | None],
        allowed_origins: Callable[[], list[str]],
        limiter: RateLimiter | None = None,
        slots: Slots | None = None,
    ) -> None:
        self.app = app
        self.access_token = access_token
        self.allowed_origins = allowed_origins
        self.limiter = limiter or RateLimiter()
        self.slots = slots or Slots()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        bucket = GUARDED.get((scope.get("method", ""), scope.get("path", ""))) if scope["type"] == "http" else None
        if bucket is None:
            await self.app(scope, receive, send)
            return

        request = Request(scope)
        origin = request.headers.get("origin")
        if scope["method"] == "POST" and origin is not None and origin.rstrip("/") not in self.allowed_origins():
            await refusal(403, "bad_origin", "This request did not come from the app.")(scope, receive, send)
            return

        token = self.access_token(request)
        if not token:
            await refusal(401, "auth_required", AUTH_REQUIRED_MESSAGE)(scope, receive, send)
            return

        per_10_min, per_day = limits_from_env()[bucket]
        wait = self.limiter.check(bucket, user_key(token), per_10_min, per_day)
        if wait is not None:
            print(f"[SCAN GUARD] rate limited {bucket} for user {user_key(token)[:8]}: retry in {wait:.0f}s")
            await refusal(429, "rate_limited", RATE_LIMITED_MESSAGE, wait)(scope, receive, send)
            return

        limit = JSON_BODY_LIMIT if bucket == "replan" else _env_int("SCAN_MAX_BODY_BYTES", 26 * 1024 * 1024)
        if scope["method"] == "POST":
            declared = request.headers.get("content-length", "")
            if declared.isdigit() and int(declared) > limit:
                self.limiter.refund(bucket, user_key(token))
                await refusal(413, "too_large", TOO_LARGE_MESSAGE)(scope, receive, send)
                return

        holds = bucket in HOLDS_SLOT
        if holds and not self.slots.take(_env_int("SCAN_MAX_CONCURRENT", 5)):
            print("[SCAN GUARD] too many scans in flight: turning one away")
            self.limiter.refund(bucket, user_key(token))
            await refusal(503, "busy", BUSY_MESSAGE, 30)(scope, receive, send)
            return

        status = 0

        async def watching_send(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
            await send(message)

        try:
            if scope["method"] == "POST":
                await self._run_with_body_cap(scope, receive, watching_send, limit)
            else:
                await self.app(scope, receive, watching_send)
        except Exception:
            status = 500
            raise
        finally:
            if holds:
                self.slots.release()
            if status in REFUND_STATUSES:
                self.limiter.refund(bucket, user_key(token))

    async def _run_with_body_cap(self, scope: Scope, receive: Receive, send: Send, limit: int) -> None:
        """Runs the app, counting the body as it is read. Past the cap the app is told the client went away (raising instead would
        be turned into a 400 by the framework's body parsing), what it tries to send is dropped, and the 413 goes out here."""
        total = 0
        too_large = False
        started = False

        async def counted_receive() -> Message:
            nonlocal total, too_large
            if too_large:
                return {"type": "http.disconnect"}
            message = await receive()
            if message["type"] == "http.request":
                total += len(message.get("body", b""))
                if total > limit:
                    too_large = True
                    return {"type": "http.disconnect"}
            return message

        async def guarded_send(message: Message) -> None:
            nonlocal started
            if too_large:
                return
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        try:
            await self.app(scope, counted_receive, guarded_send)
        except Exception:
            if not too_large:
                raise
        if too_large and not started:
            await refusal(413, "too_large", TOO_LARGE_MESSAGE)(scope, receive, send)


# ---- per-file checks, called by the handlers once the upload is parsed -----------------------------------------------------------

def sniff_image_type(head: bytes) -> str | None:
    """"jpeg", "png" or "webp" from the file's own first bytes, or None. The declared content type and file name are never trusted."""
    if head[:3] == b"\xff\xd8\xff":
        return "jpeg"
    if head[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "webp"
    return None


async def read_checked_photo(upload) -> tuple[bytes | None, JSONResponse | None]:
    """Reads one UploadFile after checking its real type and size. Returns (bytes, None) or (None, the refusal to send). The head is
    sniffed before the rest is read, and the read stops one byte past the per-file cap, so an oversized file never fills memory."""
    cap = _env_int("SCAN_MAX_PHOTO_BYTES", 8 * 1024 * 1024)
    head = await upload.read(12)
    if sniff_image_type(head) is None:
        return None, refusal(415, "bad_photo_type", "Please use a JPEG, PNG or WebP photo.")
    rest = await upload.read(cap + 1 - len(head))
    data = head + rest
    if len(data) > cap:
        return None, refusal(413, "too_large", TOO_LARGE_MESSAGE)
    return data, None


def too_many_photos() -> JSONResponse:
    return refusal(400, "too_many_photos", f"You can add up to {MAX_PHOTOS} photos.")
