"""Swiggy login for a WhatsApp user, next to the web login (app.py) and never instead of it.

  1. The bot makes a one-time link token for the verified sender and sends  APP_BASE_URL/auth/wa/start?t=<token>.  The identity comes from
     the signed webhook, never from the URL: the token only says "this login belongs to whoever the bot sent it to".
  2. /auth/wa/start spends the token (once), makes the PKCE pair on the server, keeps the sealed verifier against the OAuth state, and redirects
     to Swiggy with the one registered redirect URI. No cookies are involved.
  3. /auth/callback (app.py asks maybe_handle_callback first): if the state is one of ours it exchanges the code, SEALS the token, and shows a
     6-digit code. The token stays pending until that code is typed into WhatsApp by the same user; without this, an attacker could send a victim
     a login link and bind the victim's Swiggy account to the attacker's chat. Codes last 10 minutes, work once, and 5 wrong tries cancel the link.
"""

from __future__ import annotations

import base64
import hashlib
import secrets
import urllib.parse
from datetime import datetime, timedelta, timezone

import httpx
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse

from . import config, vault

DEFAULT_EXPIRES_IN = 5 * 24 * 60 * 60
_HEADERS = {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"}

_PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Fridge to Fork</title><style>body{{font:16px/1.5 system-ui,sans-serif;max-width:28rem;margin:12vh auto;padding:0 1.25rem;color:#1c1917}}
.code{{font:700 2.5rem/1.2 ui-monospace,monospace;letter-spacing:.35em;margin:1rem 0;padding:.75rem 1rem;background:#fff7ed;border-radius:.75rem;text-align:center}}
</style></head><body>{body}</body></html>"""


def _page(body: str, status: int = 200) -> HTMLResponse:
    return HTMLResponse(_PAGE.format(body=body), status_code=status, headers=_HEADERS)


def _problem(message: str, status: int = 400) -> HTMLResponse:
    return _page(f"<h2>That didn't work</h2><p>{message}</p><p>Go back to WhatsApp and ask for a new link.</p>", status)


def _pkce() -> tuple[str, str]:
    verifier = base64.urlsafe_b64encode(secrets.token_bytes(32)).rstrip(b"=").decode()
    return verifier, base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()


def _require_enabled() -> None:
    if not config.enabled():
        raise HTTPException(status_code=404)


def make_router(get_db, get_client_id, auth_base: str, redirect_uri) -> APIRouter:
    """`get_db()` is the channel's store; `get_client_id()` registers Swiggy's dynamic client once (the web app's function);
    `redirect_uri()` is the single registered callback address."""
    router = APIRouter(dependencies=[Depends(_require_enabled)], include_in_schema=False)

    @router.get("/auth/wa/start")
    async def start(t: str = ""):
        db = get_db()
        if not t or not db.persistent or not vault.configured():
            return _problem("This login link isn't valid.")
        verifier, challenge = _pkce()
        state = secrets.token_urlsafe(24)
        if await db.begin_oauth(vault.digest(t), vault.digest(state), vault.seal(verifier)) is None:
            return _problem("This login link has expired or was already used.")
        client_id = await db.get_client_id()
        if not client_id:
            try:
                client_id = await get_client_id()
            except (httpx.HTTPError, KeyError, ValueError):
                return _problem("I couldn't reach Swiggy to start the login.", 502)
            await db.set_client_id(client_id)
        params = urllib.parse.urlencode({
            "response_type": "code", "client_id": client_id, "redirect_uri": redirect_uri(), "code_challenge": challenge,
            "code_challenge_method": "S256", "state": state, "scope": "mcp:tools",
        })
        return RedirectResponse(f"{auth_base}/auth/authorize?{params}", headers=_HEADERS)

    return router


async def maybe_handle_callback(get_db, code: str, state: str, auth_base: str, redirect_uri: str):
    """The /auth/callback for a WhatsApp login, or None when `state` is not one of ours (the web path then runs, unchanged)."""
    if not state or not config.enabled():
        return None
    db = get_db()
    if not db.persistent or not await db.has_state(vault.digest(state)):
        return None
    state_hash = vault.digest(state)
    row = await db.take_state(state_hash)
    verifier = vault.unseal(row["sealed_verifier"]) if row else None
    client_id = await db.get_client_id()
    if row is None or not verifier or not client_id or not code:
        return _problem("Swiggy didn't finish the login, or the link was already used.")
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            resp = await client.post(f"{auth_base}/auth/token", data={
                "grant_type": "authorization_code", "code": code, "code_verifier": verifier, "redirect_uri": redirect_uri, "client_id": client_id})
            resp.raise_for_status()
            token_data = resp.json()
        access_token = token_data["access_token"]
    except (httpx.HTTPError, KeyError, ValueError):
        return _problem("Swiggy didn't accept the login.", 502)
    expires_in = token_data.get("expires_in")
    expires_in = expires_in if isinstance(expires_in, int) and expires_in > 0 else DEFAULT_EXPIRES_IN
    expires_at = datetime.now(timezone.utc) + timedelta(seconds=expires_in)
    pin = f"{secrets.randbelow(10**6):06d}"
    sealed = vault.seal_token(access_token, expires_at.isoformat())
    if not await db.finish_oauth(state_hash, vault.code_digest(row["key_hash"], pin), sealed, expires_at):
        return _problem("The login link expired.")
    return _page(f"<h2>Almost done</h2><p>Type this code in WhatsApp to finish connecting Swiggy:</p><div class=\"code\">{pin}</div>"
                 "<p>It works once and expires in 10 minutes. If you didn't ask for this, just close this page.</p>")
