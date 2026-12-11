"""Swiggy login from the chat: the one-time link, PKCE, the callback, the 6-digit code echo, and what an attacker cannot do.
The Swiggy token endpoint is faked (no network); the database is in memory."""
import asyncio
import re
import urllib.parse

import pytest
from fastapi.testclient import TestClient

import app as a
from fridge_to_fork.wa import auth, vault, webhook
from fridge_to_fork.wa.store import MemoryStore
from tests.wa_fakes import (
    ALICE, BOB, FakeMeta, FakeSwiggy, FakeSwiggyAuthClient, button_msg, env, good_identify, good_planner, link_of, list_msg, make_swiggy_channel, meal, send,
    text_msg, vault_env,
)


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    env(monkeypatch, WA_ALLOWED_USERS=f"{ALICE},{BOB}")
    vault_env(monkeypatch)
    FakeSwiggyAuthClient.posts.clear()


def run(coro):
    return asyncio.run(coro)


def option(meta, suffix):
    return next(i for i in meta.option_ids() if i.endswith(suffix))


async def start_order_and_get_link(ch, meta):
    await send(ch, text_msg(ALICE, "Egg curry"))
    await send(ch, button_msg(ALICE, option(meta, ":order")))
    return link_of(meta)


def web_leg(ch, link: str, *, db=None) -> str | None:
    """What the user does in the browser: open the link, get sent to Swiggy, come back with a code. Returns the 6-digit code shown, or None."""
    webhook.set_channel(ch)
    real = auth.httpx.AsyncClient
    auth.httpx.AsyncClient = FakeSwiggyAuthClient  # only for the browser's leg: the Graph client must keep its own transport
    try:
        with TestClient(a.app) as client:
            r = client.get(link.replace("https://app.example.test", ""), follow_redirects=False)
            if r.status_code != 307:
                return None
            query = urllib.parse.parse_qs(urllib.parse.urlsplit(r.headers["location"]).query)
            assert query["code_challenge_method"] == ["S256"] and query["redirect_uri"] == ["https://app.example.test/auth/callback"]
            callback = client.get("/auth/callback", params={"code": "swiggy-auth-code", "state": query["state"][0]})
            match = re.search(r'class="code">(\d{6})<', callback.text)
            return match.group(1) if match else None
    finally:
        auth.httpx.AsyncClient = real
        webhook.set_channel(None)


def test_full_login_with_the_code_echo_then_the_order_carries_on():
    async def go():
        meta, swiggy, db = FakeMeta(), FakeSwiggy(), MemoryStore(persistent=True)
        await db.set_client_id("client-1")
        ch = make_swiggy_channel(meta, swiggy, db, identify=good_identify(), plan_runner=good_planner([meal("Egg curry")]))
        link = await start_order_and_get_link(ch, meta)
        assert "Tap the button and log in to Swiggy" in meta.texts()[-1] and "/auth/wa/start?t=" in link
        assert swiggy.calls == []  # nothing reaches Swiggy before the login is finished
        code = web_leg(ch, link)
        assert code and len(code) == 6
        assert FakeSwiggyAuthClient.posts[0]["code_verifier"] and FakeSwiggyAuthClient.posts[0]["client_id"] == "client-1"
        assert swiggy.calls == [] and await db.get_token(vault.key_hash(ALICE)) is None  # the token is still pending: the code has not been typed
        await send(ch, text_msg(ALICE, code))
        assert "Connected to Swiggy. It lasts about 5 days. Say logout to disconnect any time." in meta.texts()
        assert await db.get_token(vault.key_hash(ALICE)) is not None
        assert swiggy.names()[0] == "addresses"  # and the order carried on by itself
        sealed = await db.get_token(vault.key_hash(ALICE))
        assert "swiggy-access-token-1" not in sealed and vault.unseal_token(sealed)[0] == "swiggy-access-token-1"
    run(go())


def test_the_link_works_once_only():
    async def go():
        meta, db = FakeMeta(), MemoryStore(persistent=True)
        await db.set_client_id("client-1")
        ch = make_swiggy_channel(meta, db=db, identify=good_identify(), plan_runner=good_planner([meal("Egg curry")]))
        link = await start_order_and_get_link(ch, meta)
        assert web_leg(ch, link)
        assert web_leg(ch, link) is None  # replaying the one-time token
    run(go())


def test_an_expired_link_does_not_start_a_login():
    async def go():
        from datetime import timedelta
        meta, db = FakeMeta(), MemoryStore(persistent=True)
        ch = make_swiggy_channel(meta, db=db, identify=good_identify(), plan_runner=good_planner([meal("Egg curry")]))
        link = await start_order_and_get_link(ch, meta)
        for row in db.links.values():
            row["expires_at"] -= timedelta(minutes=11)
        assert web_leg(ch, link) is None
    run(go())


