"""
Limits and closed doors on the routes that spend Gemini quota (fridge_to_fork/scan_guard.py). Gemini is mocked everywhere: a
refused request must be shown to have reached none of it.
"""

import io
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

import app as a
from fridge_to_fork import scan_guard
from fridge_to_fork.models import FridgeContents
from tests.login import TINY_JPEG, signed_in

PNG = b"\x89PNG\r\n\x1a\n" + bytes(20)
WEBP = b"RIFF" + bytes(4) + b"WEBP" + bytes(20)
PHOTO = {"fridge_photo_0": ("f.jpg", TINY_JPEG, "image/jpeg")}
GOOD_ORIGIN = "http://localhost:3000"
BAD_ORIGIN = "https://evil.example"


def token(seed: str) -> str:
    expires = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
    return a._seal_token(f"swiggy-{seed}", expires)


def user(seed="one") -> TestClient:
    c = TestClient(a.app)
    c.headers["Authorization"] = f"Bearer {token(seed)}"
    return c


@pytest.fixture(autouse=True)
def no_third_party_keys(monkeypatch):
    """app.py loads .env on import: without this a developer's real keys would make these tests call Gemini and YouTube."""
    for name in ("GEMINI_SUGGESTIONS_API_KEY", "YOUTUBE_API_KEY", "GOOGLE_API_KEY"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def gemini():
    vision = MagicMock(return_value=FridgeContents(ingredients=[]))
    with patch.object(a, "identify_ingredients", vision), \
         patch.object(a, "_run_plan_meals_stream", lambda *args, **kw: args[3].put(("done", None))):
        yield vision


def post_scan(c, **kw):
    return c.post("/api/scan", files=kw.pop("files", PHOTO), data={"servings": "2"}, **kw)


# ---- rate limit ---------------------------------------------------------------------------------------------------------

def test_the_seventh_scan_in_ten_minutes_gets_a_429(gemini):
    c = user()
    assert [post_scan(c).status_code for _ in range(6)] == [200] * 6
    r = post_scan(c)
    assert r.status_code == 429
    assert r.json()["error"]["code"] == "rate_limited"
    assert 1 <= int(r.headers["retry-after"]) <= 600


def test_the_limit_is_per_user_not_shared(gemini):
    first = user("a")
    for _ in range(6):
        post_scan(first)
    assert post_scan(first).status_code == 429
    assert post_scan(user("b")).status_code == 200


def test_limits_come_from_env_vars(gemini, monkeypatch):
    monkeypatch.setenv("SCAN_LIMIT_PER_10_MIN", "2")
    c = user()
    assert [post_scan(c).status_code for _ in range(3)] == [200, 200, 429]


def test_the_daily_limit_applies_after_the_window_moves_on():
    now = [0.0]
    limiter = scan_guard.RateLimiter(clock=lambda: now[0])
    for i in range(30):
        now[0] = i * 700.0  # one every 11+ minutes: never trips the 10 minute window
        assert limiter.check("scan", "u", 6, 30) is None
    now[0] += 700.0
    wait = limiter.check("scan", "u", 6, 30)
    assert wait is not None and wait > 600
    now[0] += 86400.0
    assert limiter.check("scan", "u", 6, 30) is None


def test_the_key_is_a_hash_and_the_token_is_never_logged(gemini, capsys):
    c = user("secretseed")
    raw = a._access_token(post_scan(c).request) if False else "swiggy-secretseed"
    assert raw not in scan_guard.user_key(raw)
    assert len(scan_guard.user_key(raw)) == 32
    for _ in range(7):
        post_scan(c)
    out = capsys.readouterr()
    assert raw not in out.out + out.err
    assert c.headers["Authorization"].split()[1] not in out.out + out.err


@pytest.mark.parametrize("path,kw", [
    ("/api/replan", {"json": {"dish_name": "Poha"}}),
])
def test_replan_has_its_own_larger_bucket(gemini, path, kw):
    c = user()
    with patch.object(a, "plan_meals", side_effect=a.resilience.GeminiCallFailed("quota")):
        statuses = [c.post(path, **kw).status_code for _ in range(8)]
    assert 429 not in statuses  # 6 would trip the scan bucket; replans have 20 per 10 minutes


def test_dish_suggestions_is_limited(monkeypatch):
    monkeypatch.setenv("SUGGEST_LIMIT_PER_10_MIN", "2")
    c = user()
    assert [c.get("/api/dish-suggestions?q=pa").status_code for _ in range(3)] == [200, 200, 429]


# ---- concurrency --------------------------------------------------------------------------------------------------------

def test_a_burst_beyond_the_concurrency_cap_is_turned_away(gemini, monkeypatch):
    monkeypatch.setenv("SCAN_MAX_CONCURRENT", "2")
    a.scan_slots.in_use = 2
    r = post_scan(user())
    assert r.status_code == 503 and r.json()["error"]["code"] == "busy" and "retry-after" in r.headers
    gemini.assert_not_called()


def test_the_slot_is_released_after_a_scan(gemini, monkeypatch):
    monkeypatch.setenv("SCAN_MAX_CONCURRENT", "1")
    c = user()
    assert post_scan(c).status_code == 200
    assert a.scan_slots.in_use == 0
    assert post_scan(c).status_code == 200


# ---- uploads --------------------------------------------------------------------------------------------------------------

def test_login_is_checked_before_the_body_is_looked_at(gemini):
    with patch.object(scan_guard, "read_checked_photo") as read:
        r = TestClient(a.app).post("/api/scan", files=PHOTO, headers={"content-length": "999999999"})
    assert r.status_code == 401
    read.assert_not_called()


def test_a_declared_oversize_body_is_refused_unread(gemini, monkeypatch):
    monkeypatch.setenv("SCAN_MAX_BODY_BYTES", "1000")
    with patch.object(scan_guard, "read_checked_photo") as read:
        r = user().post("/api/scan", files={"fridge_photo_0": ("f.jpg", TINY_JPEG + bytes(5000), "image/jpeg")})
    assert r.status_code == 413
    read.assert_not_called()


def test_a_body_without_a_length_is_cut_off_as_it_arrives(gemini, monkeypatch):
    monkeypatch.setenv("SCAN_MAX_BODY_BYTES", "1000")

    def chunks():
        for _ in range(10):
            yield b"x" * 500

    with patch.object(scan_guard, "read_checked_photo") as read:
        r = user().post("/api/scan", content=chunks(), headers={"content-type": "multipart/form-data; boundary=zz"})
    assert r.status_code == 413
    read.assert_not_called()


def test_a_photo_over_its_own_cap_is_refused(gemini, monkeypatch):
    monkeypatch.setenv("SCAN_MAX_PHOTO_BYTES", "100")
    r = post_scan(user(), files={"fridge_photo_0": ("f.jpg", TINY_JPEG + bytes(200), "image/jpeg")})
    assert r.status_code == 413
    gemini.assert_not_called()


@pytest.mark.parametrize("name,data", [("a.jpg", TINY_JPEG), ("a.png", PNG), ("a.webp", WEBP)])
def test_jpeg_png_and_webp_pass(gemini, name, data):
    assert post_scan(user(), files={"fridge_photo_0": (name, data, "application/octet-stream")}).status_code == 200


@pytest.mark.parametrize("data", [b"just text pretending", b"GIF89a" + bytes(20), b"%PDF-1.7" + bytes(20), b"RIFF" + bytes(4) + b"WAVE" + bytes(20), b""])
def test_the_bytes_decide_not_the_name_or_declared_type(gemini, data):
    r = post_scan(user(), files={"fridge_photo_0": ("fridge.jpg", data, "image/jpeg")})
    assert r.status_code == 415 and r.json()["error"]["code"] == "bad_photo_type"
    gemini.assert_not_called()


def test_more_than_three_photos_is_refused(gemini):
    files = {f"fridge_photo_{i}": ("f.jpg", TINY_JPEG, "image/jpeg") for i in range(3)}
    files["file"] = ("f.jpg", TINY_JPEG, "image/jpeg")
    r = post_scan(user(), files=files)
    assert r.status_code == 400 and r.json()["error"]["code"] == "too_many_photos"


def test_vision_only_checks_the_bytes_too(gemini):
    c = user()
    assert c.post("/api/scan/vision-only", files={"file": ("f.jpg", b"nope", "image/jpeg")}).status_code == 415
    assert c.post("/api/scan/vision-only", files={"file": ("f.jpg", TINY_JPEG, "image/jpeg")}).status_code == 200


# ---- routes that were open ----------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("method,path", [
    ("get", "/api/youtube?dish=poha"),
    ("post", "/api/fridge-scans"), ("get", "/api/fridge-scans/1"), ("post", "/api/fridge-scans/1/confirm"),
])
def test_routes_that_spend_a_quota_or_write_data_need_login(method, path):
    r = getattr(TestClient(a.app), method)(path)
    assert r.status_code == 401


