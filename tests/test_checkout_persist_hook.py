"""The optional persistence hook on swiggy_common.guarded_checkout. With no hook the guard behaves exactly as before (the web path never
passes one); with one, it is told how each call ended, and a failing hook can never change the outcome. Fakes only: nothing here talks to Swiggy."""
import asyncio

import pytest

from fridge_to_fork import swiggy_common as sc
from fridge_to_fork.swiggy_common import SwiggyError, guarded_checkout


@pytest.fixture(autouse=True)
def _clean():
    sc._attempts.clear()
    sc._inflight.clear()
    yield
    sc._attempts.clear()
    sc._inflight.clear()


def run(coro):
    return asyncio.run(coro)


def placed(run_):
    run_.sent = True
    return sc._outcome("placed", "Order placed.", ["o1"])


async def never(outcome, run_):
    return outcome


class Recorder:
    def __init__(self):
        self.calls = []

    async def __call__(self, run_, outcome, code):
        self.calls.append((run_.sent, outcome and outcome["status"], code))


def test_without_a_hook_nothing_changes():
    async def locked(r):
        return placed(r)
    out = run(guarded_checkout("instamart", "tok", "k1", locked, never))
    assert out["status"] == "placed" and sc._attempts["k1"][1] is out


def test_the_hook_hears_a_placed_outcome_once_and_a_replay_not_at_all():
    rec = Recorder()

    async def go():
        async def locked(r):
            return placed(r)
        await guarded_checkout("instamart", "tok", "k1", locked, never, persist=rec)
        await guarded_checkout("instamart", "tok", "k1", locked, never, persist=rec)  # replayed from the cache: no second record
    run(go())
    assert rec.calls == [(True, "placed", None)]


def test_a_failure_before_anything_was_sent_reaches_the_hook_with_its_code_and_still_raises():
    rec = Recorder()

    async def locked(r):
        raise SwiggyError("cart_changed", "changed")
    with pytest.raises(SwiggyError):
        run(guarded_checkout("instamart", "tok", "k2", locked, never, persist=rec))
    assert rec.calls == [(False, None, "cart_changed")]


def test_a_failure_after_the_send_is_recorded_as_unknown():
    rec = Recorder()

    async def locked(r):
        r.sent = True
        raise RuntimeError("socket died")
    out = run(guarded_checkout("instamart", "tok", "k3", locked, never, persist=rec))
    assert out["status"] == "unknown" and rec.calls == [(True, "unknown", None)]


def test_a_cancelled_call_after_the_send_is_recorded_as_unknown_and_the_cancellation_still_propagates():
    rec = Recorder()

    async def go():
        async def locked(r):
            r.sent = True
            await asyncio.sleep(10)
        task = asyncio.ensure_future(guarded_checkout("instamart", "tok", "k4", locked, never, persist=rec))
        await asyncio.sleep(0.01)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    run(go())
    assert rec.calls == [(True, "unknown", "cancelled")]


def test_a_hook_that_blows_up_changes_nothing():
    async def broken(r, o, c):
        raise RuntimeError("database down")

    async def locked(r):
        return placed(r)
    out = run(guarded_checkout("instamart", "tok", "k5", locked, never, persist=broken))
    assert out["status"] == "placed" and out["orderIds"] == ["o1"]


def test_a_second_checkout_for_the_same_account_is_still_refused_and_not_recorded():
    rec = Recorder()

    async def go():
        gate = asyncio.Event()

        async def slow(r):
            r.sent = True
            await gate.wait()
            return sc._outcome("placed", "Order placed.", ["o1"])

        async def quick(r):
            return placed(r)
        first = asyncio.ensure_future(guarded_checkout("instamart", "tok", "ka", slow, never, persist=rec))
        await asyncio.sleep(0.01)
        with pytest.raises(SwiggyError) as e:
            await guarded_checkout("instamart", "tok", "kb", quick, never, persist=rec)
        assert e.value.code == "checkout_in_progress"
        gate.set()
        await first
    run(go())
    assert len(rec.calls) == 1
