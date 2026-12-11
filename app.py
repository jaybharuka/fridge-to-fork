"""
Fridge to Fork — Web App Backend
=================================
FastAPI server with real-time SSE streaming and Swiggy OAuth 2.1 (PKCE).

Run:
    uvicorn app:app --host 0.0.0.0 --port 8000 --reload
"""

import asyncio
import base64
import hashlib
import json
import os
import secrets
import tempfile
import time
import urllib.parse
from contextlib import aclosing, asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
from dotenv import load_dotenv
from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from google import genai
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, StreamingResponse
from pydantic import BaseModel
from starlette.middleware.sessions import SessionMiddleware

load_dotenv()


from fridge_to_fork import db, prompt_rules
from fridge_to_fork import gemini_resilience as resilience
from fridge_to_fork.scan_service import (  # noqa: F401  (re-exported: other routes and the tests use these names from here)
    PLAN_FAILED_MESSAGE,
    SCAN_FAILED_MESSAGE,
    STEP1_TIMEOUT_SECONDS,
    UNREADABLE_PHOTO_MESSAGE,
    _ascii_safe,
    _serialize_recipe_ingredients,
    _serialize_suggestion,
    scan_events,
)
from fridge_to_fork.scan_service import run_plan_meals_stream as _run_plan_meals_stream
from fridge_to_fork.step1_fridge_vision import UnreadablePhoto, identify_ingredients
from fridge_to_fork.step2_meal_planner import (
    classify_and_enrich_known_meal,
    generate_top_up_suggestions,
    plan_meals,
)
from fridge_to_fork.features import FOOD_MOVED_MESSAGE
from fridge_to_fork import token_vault
from fridge_to_fork import youtube_lookup
from fridge_to_fork.food_routes import make_router as make_food_router
from fridge_to_fork.instamart_routes import make_router as make_instamart_router
from fridge_to_fork.models import Decision, FridgeContents, Ingredient, MealSuggestion, RecipeIngredient
from fridge_to_fork.scan_routes import make_router as make_scan_router
from fridge_to_fork.wa import auth as wa_auth
from fridge_to_fork.wa.webhook import get_channel as get_wa_channel, make_router as make_wa_router
from fridge_to_fork import scan_guard
from fridge_to_fork.seed_canonical_ingredients import seed as _seed_canonical_ingredients


@asynccontextmanager
async def _lifespan(_app: FastAPI):
    # Self-healing canonical-ingredient seed (vision-accuracy overhaul,
    # Phase D) — seed() is already idempotent (ON CONFLICT upsert), so
    # running it unconditionally on every startup is cheap (39 rows) and
    # safe, rather than a separate manual/admin step someone could forget
    # or never learn exists. Also means a future change to the seed data
    # re-applies automatically on the next deploy, permanently. Best-effort:
    # any failure here must never prevent the app from starting — the
    # matcher's own canonical-cache loader (step2_meal_planner.py) already
    # degrades gracefully to string-matching-only if this table ends up
    # empty or missing for any reason.
    try:
        async with db.get_connection() as conn:
            await db.init_db(conn)
            count = await _seed_canonical_ingredients(conn)
            print(f"[STARTUP] Seeded {count} canonical ingredients")
    except Exception as e:
        print(f"[STARTUP] Canonical-ingredient seed failed (non-fatal): {type(e).__name__}: {e}")
    yield


app = FastAPI(title="Fridge to Fork", version="0.1.0", lifespan=_lifespan)

DEFAULT_DELIVERY_ADDRESS = "Mumbai, India"

# SessionMiddleware must wrap the app before CORSMiddleware so it can
# read/write cookies before CORS headers are added.
#
# same_site="none" + https_only=True is required for the session cookie to
# survive a cross-origin request (frontend on Vercel, backend on Railway) —
# SameSite=None cookies must be Secure or browsers drop them. It's a
# harmless superset locally too (dev runs over http, so https_only is
# effectively bypassed by browsers for localhost).
_DEV_SECRET_KEY = "dev-secret-fallback-change-in-prod"


