"""Postgres on Neon, checked with fakes only: no connection is made. Pooled host, SSL, retries around waking, and a database outage at startup."""
import asyncio
import sys
import types

import pytest

from fridge_to_fork.wa import store_pg
from fridge_to_fork.wa.store_pg import PgStore, connection_args, with_retry
from tests import wa_fakes
from tests.wa_fakes import ALICE, FakeMeta, env, make_channel, send, text_msg

POOLED = "postgresql://u:p@ep-cool-1234-pooler.eu-central-1.aws.neon.tech/db?sslmode=require&channel_binding=require"
DIRECT = "postgresql://u:p@ep-cool-1234.eu-central-1.aws.neon.tech/db?sslmode=require"


def run(coro):
    return asyncio.run(coro)


def test_pooled_host_turns_the_statement_cache_off_and_a_direct_host_keeps_it():
    assert connection_args(POOLED)[1]["statement_cache_size"] == 0
    assert "statement_cache_size" not in connection_args(DIRECT)[1]


def test_ssl_is_required_and_passed_explicitly_and_neon_only_parameters_are_stripped():
    for url in (POOLED, DIRECT):
        dsn, kw = connection_args(url)
        assert kw["ssl"] is not None and "sslmode" not in dsn and "channel_binding" not in dsn and dsn.endswith("/db")
    assert "ssl" in connection_args("postgresql://u:p@db.example.com/x")[1]  # remote host, no sslmode given: still encrypted
    assert "ssl" not in connection_args("postgresql://u:p@localhost:5433/postgres")[1]  # local development container
    assert "ssl" not in connection_args("postgresql://u:p@db.example.com/x?sslmode=disable")[1]


class FakePool:
    def __init__(self):
        self.executed = []

    async def execute(self, sql, *a):
        self.executed.append(sql)

    async def close(self):
        pass


def fake_asyncpg(monkeypatch, fail_first=0, execute_fails=0):
    calls = {"create": [], "n": 0}
    pool = FakePool()
    if execute_fails:
        real, left = pool.execute, [execute_fails]

        async def flaky(sql, *a):
            if left[0]:
                left[0] -= 1
                raise ConnectionResetError("server closed the connection")
            await real(sql, *a)
        pool.execute = flaky

    async def create_pool(dsn, **kw):
        calls["create"].append((dsn, kw))
        calls["n"] += 1
        if calls["n"] <= fail_first:
            raise ConnectionRefusedError("database is waking up")
        return pool
    monkeypatch.setitem(sys.modules, "asyncpg", types.SimpleNamespace(create_pool=create_pool))
    return calls, pool


def test_the_pool_is_small_encrypted_and_has_no_statement_cache_on_a_pooled_string(monkeypatch):
    calls, pool = fake_asyncpg(monkeypatch)
    run(PgStore(POOLED, retry_delays=(0,)).migrate())
    dsn, kw = calls["create"][0]
    assert kw["max_size"] <= 3 and kw["statement_cache_size"] == 0 and kw["ssl"] is not None and "sslmode" not in dsn
    assert kw["max_inactive_connection_lifetime"] < 300  # idle connections are dropped before Neon pauses the database
    assert pool.executed and "CREATE TABLE IF NOT EXISTS wa_users" in pool.executed[0]


def test_a_refused_first_connection_is_retried_with_backoff_then_works(monkeypatch):
    calls, pool = fake_asyncpg(monkeypatch, fail_first=2)
    slept = []

    async def fake_sleep(d):
        slept.append(d)
    monkeypatch.setattr(store_pg.asyncio, "sleep", fake_sleep)
    run(PgStore(DIRECT).migrate())
    assert calls["n"] == 3 and slept == [0.5, 1.0]  # two failures, two growing waits, third attempt connects


def test_the_first_query_failing_once_is_retried_too(monkeypatch):
    calls, pool = fake_asyncpg(monkeypatch, execute_fails=1)
    run(PgStore(DIRECT, retry_delays=(0, 0)).migrate())
    assert len(pool.executed) == 1


def test_retry_gives_up_after_the_last_wait_and_does_not_retry_real_bugs():
    n = {"a": 0, "b": 0}

    async def down():
        n["a"] += 1
        raise ConnectionRefusedError("x")

    async def bug():
        n["b"] += 1
        raise ValueError("a bug is not a connection problem")
    with pytest.raises(ConnectionRefusedError):
        run(with_retry(down, (0, 0, 0)))
    with pytest.raises(ValueError):
        run(with_retry(bug, (0, 0, 0)))
    assert n == {"a": 4, "b": 1}


class DownStore(wa_fakes.MemoryStore):
    """A durable store whose database is unreachable until `up` is set."""
    def __init__(self):
        super().__init__(persistent=True)
        self.up = False
        self.attempts = 0

    async def migrate(self):
        self.attempts += 1
        if not self.up:
            raise ConnectionRefusedError("down")


def test_an_unreachable_database_at_startup_keeps_the_bot_answering_and_logs_one_warning(monkeypatch, capsys):
    env(monkeypatch)

    async def go():
        meta, db = FakeMeta(), DownStore()
        ch = make_channel(meta, db=db)
        await send(ch, text_msg(ALICE, "hi"))
        assert meta.texts()[-1].startswith("Hi, I'm Fridge to Fork")  # still answers
        await send(ch, text_msg(ALICE, "hello"))  # within the retry window: no second attempt, no second warning
        assert db.attempts == 1 and not ch.bot.swiggy_ready()
        out = capsys.readouterr().out
        assert out.count("WARNING database unreachable") == 1 and "postgres" not in out.lower().replace("phase 1", "")
        # a minute later the database is back: the channel switches to it without a restart
        db.up = True
        ch._retry_at = 0.0
        await send(ch, text_msg(ALICE, "hi"))
        assert ch.db is db and ch.bot.db is db and "database ready" in capsys.readouterr().out
    run(go())