def test_the_lookup_routes_work_signed_in():
    c = signed_in(TestClient(a.app))
    assert c.get("/api/youtube?dish=poha").status_code == 200


def test_the_photo_lookup_routes_are_gone():
    c = signed_in(TestClient(a.app))
    for path in ("/api/dish-image?dish=poha", "/api/ingredient-image?name=egg"):
        assert c.get(path).status_code == 404


def test_health_and_auth_status_stay_open():
    c = TestClient(a.app)
    assert c.get("/health").status_code == 200 and c.get("/auth/status").status_code == 200


# ---- cross-site starts --------------------------------------------------------------------------------------------------------

def test_a_post_from_another_site_is_refused_even_with_a_valid_login(gemini):
    r = post_scan(user(), headers={"Origin": BAD_ORIGIN})
    assert r.status_code == 403 and r.json()["error"]["code"] == "bad_origin"
    gemini.assert_not_called()


def test_the_cookie_alone_cannot_start_a_scan_from_another_site(gemini):
    """Same attack as a visitor's browser would make: the session cookie rides along, the Origin is the attacker's."""
    c = TestClient(a.app)
    with patch.object(a, "_unseal", return_value=("tok", "x")):
        r = c.post("/api/scan", files=PHOTO, headers={"Origin": BAD_ORIGIN, "Cookie": "session=anything"})
    assert r.status_code == 403
    gemini.assert_not_called()