def _session_secret(environ) -> str:
    """SECRET_KEY, or the development value on a local machine. On Cloud Run (K_SERVICE) or Render (RENDER) a missing
    or published value is fatal: with it anyone could forge a session and pass the login gate."""
    secret = environ.get("SECRET_KEY", "").strip()
    published = ("", _DEV_SECRET_KEY, "change-me-to-a-random-secret")  # the last one is .env.example's
    if (environ.get("K_SERVICE") or environ.get("RENDER")) and secret in published:
        raise RuntimeError("SECRET_KEY must be set to a private random value on a hosted server")
    return environ.get("SECRET_KEY") or _DEV_SECRET_KEY


_SECRET_KEY = _session_secret(os.environ)
_SESSION_MAX_AGE = 5 * 24 * 60 * 60  # 5 days, matching Swiggy token lifetime
# Rate limit, concurrency cap, body cap, login check and Origin check for the routes that spend Gemini quota (scan_guard.py). It
# is added BEFORE SessionMiddleware (the last one added is the outermost) so it runs inside the session, which it needs to read the
# login, and inside CORS, so its refusals carry CORS headers. Its counters live in this process: the service must stay at ONE instance.
scan_limiter = scan_guard.RateLimiter()
scan_slots = scan_guard.Slots()
app.add_middleware(
    scan_guard.ScanGuard,
    access_token=lambda request: _access_token(request),
    allowed_origins=lambda: _allowed_origins(os.environ.get("FRONTEND_ORIGIN", "")),
    limiter=scan_limiter,
    slots=scan_slots,
)
app.add_middleware(
    SessionMiddleware,
    secret_key=_SECRET_KEY,
    max_age=_SESSION_MAX_AGE,
    same_site="none",
    https_only=True,
)

# FRONTEND_ORIGIN: the deployed frontend's origin (the Vercel URL). Unset means local dev only: never "*". A missing or
# mistyped value used to silently open CORS to every site; now it breaks cross-origin calls loudly instead.
_LOCAL_DEV_ORIGINS = ["http://localhost:3000", "http://127.0.0.1:3000"]


def _allowed_origins(frontend_origin: str | None) -> list[str]:
    origin = (frontend_origin or "").strip().rstrip("/")
    return [origin] if origin else list(_LOCAL_DEV_ORIGINS)


_frontend_origin = os.environ.get("FRONTEND_ORIGIN", "")
if not _frontend_origin.strip():
    print("[CORS] FRONTEND_ORIGIN is not set: only localhost:3000 may call this API cross-origin")
app.add_middleware(
    CORSMiddleware,
    allow_origins=_allowed_origins(_frontend_origin),
    allow_credentials=True,
    # Exactly what the frontend sends (GET/POST/OPTIONS preflight; Content-Type and the Authorization bearer).
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)

SWIGGY_AUTH_BASE = "https://mcp.swiggy.com"


# ---------------------------------------------------------------------------
# PKCE helpers
# ---------------------------------------------------------------------------

def _pkce_verifier() -> str:
    return base64.urlsafe_b64encode(secrets.token_bytes(32)).rstrip(b"=").decode()


def _pkce_challenge(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode()).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode()


def _app_base_url() -> str:
    return os.environ.get("APP_BASE_URL", "http://localhost:8000").rstrip("/")


_swiggy_client_id: str | None = None


async def _get_swiggy_client_id() -> str:
    """Register once via RFC 7591 Dynamic Client Registration, then cache."""
    global _swiggy_client_id
    if _swiggy_client_id:
        return _swiggy_client_id

    async with httpx.AsyncClient(timeout=10) as client:
        resp = await client.post(
            f"{SWIGGY_AUTH_BASE}/auth/register",
            json={
                "client_name": "Fridge to Fork",
                "redirect_uris": [_app_base_url() + "/auth/callback"],
                "token_endpoint_auth_method": "none",
                "grant_types": ["authorization_code"],
                "response_types": ["code"],
            },
        )
        resp.raise_for_status()
    _swiggy_client_id = resp.json()["client_id"]
    return _swiggy_client_id


def _safe_next_path(next_param: str | None) -> str:
    """
    Only ever redirect to a same-origin relative path after OAuth — a raw
    user-supplied `next` value redirected to unvalidated is an open redirect.
    Anything with a scheme or netloc (http://evil.com, //evil.com,
    javascript:...) or that isn't a real absolute-path ("/...") is rejected
    in favor of the safe "/" default.
    """
    if not next_param:
        return "/"
    parsed = urllib.parse.urlsplit(next_param)
    if parsed.scheme or parsed.netloc:
        return "/"
    if not next_param.startswith("/") or next_param.startswith("//"):
        return "/"
    return next_param


