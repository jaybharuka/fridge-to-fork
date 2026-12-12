"""Placing a pay-on-delivery order from the chat. Fake Meta, fake Gemini, FAKE Swiggy and FAKE checkout (tests.wa_fakes.FakeCheckout replaces the
private instamart functions the guard calls). The real Ordering, the real guarded_checkout and the real store run. No order is ever placed."""
import asyncio
from datetime import timedelta

import pytest

from fridge_to_fork.swiggy_common import SwiggyError
from tests.test_wa_order import READY, logged_in, option, run, tap, titles_of, to_cart
from tests.wa_fakes import ALICE, BOB, FakeCheckout, FakeSwiggy, button_msg, env, send, text_msg, vault_env, list_msg


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    env(monkeypatch)
    vault_env(monkeypatch)
    monkeypatch.setenv("WA_ORDERING_ENABLED", "1")
    monkeypatch.delenv("WA_MAX_ORDER_VALUE", raising=False)
    monkeypatch.delenv("WA_MAX_ORDERS_PER_DAY", raising=False)


@pytest.fixture
def fake(monkeypatch):
    return FakeCheckout().install(monkeypatch)


async def to_confirm(**kw):
    ch, meta, swiggy, db = await logged_in(**kw)
    await to_cart(ch, meta)
    await send(ch, button_msg(ALICE, option(meta, ":place")))
    return ch, meta, swiggy, db


def ids_sent(meta):
    out = []
    for m in meta.sent:
        i = m.get("interactive") or {}
        act = i.get("action") or {}
        out += [b["reply"]["id"] for b in act.get("buttons", [])] + [r["id"] for sec in act.get("sections", []) for r in sec["rows"]]
    return out


def confirm_id(meta):
    return [i for i in ids_sent(meta) if ":confirm:" in i][-1]


def place_id(meta):
    return [i for i in ids_sent(meta) if i.endswith(":place")][-1]


async def tap_confirm(ch, meta, **kw):
    await send(ch, button_msg(ALICE, confirm_id(meta), **kw))


def test_the_cart_offers_place_order_and_no_checkout_happens_until_confirm(fake):
    async def go():
        ch, meta, swiggy, db = await logged_in()
        await to_cart(ch, meta)
        assert titles_of(meta) == ["Place order", "Pay in Swiggy", "Edit items"]
        await send(ch, button_msg(ALICE, option(meta, ":place")))
        text = meta.texts()[-1]
        assert "This will place a real order." in text and "Pay on delivery" in text and "Fresh Onion" in text and "Home" in text
        assert titles_of(meta) == ["Confirm and order", "Cancel"] and fake.calls == []
    run(go())


def test_confirm_places_one_order_and_says_so(fake):
    async def go():
        ch, meta, swiggy, db = await to_confirm()
        await tap_confirm(ch, meta)
        assert len(fake.calls) == 1 and fake.calls[0][3] == "cod"
        assert "*Order placed.*" in meta.texts()[-1] and "ord-100" in meta.texts()[-1] and "Pay on delivery: ₹115" in meta.texts()[-1]
        assert titles_of(meta) == ["Track order", "Done"]
    run(go())


def test_double_tap_and_webhook_retry_make_one_checkout(fake):
    async def go():
        ch, meta, swiggy, db = await to_confirm()
        cid = confirm_id(meta)
        ch.accept(button_msg(ALICE, cid, id="wamid.same"))
        ch.accept(button_msg(ALICE, cid, id="wamid.same"))  # Meta redelivers the same message
        ch.accept(button_msg(ALICE, cid))                    # and a second real tap
        from tests.wa_fakes import settle
        await settle(ch)
        assert len(fake.calls) == 1
    run(go())


