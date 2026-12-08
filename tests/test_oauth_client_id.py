"""
The token exchange must use the client_id the login used. It lived only in process memory, so a callback landing on a
fresh process (Cloud Run starts and stops them freely) registered a second client and Swiggy would refuse the code.
No Swiggy calls: registration and the token endpoint are faked.
"""

import base64
import json
import urllib.parse
from unittest.mock import AsyncMock, MagicMock, patch

from fastapi.testclient import TestClient

import app as a


def token_endpoint():
    response = MagicMock()
    response.json.return_value = {"access_token": "swiggy-token", "expires_in": 3600}
    return AsyncMock(return_value=response)


def cookie_payload(client) -> dict:
    return json.loads(base64.b64decode(client.cookies.get("session").split(".")[0] + "=="))


def start_login(client) -> str:
    with patch.object(a, "_get_swiggy_client_id", AsyncMock(return_value="client-from-login")):
        login = client.get("/auth/login", follow_redirects=False)
    return urllib.parse.parse_qs(urllib.parse.urlsplit(login.headers["location"]).query)["state"][0]


def finish_login(client, state, fallback: AsyncMock):
    post = token_endpoint()
    with patch.object(a, "_get_swiggy_client_id", fallback), patch.object(a.httpx.AsyncClient, "post", post):
        response = client.get(f"/auth/callback?code=abc&state={state}", follow_redirects=False)
    return response, post


def test_callback_on_a_fresh_process_exchanges_with_the_login_client_id():
    client = TestClient(a.app, base_url="https://testserver")
    state = start_login(client)
    fresh_process = AsyncMock(return_value="a-second-registration")
    with patch.object(a, "_swiggy_client_id", None):
        response, post = finish_login(client, state, fresh_process)
    assert response.status_code == 307
    assert post.call_args.kwargs["data"]["client_id"] == "client-from-login"
    fresh_process.assert_not_called()
    assert "oauth_client_id" not in cookie_payload(client)  # spent with the rest of the login attempt


def test_the_login_cookie_holds_only_the_public_client_id_besides_what_it_already_held():
    client = TestClient(a.app, base_url="https://testserver")
    start_login(client)
    payload = cookie_payload(client)
    assert set(payload) == {"pkce_verifier", "oauth_state", "oauth_next", "oauth_client_id"}
    assert payload["oauth_client_id"] == "client-from-login"


def test_a_cookie_without_a_client_id_falls_back_to_the_process_one():
    client = TestClient(a.app, base_url="https://testserver")
    with patch.object(a, "_get_swiggy_client_id", AsyncMock(side_effect=a.httpx.ConnectError("down"))):
        client.get("/auth/login", follow_redirects=False)  # login failed before a client_id existed
    state = cookie_payload(client)["oauth_state"]
    response, post = finish_login(client, state, AsyncMock(return_value="process-client"))
    assert response.status_code == 307
    assert post.call_args.kwargs["data"]["client_id"] == "process-client"