# The Swiggy token is only ever stored or sent sealed (token_vault: encrypted, authenticated, time-limited). The session
# cookie holds the sealed blob under "swiggy"; /auth/session-token hands the same blob to the page as its bearer.
SESSION_TOKEN_KEY = "swiggy"


def _seal_token(access_token: str, expires_at: str) -> str:
    return token_vault.seal(access_token, expires_at, _SECRET_KEY)


def _unseal(blob: str | None) -> tuple[str, str] | None:
    return token_vault.unseal(blob, _SECRET_KEY, _SESSION_MAX_AGE)


def _session_auth(request: Request) -> tuple[str, str] | None:
    return _unseal(request.session.get(SESSION_TOKEN_KEY))


def _auth(request: Request) -> tuple[str, str] | None:
    """(swiggy_access_token, expires_at) from `Authorization: Bearer <sealed>`
    (direct cross-origin calls, where the host-only session cookie isn't
    sent), else from the session cookie. None if neither is valid/unexpired."""
    header = request.headers.get("authorization", "")
    if header[:7].lower() == "bearer ":
        pair = _unseal(header[7:].strip())
        if pair:
            return pair
    return _session_auth(request)


def _access_token(request: Request) -> str | None:
    auth = _auth(request)
    return auth[0] if auth else None


def _login_required(request: Request) -> JSONResponse | None:
    """The 401 for a route that spends Gemini quota, or None when the caller has a valid sealed session (bearer or
    cookie). Checked locally by token_vault: no Swiggy call."""
    if _auth(request):
        return None
    return JSONResponse(
        {"ok": False, "error": {"code": "auth_required", "message": "Connect your Swiggy account to continue."}},
        status_code=401,
    )


# ---------------------------------------------------------------------------
# SSE helper
# ---------------------------------------------------------------------------

def _sse(data: dict) -> str:
    return f"data: {json.dumps(data)}\n\n"


def _preference_kwargs(diet, spice) -> dict:
    """`{"preferences": ...}` when the client chose something, else nothing, so a request without them is unchanged."""
    preferences = prompt_rules.preferences_from(diet, spice)
    return {"preferences": preferences} if preferences else {}


# ---------------------------------------------------------------------------
# Root — the UI lives on the Next.js frontend; the old vanilla page
# is retired and no longer served.
# ---------------------------------------------------------------------------

@app.get("/", include_in_schema=False)
async def index(request: Request):
    target = (_frontend_origin or _app_base_url()).rstrip("/") + "/"
    if urllib.parse.urlsplit(target).netloc == request.url.netloc:
        # Unconfigured (local dev defaults APP_BASE_URL to this server): don't redirect to ourselves.
        return JSONResponse({"detail": "Frontend origin not configured. Set FRONTEND_ORIGIN."}, status_code=404)
    return RedirectResponse(target, status_code=307)


@app.get("/health")
async def health():
    return {"status": "ok", "api_key_set": bool(os.environ.get("GOOGLE_API_KEY"))}


# ---------------------------------------------------------------------------
# YouTube recipe video — best-effort lookup for the "How to make it" card.
# Returns {} (no video section rendered) on any failure or empty result.
# ---------------------------------------------------------------------------

# YouTube's own privacy-enhanced embed domain (documented at support.google.com/youtube/answer/171780): a bare embed page sets no
# cookies on this host, against five on www.youtube.com. modestbranding is gone on purpose: it hides YouTube's logo in the player,
# and Developer Policies III.F.2.c forbids obscuring the attribution the player shows.
YOUTUBE_EMBED_BASE = "https://www.youtube-nocookie.com/embed"