def test_a_wrong_code_counts_down_and_five_cancel_the_link_even_for_the_right_code():
    async def go():
        meta, db = FakeMeta(), MemoryStore(persistent=True)
        await db.set_client_id("client-1")
        ch = make_swiggy_channel(meta, db=db, identify=good_identify(), plan_runner=good_planner([meal("Egg curry")]))
        link = await start_order_and_get_link(ch, meta)
        code = web_leg(ch, link)
        wrong = "000000" if code != "000000" else "111111"
        await send(ch, text_msg(ALICE, wrong))
        assert meta.texts()[-1] == "That code isn't right. 4 tries left."
        for _ in range(3):
            await send(ch, text_msg(ALICE, wrong))
        assert meta.texts()[-1] == "That code isn't right. 1 try left."
        await send(ch, text_msg(ALICE, wrong))
        assert meta.texts()[-1].startswith("Too many wrong codes, so I've cancelled that login.")
        await send(ch, text_msg(ALICE, code))
        assert await db.get_token(vault.key_hash(ALICE)) is None  # the right code is dead too
    run(go())


def test_someone_else_cannot_complete_a_login_started_for_another_user():
    async def go():
        meta, db = FakeMeta(), MemoryStore(persistent=True)
        await db.set_client_id("client-1")
        ch = make_swiggy_channel(meta, db=db, identify=good_identify(), plan_runner=good_planner([meal("Egg curry")]))
        link = await start_order_and_get_link(ch, meta)
        code = web_leg(ch, link)  # Alice's login, finished in a browser; the code is shown to whoever holds that browser
        await send(ch, text_msg(BOB, code))  # Bob (also allowed) types it into his own chat
        assert await db.get_token(vault.key_hash(BOB)) is None and await db.get_token(vault.key_hash(ALICE)) is None
        assert meta.texts()[-1].startswith("Send a photo")  # to Bob it is just a number: no pending login, nothing bound
        await send(ch, text_msg(ALICE, code))
        assert await db.get_token(vault.key_hash(ALICE)) is not None  # and Alice's code still works for Alice
    run(go())


def test_a_callback_with_an_unknown_state_falls_through_to_the_web_login():
    async def go():
        meta, db = FakeMeta(), MemoryStore(persistent=True)
        ch = make_swiggy_channel(meta, db=db)
        webhook.set_channel(ch)
        try:
            with TestClient(a.app) as client:
                r = client.get("/auth/callback", params={"code": "x", "state": "not-ours"})
        finally:
            webhook.set_channel(None)
        assert r.status_code == 400 and "invalid state" in r.text  # the web path answered, unchanged
    run(go())


def test_the_kill_switch_hides_the_wa_login_endpoints(monkeypatch):
    monkeypatch.setenv("WA_ENABLED", "0")
    with TestClient(a.app) as client:
        assert client.get("/auth/wa/start", params={"t": "x"}, follow_redirects=False).status_code == 404


def test_without_a_database_or_vault_there_is_no_swiggy_login_and_the_chat_says_so():
    async def go():
        meta = FakeMeta()
        from tests.wa_fakes import make_channel
        ch = make_channel(meta, identify=good_identify(), plan_runner=good_planner([meal("Egg curry")]))  # in-memory, not durable: phase 1 mode
        await send(ch, text_msg(ALICE, "Egg curry"))
        await send(ch, button_msg(ALICE, option(meta, ":order")))
        assert "isn't switched on yet" in meta.texts()[-1]
        await send(ch, text_msg(ALICE, "my orders"))
        assert "isn't switched on yet" in meta.texts()[-1]
    run(go())


def test_logout_removes_the_token_and_swiggy_is_not_called_after():
    async def go():
        meta, swiggy, db = FakeMeta(), FakeSwiggy(), MemoryStore(persistent=True)
        ch = make_swiggy_channel(meta, swiggy, db)
        kh = vault.key_hash(ALICE)
        from datetime import timedelta
        await db.put_token(kh, vault.seal_token("tok", (db.clock() + timedelta(days=5)).isoformat()), db.clock() + timedelta(days=5))
        await send(ch, text_msg(ALICE, "logout"))
        assert meta.texts()[-1] == "Disconnected from Swiggy. Your saved recipes and preferences are still here." and await db.get_token(kh) is None
        await send(ch, text_msg(ALICE, "my orders"))  # not connected any more: a login link, no Swiggy call
        assert swiggy.calls == [] and meta.last()["interactive"]["type"] == "cta_url"
    run(go())