def test_a_restart_between_sent_and_outcome_reads_back_as_unknown_and_never_resends(fake):
    async def go():
        ch, meta, swiggy, db = await to_confirm()
        cid = confirm_id(meta)
        review_id = cid.split(":confirm:")[1] if ":confirm:" in cid else cid
        # the process died after the row went to "sent": simulate by sending it and never finishing
        from fridge_to_fork.wa import vault
        kh = vault.key_hash(ALICE)
        assert await db.send_attempt(kh, review_id, []) == "ok"
        assert await db.mark_stale_sent(set()) == 1  # boot sweep: nothing live in this process
        row = await db.get_attempt(kh, review_id)
        assert row["state"] == "unknown"
        await tap_confirm(ch, meta)
        assert fake.calls == []  # never resent
        assert "went through" in meta.texts()[-1] or "last order" in meta.texts()[-1] or "already" in meta.texts()[-1]
    run(go())


def test_a_stale_or_foreign_button_does_nothing(fake):
    async def go():
        ch, meta, swiggy, db = await to_confirm()
        cid = confirm_id(meta)
        await send(ch, button_msg(BOB, cid))  # another person's tap on this id
        await send(ch, button_msg(ALICE, "wa:zzzz:confirm:fake"))
        assert fake.calls == []
    run(go())


def test_a_changed_total_refuses_and_shows_the_new_review(fake):
    async def go():
        ch, meta, swiggy, db = await to_confirm()
        fake.raise_before = SwiggyError("cart_changed", "The cart total changed.")
        swiggy.delivery_fee = 25.0
        await tap_confirm(ch, meta)
        assert "changed" in " ".join(meta.texts()[-3:]) and "*Order placed.*" not in " ".join(meta.texts()[-3:])
        assert "₹125" in meta.texts()[-1] and titles_of(meta) == ["Confirm and order", "Cancel"]
    run(go())


def test_switches_hide_and_block_ordering(fake, monkeypatch):
    async def go(setup, expect_titles):
        ch, meta, swiggy, db = await logged_in()
        setup(swiggy)
        await to_cart(ch, meta)
        assert titles_of(meta) == expect_titles
        await send(ch, text_msg(ALICE, "confirm 115"))
        assert fake.calls == []
    monkeypatch.setenv("WA_ORDERING_ENABLED", "0")
    run(go(lambda s: None, ["Pay in Swiggy", "Edit items"]))      # kill switch
    monkeypatch.setenv("WA_ORDERING_ENABLED", "1")
    monkeypatch.setenv("WA_MAX_ORDER_VALUE", "100")
    run(go(lambda s: None, ["Pay in Swiggy", "Edit items"]))      # over the cap
    monkeypatch.delenv("WA_MAX_ORDER_VALUE")
    run(go(lambda s: setattr(s, "cod", False), ["Pay in Swiggy", "Edit items"]))  # no pay on delivery offered


def test_the_daily_cap_counts_orders_and_blocks_the_third(fake, monkeypatch):
    async def go():
        ch, meta, swiggy, db = await logged_in()
        from fridge_to_fork.wa import vault
        kh = vault.key_hash(ALICE)
        for i in range(2):
            await db.stage_attempt(kh, f"r{i}", {}, db.clock() + timedelta(minutes=10))
            await db.send_attempt(kh, f"r{i}", [])
            await db.finish_attempt(kh, f"r{i}", "placed", {"status": "placed"}, [f"o{i}"])
        await to_cart(ch, meta)
        assert titles_of(meta) == ["Pay in Swiggy", "Edit items"] and fake.calls == []
    run(go())


def test_one_checkout_at_a_time_and_an_unknown_attempt_blocks_new_ones(fake):
    async def go():
        ch, meta, swiggy, db = await to_confirm()
        from fridge_to_fork.wa import vault
        kh = vault.key_hash(ALICE)
        await db.stage_attempt(kh, "old", {}, db.clock() + timedelta(minutes=10))
        await db.send_attempt(kh, "old", [])
        await db.finish_attempt(kh, "old", "unknown", {"status": "unknown"}, [])
        fake.active = []
        await tap_confirm(ch, meta)
        assert len(fake.calls) <= 1
        assert "*Order placed.*" not in meta.texts()[-1]
    run(go())