@app.get("/api/youtube")
async def youtube_recipe_video(request: Request, dish: str):
    if refusal := _login_required(request):
        return refusal
    api_key = os.environ.get("YOUTUBE_API_KEY")
    if not api_key:
        return {"videos": [], "first_thumbnail": ""}

    # Four searches in parallel — a single English-biased query (the old
    # behavior) regularly misses regional recipe channels entirely for
    # dishes that are mostly cooked/filmed in Hindi or another Indian
    # language. Order matters for the merge below: results are kept in
    # this same query order (general first, since it's usually the best
    # single match), and within each query in YouTube's own relevance order.
    queries = [
        f"{dish} recipe",
        f"{dish} recipe Hindi",
        f"{dish} recipe in English",
        f"{dish} recipe Marathi OR Kannada OR Telugu",
    ]
    t_youtube = time.time()
    async with httpx.AsyncClient() as client:
        results = await asyncio.gather(*(youtube_lookup.search(client, api_key, q) for q in queries))
        candidates = list(dict.fromkeys(
            item.get("id", {}).get("videoId") for items in results for item in items if item.get("id", {}).get("videoId")
        ))
        # Developer Policies III.E.4.j: Made For Kids status is looked up for every video we embed (see youtube_lookup.py).
        allowed = await youtube_lookup.not_made_for_kids(client, api_key, candidates)
    print(f"[TIMING] youtube_api_call (4 searches + status): {time.time() - t_youtube:.2f}s")

    videos = []
    seen_ids = set()
    for items in results:
        for item in items:
            video_id = item.get("id", {}).get("videoId")
            if not video_id or video_id in seen_ids or video_id not in allowed:
                continue
            seen_ids.add(video_id)
            videos.append({
                "id": video_id,
                "title": item["snippet"]["title"],
                "channel": item["snippet"]["channelTitle"],
                # "medium" is guaranteed to exist for every YouTube video,
                # unlike e.g. maxresdefault which frequently 404s.
                "thumbnail": item["snippet"]["thumbnails"]["medium"]["url"],
                "embed_url": f"{YOUTUBE_EMBED_BASE}/{video_id}?rel=0&color=white",
            })
            if len(videos) == 4:
                break
        if len(videos) == 4:
            break

    return {
        "videos": videos,
        "first_thumbnail": videos[0]["thumbnail"] if videos else "",
    }


@app.get("/api/dish-suggestions")
async def dish_suggestions(request: Request, q: str):
    if refusal := _login_required(request):
        return refusal
    if len(q) < 2:
        return {"suggestions": []}

    suggestions_api_key = os.environ.get("GEMINI_SUGGESTIONS_API_KEY")
    if not suggestions_api_key:
        return {"suggestions": []}
    suggestions_client = genai.Client(api_key=suggestions_api_key)

    try:
        response = suggestions_client.models.generate_content(
            model="gemini-flash-latest",
            contents=(
                f'Give exactly 6 dish name suggestions that start with or contain "{q}".\n'
                "Mix Indian and international dishes. Include both veg and non-veg.\n"
                "Return ONLY a JSON array of strings, nothing else, no markdown, no explanation.\n"
                'Example format: ["Palak Paneer", "Paneer Tikka", "Paneer Butter Masala"]'
            ),
        )
        text = (response.text or "").strip().replace("```json", "").replace("```", "").strip()
        suggestions = json.loads(text)
        return {"suggestions": suggestions[:6]}
    except Exception:
        return {"suggestions": []}


# ---------------------------------------------------------------------------
# Auth routes — Swiggy OAuth 2.1 with PKCE
# ---------------------------------------------------------------------------

@app.get("/auth/login")
async def auth_login(request: Request, next: str = "/"):
    verifier = _pkce_verifier()
    challenge = _pkce_challenge(verifier)
    state = secrets.token_urlsafe(16)

    request.session["pkce_verifier"] = verifier
    request.session["oauth_state"] = state
    # Stored server-side in the signed session, keyed implicitly to this
    # login attempt (popped alongside pkce_verifier/oauth_state in the
    # callback below) rather than passed through as a raw redirect URL.
    request.session["oauth_next"] = _safe_next_path(next)

    try:
        client_id = await _get_swiggy_client_id()
    except (httpx.HTTPError, KeyError, ValueError):
        return HTMLResponse(
            "<h2>Couldn't reach Swiggy to start login.</h2><p><a href='/'>Go back</a></p>",
            status_code=502,
        )
    # The token exchange must present the same client, and the callback may land on another process. A client_id is
    # public (it is in the authorize URL), so the signed-but-readable cookie is a fine place for it.
    request.session["oauth_client_id"] = client_id
    redirect_uri = _app_base_url() + "/auth/callback"

    params = urllib.parse.urlencode({
        "response_type": "code",
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
        "state": state,
        "scope": "mcp:tools",
    })

    return RedirectResponse(f"{SWIGGY_AUTH_BASE}/auth/authorize?{params}")


