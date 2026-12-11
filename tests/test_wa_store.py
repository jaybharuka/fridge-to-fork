"""The WhatsApp store contract, run against MemoryStore always and against Postgres when TEST_DATABASE_URL is set (a throwaway database:
the tables are dropped first). To run the Postgres half: docker run --rm -p 5433:5432 -e POSTGRES_PASSWORD=t postgres:16, then
TEST_DATABASE_URL=postgresql://postgres:t@localhost:5433/postgres pytest tests/test_wa_store.py"""
import asyncio
import os
from datetime import datetime, timedelta, timezone

import pytest

from fridge_to_fork.wa import store as store_mod, vault
from fridge_to_fork.wa.store import MemoryStore

PG = os.environ.get("TEST_DATABASE_URL", "")


class Clock:
    def __init__(self):
        self.now = datetime(2026, 12, 12, 10, 0, tzinfo=timezone.utc)

    def __call__(self):
        return self.now

    def advance(self, **kw):
        self.now += timedelta(**kw)


def run(coro):
    return asyncio.run(coro)


@pytest.fixture(params=["memory", pytest.param("postgres", marks=pytest.mark.skipif(not PG, reason="TEST_DATABASE_URL not set"))])
def make(request):
    async def build():
        clock = Clock()
        if request.param == "memory":
            return MemoryStore(clock=clock), clock
        from fridge_to_fork.wa.store_pg import PgStore
        s = PgStore(PG)
        pool = await s._p()
        await pool.execute("DROP TABLE IF EXISTS wa_users, wa_sessions, wa_saved_recipes, wa_swiggy_tokens, wa_link_states, wa_oauth_client, wa_events")
        await s.migrate()
        s.clock = clock
        return s, clock
    return build


def test_wamid_is_seen_once_and_forgotten_after_eight_days(make):
    async def go():
        s, clock = await make()
        assert await s.first_time("w1") and not await s.first_time("w1")
        clock.advance(days=9)
        await s.purge()
        assert await s.first_time("w1")
    run(go())


def test_session_round_trip_and_two_hour_ttl(make):
    async def go():
        s, clock = await make()
        await s.save_session("u", "pick_dish", {"dish": "egg curry", "n": [1, 2]})
        got = await s.load_session("u")
        assert got["state"] == "pick_dish" and got["context"] == {"dish": "egg curry", "n": [1, 2]}
        clock.advance(hours=2, minutes=1)
        assert await s.load_session("u") is None
    run(go())


def test_prefs_round_trip_and_delete_user_removes_everything(make):
    async def go():
        s, clock = await make()
        await s.set_prefs("u", {"diet": "veg", "servings": 3})
        assert await s.get_prefs("u") == {"diet": "veg", "servings": 3}
        await s.save_session("u", "idle", {})
        await s.add_saved("u", {"title": "Egg curry"})
        await s.put_token("u", "sealed", clock() + timedelta(days=5))
        await s.create_link("th", "u", "swiggy_login")
        await s.delete_user("u")
        assert await s.get_prefs("u") == {} and await s.load_session("u") is None and await s.list_saved("u") == []
        assert await s.get_token("u") is None and not await s.has_state("x") and not await s.has_pending_code("u")
    run(go())


def test_saved_recipes_cap_at_twenty_replace_same_title_and_delete(make):
    async def go():
        s, _ = await make()
        for i in range(20):
            assert await s.add_saved("u", {"title": f"Dish {i}"}) == "ok"
        assert await s.add_saved("u", {"title": "Dish 21"}) == "full"
        assert await s.add_saved("u", {"title": "dish 3", "steps": ["new"]}) == "dup"
        rows = await s.list_saved("u")
        assert len(rows) == 20 and next(r for r in rows if r["recipe"]["title"] == "dish 3")["recipe"]["steps"] == ["new"]
        assert await s.delete_saved("u", rows[0]["id"]) and not await s.delete_saved("u", rows[0]["id"])
        assert len(await s.list_saved("u")) == 19 and await s.list_saved("other") == []
        assert await s.add_saved("u", {"title": "Dish 21"}) == "ok"
    run(go())


def test_token_is_deleted_at_expiry(make):
    async def go():
        s, clock = await make()
        await s.put_token("u", "sealed", clock() + timedelta(days=5))
        assert await s.get_token("u") == "sealed"
        clock.advance(days=5, seconds=1)
        assert await s.get_token("u") is None
        assert await s.get_token("u") is None
    run(go())