@pytest.mark.parametrize("origin", [GOOD_ORIGIN, None])
def test_the_frontend_origin_and_non_browser_callers_still_work(gemini, origin):
    headers = {"Origin": origin} if origin else {}
    assert post_scan(user(), headers=headers).status_code == 200


def test_preflight_from_the_frontend_origin_still_works():
    r = TestClient(a.app).options("/api/scan", headers={
        "Origin": GOOD_ORIGIN, "Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "authorization",
    })
    assert r.status_code == 200
    assert r.headers["access-control-allow-origin"] == GOOD_ORIGIN
    assert r.headers["access-control-allow-credentials"] == "true"
    assert "authorization" in r.headers["access-control-allow-headers"].lower()


def test_a_refusal_still_carries_cors_headers_so_the_page_can_read_it(gemini):
    r = TestClient(a.app).post("/api/scan", files=PHOTO, headers={"Origin": GOOD_ORIGIN})
    assert r.status_code == 401 and r.headers["access-control-allow-origin"] == GOOD_ORIGIN
    c = user()
    for _ in range(6):
        post_scan(c)
    r = post_scan(c, headers={"Origin": GOOD_ORIGIN})
    assert r.status_code == 429 and r.headers["access-control-allow-origin"] == GOOD_ORIGIN


# ---- what counts toward the limit -----------------------------------------------------------------------------------------

def _six_good_scans_still_fit(c):
    assert [post_scan(c).status_code for _ in range(6)] == [200] * 6


def test_scans_refused_before_gemini_do_not_use_the_allowance(gemini):
    c = user()
    bad_type = {"fridge_photo_0": ("f.jpg", b"not an image", "image/jpeg")}
    many = {f"fridge_photo_{i}": ("f.jpg", TINY_JPEG, "image/jpeg") for i in range(3)}
    many["file"] = ("f.jpg", TINY_JPEG, "image/jpeg")
    for _ in range(8):
        assert post_scan(c, files=bad_type).status_code == 415
        assert post_scan(c, files=many).status_code == 400
    gemini.assert_not_called()
    _six_good_scans_still_fit(c)


def test_oversize_uploads_do_not_use_the_allowance(gemini, monkeypatch):
    c = user()
    monkeypatch.setenv("SCAN_MAX_PHOTO_BYTES", "100")
    for _ in range(8):
        assert post_scan(c, files={"fridge_photo_0": ("f.jpg", TINY_JPEG + bytes(200), "image/jpeg")}).status_code == 413
    monkeypatch.setenv("SCAN_MAX_BODY_BYTES", "1000")
    for _ in range(8):
        assert post_scan(c, files={"fridge_photo_0": ("f.jpg", TINY_JPEG + bytes(5000), "image/jpeg")}).status_code == 413
    monkeypatch.delenv("SCAN_MAX_PHOTO_BYTES")
    monkeypatch.delenv("SCAN_MAX_BODY_BYTES")
    _six_good_scans_still_fit(c)


def test_a_crash_on_our_side_does_not_use_the_allowance(gemini):
    c = TestClient(a.app, raise_server_exceptions=False)
    c.headers["Authorization"] = f"Bearer {token('one')}"
    with patch.object(scan_guard, "read_checked_photo", side_effect=RuntimeError("our bug")):
        assert [post_scan(c).status_code for _ in range(8)] == [500] * 8
    _six_good_scans_still_fit(c)


def test_a_busy_turn_away_does_not_use_the_allowance(gemini, monkeypatch):
    c = user()
    monkeypatch.setenv("SCAN_MAX_CONCURRENT", "1")
    a.scan_slots.in_use = 1  # someone else's scan is in flight
    for _ in range(8):
        assert post_scan(c).status_code == 503
    a.scan_slots.in_use = 0
    monkeypatch.delenv("SCAN_MAX_CONCURRENT")
    _six_good_scans_still_fit(c)


def test_a_scan_that_reached_gemini_and_failed_still_counts(gemini):
    gemini.side_effect = RuntimeError("gemini is down")
    c = user()
    assert [post_scan(c).status_code for _ in range(6)] == [200] * 6  # the failure is reported inside the stream
    assert gemini.call_count == 6
    assert post_scan(c).status_code == 429