@app.get("/auth/callback")
async def auth_callback(request: Request, code: str = "", state: str = ""):
    # A WhatsApp login (started from /auth/wa/start) has its own state, kept in the database; anything else is the web login below, unchanged.
    wa_login = await wa_auth.maybe_handle_callback(lambda: get_wa_channel().db, code, state, SWIGGY_AUTH_BASE, _app_base_url() + "/auth/callback")
    if wa_login is not None:
        return wa_login
    stored_state = request.session.get("oauth_state")
    if not state or state != stored_state:
        return HTMLResponse(
            "<h2>Auth error: invalid state parameter.</h2><p><a href='/'>Go back</a></p>",
            status_code=400,
        )

    verifier = request.session.pop("pkce_verifier", None)
    request.session.pop("oauth_state", None)
    # Re-validated on the way out too — defense in depth against a session
    # value ever ending up somewhere unexpected.
    next_path = _safe_next_path(request.session.pop("oauth_next", None))
    redirect_uri = _app_base_url() + "/auth/callback"
    client_id = request.session.pop("oauth_client_id", None) or await _get_swiggy_client_id()

    async with httpx.AsyncClient() as client:
        resp = await client.post(
            f"{SWIGGY_AUTH_BASE}/auth/token",
            data={
                "grant_type": "authorization_code",
                "code": code,
                "code_verifier": verifier,
                "redirect_uri": redirect_uri,
                "client_id": client_id,
            },
        )
        resp.raise_for_status()
        token_data = resp.json()

    expires_in = token_data.get("expires_in", 5 * 24 * 60 * 60)
    expires_at = (datetime.now(timezone.utc) + timedelta(seconds=expires_in)).isoformat()

    request.session[SESSION_TOKEN_KEY] = _seal_token(token_data["access_token"], expires_at)

    return RedirectResponse(next_path)


@app.get("/auth/status")
async def auth_status(request: Request):
    auth = _auth(request)
    return {"authenticated": bool(auth), "expires_at": auth[1] if auth else None}


@app.get("/auth/session-token")
async def auth_session_token(request: Request):
    """Cookie-only, same-origin (proxied) — hands the frontend an encrypted bearer
    for its direct cross-origin /api calls. The page never sees the Swiggy token
    itself. Swiggy issues no refresh token, so expiry means re-authorization,
    never a silent refresh."""
    auth = _session_auth(request)
    body = (
        {"authenticated": True, "token": request.session[SESSION_TOKEN_KEY], "expires_at": auth[1]}
        if auth
        else {"authenticated": False}
    )
    return JSONResponse(body, headers={"Cache-Control": "no-store"})


@app.get("/auth/logout")
async def auth_logout(request: Request):
    request.session.pop(SESSION_TOKEN_KEY, None)
    return RedirectResponse("/")


# ---------------------------------------------------------------------------
# Scan endpoint
# ---------------------------------------------------------------------------

# The scan pipeline itself lives in fridge_to_fork/scan_service.py; this route is the web wrapper (login, uploads, SSE).

