"""
Routes that spend Gemini quota need a valid sealed Swiggy session (bearer or cookie), checked locally by token_vault.
Gemini is mocked and Swiggy is never called.
"""

from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient

import app as a
from tests.login import TINY_JPEG
from fridge_to_fork.models import FridgeContents

AUTH_REQUIRED = {"ok": False, "error": {"code": "auth_required", "message": "Connect your Swiggy account to continue."}}
PHOTO = {"fridge_photo_0": ("f.jpg", TINY_JPEG, "image/jpeg")}
ROUTES = [
    ("post", "/api/scan", {"files": PHOTO}),
    ("post", "/api/scan/vision-only", {"files": {"file": ("f.jpg", TINY_JPEG, "image/jpeg")}}),
    ("post", "/api/replan", {"json": {"dish_name": "Poha"}}),
    ("get", "/api/dish-suggestions?q=pan", {}),
]


def sealed(minutes: int) -> str:
    return a._seal_token("swiggy-token", (datetime.now(timezone.utc) + timedelta(minutes=minutes)).isoformat())


@pytest.fixture
def gemini():
    """Every Gemini entry point of those routes, so a rejected request can be shown to have reached none of them."""
    vision = MagicMock(return_value=FridgeContents(ingredients=[]))
    plan = MagicMock(side_effect=a.resilience.GeminiCallFailed("quota"))
    suggest = MagicMock()
    suggest.return_value.models.generate_content.return_value.text = '["Paneer"]'
    with patch.object(a, "identify_ingredients", vision), patch.object(a, "plan_meals", plan), \
         patch.object(a, "_run_plan_meals_stream", lambda *args, **kw: args[3].put(("done", None))), \
         patch.object(a.genai, "Client", suggest), patch.dict(a.os.environ, {"GEMINI_SUGGESTIONS_API_KEY": "k"}):
        yield vision, plan, suggest


@pytest.mark.parametrize("method,url,kwargs", ROUTES)
@pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer not-a-sealed-token"}, "expired"])
def test_rejected_without_a_valid_session(gemini, method, url, kwargs, headers):
    if headers == "expired":
        headers = {"Authorization": f"Bearer {sealed(-5)}"}
    response = getattr(TestClient(a.app), method)(url, headers=headers, **kwargs)
    assert (response.status_code, response.json()) == (401, AUTH_REQUIRED)
    assert not any(mock.called for mock in gemini)


@pytest.mark.parametrize("method,url,kwargs", ROUTES)
def test_allowed_with_a_valid_bearer(gemini, method, url, kwargs):
    with patch.object(a.httpx.AsyncClient, "send", AsyncMock(side_effect=AssertionError("no Swiggy call"))):
        response = getattr(TestClient(a.app), method)(url, headers={"Authorization": f"Bearer {sealed(60)}"}, **kwargs)
    assert response.status_code != 401
    assert any(mock.called for mock in gemini)


def test_allowed_with_the_session_cookie(gemini):
    client = TestClient(a.app, base_url="https://testserver", follow_redirects=False)
    token = MagicMock()
    token.json.return_value = {"access_token": "swiggy-token", "expires_in": 3600}
    with patch.object(a, "_get_swiggy_client_id", AsyncMock(return_value="cid")), \
         patch.object(a.httpx.AsyncClient, "post", AsyncMock(return_value=token)):
        location = client.get("/auth/login").headers["location"]
        client.get(f"/auth/callback?code=abc&state={location.split('state=')[1].split('&')[0]}")
    assert client.get("/api/dish-suggestions?q=pan").json() == {"suggestions": ["Paneer"]}