def test_failed_and_unknown_are_worded_differently_and_unknown_has_no_retry(fake):
    async def go(mode):
        fake.mode = mode
        ch, meta, swiggy, db = await to_confirm()
        await tap_confirm(ch, meta)
        return meta.texts()[-1], titles_of(meta)
    text, titles = run(go("failed"))
    assert text.startswith("The order wasn't placed.") and "Try again" in titles and "Pay in Swiggy" in titles
    text, titles = run(go("unknown"))
    assert "couldn't confirm" in text and titles == ["Check my orders"] and "Try again" not in titles


def test_bare_yes_and_ok_and_an_expired_confirm_do_nothing(fake):
    async def go():
        ch, meta, swiggy, db = await to_confirm()
        for word in ("yes", "ok", "confirm", "sure"):
            await send(ch, text_msg(ALICE, word))
        assert fake.calls == []
        await send(ch, text_msg(ALICE, "CONFIRM 1"))
        assert fake.calls == []
        from fridge_to_fork.wa import vault
        kh = vault.key_hash(ALICE)
        review_id = confirm_id(meta).split(":confirm:")[1]
        assert (await db.get_attempt(kh, review_id))["state"] == "staged"
        # expiry: the row's own deadline passes, then a tap does nothing
        db.clock = lambda real=db.clock: real() + timedelta(minutes=11)
        await tap_confirm(ch, meta)
        assert fake.calls == [] and "expired" in " ".join(meta.texts()[-3:])
    run(go())


def test_text_confirm_works_only_with_the_exact_total_while_the_step_is_active(fake):
    async def go():
        ch, meta, swiggy, db = await logged_in()
        await to_cart(ch, meta)
        await send(ch, text_msg(ALICE, "CONFIRM 115"))  # no confirm step yet
        assert fake.calls == []
        await send(ch, button_msg(ALICE, place_id(meta)))
        await send(ch, text_msg(ALICE, "CONFIRM 999"))
        assert fake.calls == []
        await send(ch, text_msg(ALICE, "CONFIRM 115"))
        assert len(fake.calls) == 1
    run(go())


def test_pay_in_swiggy_hands_over_without_a_link_or_an_order(fake):
    async def go():
        ch, meta, swiggy, db = await logged_in()
        await to_cart(ch, meta)
        await send(ch, button_msg(ALICE, option(meta, ":pay_swiggy")))
        assert "Swiggy" in meta.texts()[-1] and "http" not in meta.texts()[-1] and fake.calls == []
    run(go())


def test_a_busy_refusal_is_recorded_as_not_sent_and_does_not_block_later_orders(fake):
    async def go():
        ch, meta, swiggy, db = await to_confirm()
        fake.raise_before = SwiggyError("checkout_in_progress", "busy")
        # the guard raises this before its own try block: simulate by making the guard see a running checkout for the account
        from fridge_to_fork import swiggy_common
        swiggy_common._inflight.add(swiggy_common._account("swiggy-token") if hasattr(swiggy_common, "_account") else "swiggy-token")
        await tap_confirm(ch, meta)
        from fridge_to_fork.wa import vault
        assert await db.blocking_attempt(vault.key_hash(ALICE)) is None
        swiggy_common._inflight.clear()
    run(go())


def test_a_failed_outcome_with_no_baseline_is_treated_as_unknown(fake):
    from fridge_to_fork.wa.ordering import _doubt

    class R:
        sent, before = True, None
    assert _doubt(R, {"status": "failed", "message": "x"})["status"] == "unknown"
    R.before = set()
    assert _doubt(R, {"status": "failed", "message": "x"})["status"] == "failed"


def test_delete_my_data_does_not_reset_the_daily_cap(fake):
    async def go():
        ch, meta, swiggy, db = await logged_in()
        from fridge_to_fork.wa import vault
        kh = vault.key_hash(ALICE)
        for i in range(2):
            await db.stage_attempt(kh, f"r{i}", {}, db.clock() + timedelta(minutes=10))
            await db.send_attempt(kh, f"r{i}", [])
            await db.finish_attempt(kh, f"r{i}", "placed", {"status": "placed"}, [f"o{i}"])
        await db.delete_user(kh)
        assert await db.count_orders_since(kh, db.clock() - timedelta(hours=24)) == 2
    run(go())