@app.post("/api/scan")
async def scan(
    request: Request,
    file: UploadFile | None = File(None),
    fridge_photo_0: UploadFile | None = File(None),
    fridge_photo_1: UploadFile | None = File(None),
    fridge_photo_2: UploadFile | None = File(None),
    target_dish: str | None = Form(None),
    mode: str | None = Form(None),
    servings: int = Form(2),
    diet: str | None = Form(None),  # optional, comma-separated: veg, jain, eggless
    spice: str | None = Form(None),  # optional: mild, medium, hot
):
    if refusal := _login_required(request):
        return refusal
    scan_mode = mode
    pref_kwargs = _preference_kwargs(diet, spice)
    t_upload = time.time()
    # `file` is the legacy single-photo field (kept for backwards
    # compatibility); the multi-photo upload area sends up to 3 as
    # fridge_photo_0/1/2. Whichever arrived, end up with one ordered list —
    # identify_ingredients() always gets a plain list of paths.
    photo_uploads = [f for f in [file, fridge_photo_0, fridge_photo_1, fridge_photo_2] if f is not None]
    if len(photo_uploads) > scan_guard.MAX_PHOTOS:
        return scan_guard.too_many_photos()
    photo_bytes = []
    for upload in photo_uploads:
        data, problem = await scan_guard.read_checked_photo(upload)
        if problem:
            return problem
        photo_bytes.append(data)
    photo_suffixes = [Path(f.filename or "image.jpg").suffix or ".jpg" for f in photo_uploads]
    print(f"[TIMING] image_upload_handling: {time.time() - t_upload:.2f}s")

    async def stream():
        async with aclosing(scan_events(
            list(zip(photo_bytes, photo_suffixes)),
            target_dish=target_dish,
            mode=scan_mode,
            servings=servings,
            pref_kwargs=pref_kwargs,
            # Looked up here, on every request, so the module-level names stay the one place a test (or a hot fix) swaps them.
            identify=identify_ingredients,
            top_up=generate_top_up_suggestions,
            plan_runner=_run_plan_meals_stream,
            step1_timeout=STEP1_TIMEOUT_SECONDS,
        )) as events:
            async for event in events:
                if event["type"] == "auth_required":
                    request.session.pop(SESSION_TOKEN_KEY, None)  # the Swiggy token was refused: drop it
                yield _sse(event)

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


# ---------------------------------------------------------------------------
# Vision-only scan — used by the inline "Scan fridge" button inside the
# recipe checklist card to refresh have_it/missing status without
# re-running the whole plan_meals pipeline.
# ---------------------------------------------------------------------------

@app.post("/api/scan/vision-only")
async def scan_vision_only(request: Request, file: UploadFile = File(...)):
    if refusal := _login_required(request):
        return refusal
    img_bytes, problem = await scan_guard.read_checked_photo(file)
    if problem:
        return problem
    suffix = Path(file.filename or "image.jpg").suffix or ".jpg"
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
            tmp.write(img_bytes)
            tmp_path = tmp.name

        try:
            fridge = await asyncio.to_thread(identify_ingredients, tmp_path)
        except resilience.GeminiCallFailed:
            raise HTTPException(503, SCAN_FAILED_MESSAGE)
        except UnreadablePhoto:
            raise HTTPException(422, UNREADABLE_PHOTO_MESSAGE)

        return {
            "raw_description": fridge.raw_description,
            "ingredients": [
                {
                    "name": i.name,
                    "quantity": i.quantity or "",
                    "confidence": round(i.confidence * 100),
                }
                for i in sorted(fridge.ingredients, key=lambda x: -x.confidence)
            ],
        }
    finally:
        if tmp_path:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass


# ---------------------------------------------------------------------------
# Switching the active dish on an already-completed scan — reuses fridge
# contents /api/scan already detected, never re-runs the vision step.
# ---------------------------------------------------------------------------

class ReplanIngredientIn(BaseModel):
    name: str
    quantity: str = ""
    confidence: float = 1.0


class ReplanRecipeIngredientIn(BaseModel):
    name: str
    quantity: str = ""
    estimated_price_inr: int = 0
    category: str = "specialty"


class ReplanRequest(BaseModel):
    dish_name: str
    fridge_ingredients: list[ReplanIngredientIn] = []
    servings: int = 2
    # Present when the frontend already has full recipe data for dish_name
    # (the user clicked one of the Meal Suggestions cards, whose
    # recipe_ingredients arrived with the original /api/scan) — skips the
    # Gemini recipe-generation call entirely and only (re)computes the
    # deterministic fridge-match/staple fields plus top-up suggestions.
    # Omitted/empty means an arbitrary free-text dish, which must go through
    # plan_meals() to actually generate a recipe for it.
    recipe_ingredients: list[ReplanRecipeIngredientIn] = []
    cooking_steps: list[str] = []
    # Optional dietary preferences (see /api/scan); older clients send neither.
    diet: list[str] = []
    spice: str | None = None