def test_link_token_is_single_use_and_expires(make):
    async def go():
        s, clock = await make()
        await s.create_link("th", "u", "swiggy_login")
        assert await s.begin_oauth("th", "sh", "sealedverifier") == "u"
        assert await s.begin_oauth("th", "sh2", "v") is None  # replay of the one-time token
        await s.create_link("th2", "u", "swiggy_login")
        clock.advance(minutes=11)
        assert await s.begin_oauth("th2", "sh3", "v") is None  # expired
    run(go())


def test_oauth_state_gives_the_verifier_once_and_the_code_works_once(make):
    async def go():
        s, clock = await make()
        await s.create_link("th", "u", "swiggy_login")
        await s.begin_oauth("th", "sh", "sv")
        assert await s.has_state("sh") and not await s.has_state("nope")
        assert await s.take_state("sh") == {"key_hash": "u", "sealed_verifier": "sv"}
        assert await s.take_state("sh") is None  # the callback cannot be replayed
        exp = clock() + timedelta(days=5)
        assert await s.finish_oauth("sh", "codehash", "sealedtoken", exp)
        assert await s.has_pending_code("u")
        assert await s.check_code("someone-else", "codehash") == ("none", 0)  # a foreign user cannot take it
        status, payload = await s.check_code("u", "codehash")
        assert status == "ok" and payload[0] == "sealedtoken"
        assert await s.check_code("u", "codehash") == ("none", 0)  # single use
    run(go())


def test_five_wrong_codes_cancel_the_link_and_a_code_expires_after_ten_minutes(make):
    async def go():
        s, clock = await make()
        await s.create_link("th", "u", "swiggy_login")
        await s.begin_oauth("th", "sh", "sv")
        await s.finish_oauth("sh", "right", "tok", clock() + timedelta(days=5))
        for left in (4, 3, 2, 1):
            assert await s.check_code("u", "bad") == ("wrong", left)
        assert await s.check_code("u", "bad") == ("locked", 0)
        assert await s.check_code("u", "right") == ("none", 0)  # even the right code is dead now
        await s.create_link("th2", "u", "swiggy_login")
        await s.begin_oauth("th2", "sh2", "sv")
        await s.finish_oauth("sh2", "right", "tok", clock() + timedelta(days=5))
        clock.advance(minutes=11)
        assert await s.check_code("u", "right") == ("none", 0)
    run(go())


def test_oauth_client_registration_is_kept(make):
    async def go():
        s, _ = await make()
        assert await s.get_client_id() is None
        await s.set_client_id("abc")
        await s.set_client_id("def")
        assert await s.get_client_id() == "def"
    run(go())


def test_make_store_without_database_url_is_the_memory_store(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    assert isinstance(store_mod.make_store(), MemoryStore) and not store_mod.make_store().persistent


# ---- the vault -------------------------------------------------------------------------------------------------------------

def _key():
    from cryptography.fernet import Fernet
    return Fernet.generate_key().decode()


def test_vault_round_trip_rotation_and_tamper(monkeypatch):
    old, new = _key(), _key()
    monkeypatch.setenv("WA_VAULT_KEYS", old)
    blob = vault.seal_token("tok123", (datetime.now(timezone.utc) + timedelta(days=5)).isoformat())
    assert vault.unseal_token(blob)[0] == "tok123" and "tok123" not in blob
    monkeypatch.setenv("WA_VAULT_KEYS", f"{new},{old}")  # rotated: new first, old still decrypts
    assert vault.unseal_token(blob)[0] == "tok123"
    fresh = vault.seal_token("tok456", (datetime.now(timezone.utc) + timedelta(days=5)).isoformat())
    monkeypatch.setenv("WA_VAULT_KEYS", new)  # the old key retired: the old blob is dead, the new one lives
    assert vault.unseal_token(blob) is None and vault.unseal_token(fresh)[0] == "tok456"
    assert vault.unseal_token(fresh[:-4] + "AAAA") is None and vault.unseal_token("garbage") is None


def test_vault_expired_token_and_missing_keys(monkeypatch):
    monkeypatch.setenv("WA_VAULT_KEYS", _key())
    expired = vault.seal_token("t", (datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat())
    assert vault.unseal_token(expired) is None
    monkeypatch.delenv("WA_VAULT_KEYS")
    assert not vault.configured()
    with pytest.raises(vault.VaultUnavailable):
        vault.seal("x")
    assert vault.unseal("anything") is None


def test_key_hash_is_stable_keyed_and_hides_the_key(monkeypatch):
    monkeypatch.setenv("SECRET_KEY", "k1")
    h = vault.key_hash("919876500001")
    assert h == vault.key_hash("919876500001") and "9198765" not in h and len(h) == 64
    monkeypatch.setenv("SECRET_KEY", "k2")
    assert vault.key_hash("919876500001") != h