@app.post("/api/replan")
async def replan(request: Request, body: ReplanRequest):
    if refusal := _login_required(request):
        return refusal
    dish_name = body.dish_name.strip()
    if not dish_name:
        raise HTTPException(400, "dish_name is required")

    fridge = FridgeContents(
        ingredients=[
            Ingredient(name=i.name, quantity=i.quantity, confidence=i.confidence)
            for i in body.fridge_ingredients
        ]
    )

    pref_kwargs = _preference_kwargs(body.diet, body.spice)

    if body.recipe_ingredients:
        meal = MealSuggestion(
            name=dish_name,
            description="",
            can_cook_now=True,
            cooking_steps=body.cooking_steps,
            recipe_ingredients=[
                RecipeIngredient(
                    name=ri.name, quantity=ri.quantity,
                    estimated_price_inr=ri.estimated_price_inr, category=ri.category,
                )
                for ri in body.recipe_ingredients
            ],
        )
        meal = classify_and_enrich_known_meal(meal, fridge)
        decision, reasoning = Decision.COOK, ""
    else:
        try:
            plan = await asyncio.to_thread(plan_meals, fridge, target_dish=dish_name, servings=body.servings, **pref_kwargs)
        except resilience.GeminiCallFailed:
            raise HTTPException(503, PLAN_FAILED_MESSAGE)
        meal = plan.recommended_meal
        if meal is None:
            raise HTTPException(502, "Could not plan this dish")
        decision, reasoning = plan.decision, plan.reasoning

    top_up_suggestions = await asyncio.to_thread(generate_top_up_suggestions, fridge, meal, decision, **pref_kwargs)

    return {
        "recommended_meal": meal.name,
        "reasoning": reasoning,
        "recipe_ingredients": _serialize_recipe_ingredients(meal.recipe_ingredients or []),
        "cooking_steps": meal.cooking_steps or [],
        "missing_ingredients": meal.missing_ingredients,
        "total_order_price_inr": meal.total_order_price_inr,
        "matched_fridge_items": meal.matched_fridge_items or [],
        "top_up_suggestions": top_up_suggestions,
    }


# ---------------------------------------------------------------------------
# Instamart groceries — staged search -> cart -> checkout (fridge_to_fork/instamart.py)
# ---------------------------------------------------------------------------

# WhatsApp channel (phase 1): 404 everywhere unless WA_ENABLED is on; server to server, so no web login or Origin check, and it has no Swiggy access.
app.include_router(make_wa_router())
app.include_router(wa_auth.make_router(lambda: get_wa_channel().db, _get_swiggy_client_id, SWIGGY_AUTH_BASE, lambda: _app_base_url() + "/auth/callback"))
app.include_router(make_instamart_router(_access_token))
app.include_router(make_food_router(_access_token))

# ---------------------------------------------------------------------------
# Fridge-scan persistence — vision-accuracy overhaul, Phase C
# (fridge_to_fork/db.py, fridge_to_fork/scan_routes.py). New endpoints only
# — the /api/scan handler above is unchanged and doesn't call any of this;
# nothing in the current frontend calls these routes yet either.
# ---------------------------------------------------------------------------

def _require_login(request: Request) -> None:
    """Dependency for routers whose every route needs a valid sealed session (the response is FastAPI's {"detail": ...})."""
    if not _auth(request):
        raise HTTPException(401, detail={"code": "auth_required", "message": "Connect your Swiggy account to continue."})


# The fridge-scan routes write to the database and nothing in the frontend calls them, so they are closed to anyone not signed in.
app.include_router(make_scan_router(), dependencies=[Depends(_require_login)])


# ---------------------------------------------------------------------------
# Order endpoint: only "cook" lives here now. Nothing is ordered through it: groceries use /api/instamart/* and the
# dish uses /api/food/* (staged flows that show the real cart and need an explicit confirmation).
# ---------------------------------------------------------------------------

@app.post("/api/order")
async def place_order(
    action: str = Form(...),  # "cook"; "order_dish" only tells a stale page to reload
    meal_name: str = Form(...),
):
    async def stream():
        if action == "cook":
            yield _sse({
                "type": "cook_confirmed",
                "message": "Great! Here is what to cook.",
            })
        elif action == "order_dish":
            # The agent-driven route this used to be is deleted; a page cached from before still calls it.
            yield _sse({"type": "error", "message": FOOD_MOVED_MESSAGE})
        else:
            yield _sse({"type": "error", "message": f"Unknown action: {action}"})
        yield _sse({"type": "complete"})

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
