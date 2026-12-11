"""Phase 2a ordering in the chat, as far as a reviewed cart: addresses, item review, edits, the real cart, budget, offers, orders, and failures.
Fake Meta, fake Gemini, FAKE SWIGGY: no call leaves the machine, no cart is built anywhere."""
import asyncio
from datetime import timedelta

import pytest

from fridge_to_fork.swiggy_common import SwiggyError
from fridge_to_fork.wa import vault
from fridge_to_fork.wa.store import MemoryStore
from tests.wa_fakes import (
    ALICE, FakeMeta, FakeSwiggy, button_msg, env, good_identify, good_planner, list_msg, make_swiggy_channel, meal, opt, send, text_msg, vault_env,
)


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    env(monkeypatch)
    vault_env(monkeypatch)


def run(coro):
    return asyncio.run(coro)


def titles_of(meta):
    i = meta.last()["interactive"]
    if i["type"] == "button":
        return [b["reply"]["title"] for b in i["action"]["buttons"]]
    return [r["title"] for sec in i["action"]["sections"] for r in sec["rows"]]


def option(meta, suffix):
    return next(i for i in meta.option_ids() if i.endswith(suffix))


async def logged_in(meta=None, swiggy=None, missing=("onion", "tomato"), prefs=None, **kw):
    """A channel with Alice signed in to the fake Swiggy and a recipe on screen, ready to tap Order missing."""
    meta, swiggy, db = meta or FakeMeta(), swiggy or FakeSwiggy(), MemoryStore(persistent=True)
    ch = make_swiggy_channel(meta, swiggy, db, identify=good_identify(), plan_runner=good_planner([meal("Egg curry", missing=missing)]), **kw)
    kh = vault.key_hash(ALICE)
    exp = db.clock() + timedelta(days=5)
    await db.put_token(kh, vault.seal_token("swiggy-token", exp.isoformat()), exp)
    if prefs:
        await db.set_prefs(kh, prefs)
    await send(ch, text_msg(ALICE, "Egg curry"))
    return ch, meta, swiggy, db


async def to_items(ch, meta):
    await send(ch, button_msg(ALICE, option(meta, ":order")))


async def to_cart(ch, meta):
    await to_items(ch, meta)
    await send(ch, button_msg(ALICE, option(meta, ":build")))


def test_order_missing_shows_the_picked_items_with_prices_and_touches_no_cart():
    async def go():
        ch, meta, swiggy, db = await logged_in()
        await to_items(ch, meta)
        text = meta.texts()[-1]
        assert text.startswith("For Egg curry, at Home:\n1. Fresh Onion (1 kg) x1: ₹40\n2. Tomato Hybrid (1 kg) x1: ₹60\n")
        assert "Items: about ₹100. Delivery and fees come after the cart is built." in text and "To edit: change 2, remove 2 or qty 2 3." in text
        assert text.endswith("Build this in your Swiggy cart? It replaces whatever is in your Swiggy cart now. I won't place the order.")
        assert swiggy.names() == ["addresses", "search"] and "build_cart" not in swiggy.names()
        assert [b["reply"]["title"] for b in meta.last()["interactive"]["action"]["buttons"]] == ["Build cart", "Cancel"]
        assert set(swiggy.calls[1][2]) == {"onion", "tomato"} and swiggy.calls[0][1] == "swiggy-token"
    run(go())


def test_cancel_leaves_the_swiggy_cart_alone():
    async def go():
        ch, meta, swiggy, db = await logged_in()
        await to_items(ch, meta)
        await send(ch, button_msg(ALICE, option(meta, ":order_cancel")))
        assert meta.texts()[-1] == "Okay, I haven't touched your Swiggy cart." and "build_cart" not in swiggy.names()
    run(go())


def test_build_cart_shows_swiggys_own_bill_and_the_honest_final_message():
    async def go():
        ch, meta, swiggy, db = await logged_in()
        await to_cart(ch, meta)
        cart = [t for t in meta.texts() if t.startswith("Your cart at Home:")][0]
        assert "1. Fresh Onion (1 kg) x1: ₹40\n2. Tomato Hybrid (1 kg) x1: ₹60\nItem total: ₹100\nDelivery fee: ₹15\nTo pay: ₹115" in cart
        assert swiggy.last_selection == [{"spin_id": "on1", "sku_id": "sku-on1", "quantity": 1}, {"spin_id": "to1", "sku_id": "sku-to1", "quantity": 1}]
        assert cart.endswith("To edit: change 2, remove 2 or qty 2 3.\n\nYour cart is ready in the Swiggy app. Open Swiggy to check out. I can't place the order from here.")
        assert meta.texts()[-1] == "What next?"  # one cart message plus one choices message
        assert titles_of(meta) == ["See offers", "Open Fridge to Fork", "Done"]
        assert not any("order" in n and n != "orders" for n in swiggy.names())  # nothing but search, address and cart calls
    run(go())


def test_change_remove_and_quantity_before_and_after_the_cart_is_built():
    async def go():
        ch, meta, swiggy, db = await logged_in()
        await to_items(ch, meta)
        await send(ch, text_msg(ALICE, "qty 1 3"))
        assert "1. Fresh Onion (1 kg) x3: ₹120" in meta.texts()[-1]
        await send(ch, text_msg(ALICE, "change 1"))
        rows = [r for sec in meta.last()["interactive"]["action"]["sections"] for r in sec["rows"]]
        assert [r["title"] for r in rows] == ["Onion Premium", "Onion Pack"]  # the unavailable one is not offered
        assert rows[0]["description"] == "500 g ₹30"
        await send(ch, list_msg(ALICE, option(meta, ":alt:1")))
        assert "1. Onion Premium (500 g) x3: ₹90" in meta.texts()[-1]
        await send(ch, button_msg(ALICE, option(meta, ":build")))
        assert swiggy.last_selection[0] == {"spin_id": "on2", "sku_id": "sku-on2", "quantity": 3}
        await send(ch, text_msg(ALICE, "remove 2"))  # after the build: the cart is rebuilt
        assert swiggy.names().count("build_cart") == 2 and len(swiggy.last_selection) == 1
        assert "1. Onion Premium (500 g) x3: ₹90" in meta.texts()[-2] or "Onion Premium" in "".join(meta.texts()[-3:])
        await send(ch, text_msg(ALICE, "remove 1"))
        assert meta.texts()[-1].startswith("That was the last item")
        await send(ch, text_msg(ALICE, "change 7"))
        assert meta.texts()[-1].startswith("Send a photo of your fridge first")
    run(go())


def test_bad_edit_numbers_and_quantities_are_explained_and_change_nothing():
    async def go():
        ch, meta, swiggy, db = await logged_in()
        await to_items(ch, meta)
        await send(ch, text_msg(ALICE, "remove 9"))
        assert meta.texts()[-1] == "I don't see an item 9. Say a number from the list."
        await send(ch, text_msg(ALICE, "qty 1"))
        assert meta.texts()[-1] == "Say qty, the item number and a quantity, for example: qty 2 3."
        await send(ch, text_msg(ALICE, "qty 1 99"))
        assert meta.texts()[-1] == "I can add 1 to 20 of that."
    run(go())


def test_two_saved_addresses_ask_which_by_label_only_and_remember_the_choice():
    async def go():
        swiggy = FakeSwiggy()
        swiggy.addresses_data = [{"id": "a1", "label": "Home", "addressLine": "12 MG Road, Indiranagar, Bengaluru", "category": "HOME"},
                                 {"id": "a2", "label": "Work", "addressLine": "Tower B, Whitefield", "category": "WORK"},
                                 {"id": "a3", "label": "Work", "addressLine": "Tower C, Whitefield", "category": "WORK"}]
        ch, meta, swiggy, db = await logged_in(swiggy=swiggy)
        await to_items(ch, meta)
        rows = [r for sec in meta.last()["interactive"]["action"]["sections"] for r in sec["rows"]]
        assert [r["title"] for r in rows] == ["Home", "Work 1", "Work 2"] and all(not r.get("description") for r in rows)
        wire = str(meta.sent)
        assert "MG Road" not in wire and "Whitefield" not in wire  # no address line ever leaves the server
        await send(ch, list_msg(ALICE, option(meta, ":addr:1")))
        assert meta.texts()[-1].startswith("For Egg curry, at Work")
        assert (await db.get_prefs(vault.key_hash(ALICE)))["address_id"] == "a2"
        await send(ch, text_msg(ALICE, "start over"))
        await send(ch, text_msg(ALICE, "Egg curry"))
        await to_items(ch, meta)
        assert meta.texts()[-1].startswith("For Egg curry, at Work")  # remembered: not asked again
    run(go())


def test_no_saved_address_and_nothing_found_are_said_plainly():
    async def go():
        swiggy = FakeSwiggy()
        swiggy.addresses_data = []
        ch, meta, swiggy, db = await logged_in(swiggy=swiggy)
        await to_items(ch, meta)
        assert meta.texts()[-1] == "You have no saved address on Swiggy. Add one in the Swiggy app, then try again."
        ch, meta, swiggy, db = await logged_in(swiggy=FakeSwiggy(catalog={}))
        await to_items(ch, meta)
        assert meta.texts()[-1] == "I couldn't find any of these on Instamart near you, so there's nothing to order."
        ch, meta, swiggy, db = await logged_in(swiggy=FakeSwiggy(catalog={"onion": [opt("on1", "Fresh Onion", 40, "1 kg")]}))
        await to_items(ch, meta)
        assert "Not on Instamart: tomato." in meta.texts()[-1]
    run(go())


def test_over_budget_says_so_and_offers_cheaper_options_that_rebuild_the_cart():
    async def go():
        ch, meta, swiggy, db = await logged_in(prefs={"budget": 100})
        await to_cart(ch, meta)
        shown = [t for t in meta.texts() if t.startswith("Your cart at Home:")][0]
        assert "That's ₹15 over your ₹100 budget." in shown
        titles = titles_of(meta)
        assert "Cheaper options" in titles
        await send(ch, list_msg(ALICE, option(meta, ":swaps")))
        rows = [r for sec in meta.last()["interactive"]["action"]["sections"] for r in sec["rows"]]
        assert rows[0]["title"] == "Onion Premium" and rows[0]["description"] == "500 g instead of 1 kg, saves about ₹10"
        await send(ch, list_msg(ALICE, option(meta, ":swap:0")))
        assert swiggy.last_selection[0]["spin_id"] == "on2"
        assert "Swapped Fresh Onion for Onion Premium. Same quantity: 1 x 500 g instead of 1 x 1 kg." in meta.texts()
    run(go())


def test_under_budget_and_no_budget():
    async def go():
        ch, meta, swiggy, db = await logged_in(prefs={"budget": 500})
        await to_cart(ch, meta)
        assert "That's within your ₹500 budget." in [t for t in meta.texts() if t.startswith("Your cart at Home:")][0]
        ch, meta, swiggy, db = await logged_in()
        await to_cart(ch, meta)
        assert "budget" not in [t for t in meta.texts() if t.startswith("Your cart at Home:")][0]
    run(go())


def test_offers_are_listed_applied_and_the_new_total_shown():
    async def go():
        ch, meta, swiggy, db = await logged_in()
        await to_cart(ch, meta)
        await send(ch, list_msg(ALICE, option(meta, ":offers")))
        rows = [r for sec in meta.last()["interactive"]["action"]["sections"] for r in sec["rows"]]
        assert [r["title"] for r in rows] == ["Save 20 rupees"]  # the one that does not apply is not offered
        await send(ch, list_msg(ALICE, option(meta, ":offer:0")))
        assert any(t.startswith("Applied Save 20 rupees. You save ₹20. New total: ₹95.\n\nYour cart is ready") for t in meta.texts())
        assert swiggy.calls[-1][:3] == ("apply_coupon", "swiggy-token", "addr-home") and swiggy.calls[-1][3] == "SAVE20"
    run(go())


def test_offers_unavailable_and_none_applicable_are_said_honestly():
    async def go():
        swiggy = FakeSwiggy()
        swiggy.coupons = {"available": False, "items": []}
        ch, meta, swiggy, db = await logged_in(swiggy=swiggy)
        await to_cart(ch, meta)
        await send(ch, list_msg(ALICE, option(meta, ":offers")))
        assert meta.texts()[-1] == "Offers aren't available right now."
        swiggy2 = FakeSwiggy()
        swiggy2.coupons = {"available": True, "items": [{"code": "X", "title": "X", "applicable": False}]}
        ch, meta, swiggy2, db = await logged_in(swiggy=swiggy2)
        await to_cart(ch, meta)
        titles = titles_of(meta)
        assert "See offers" not in titles  # none apply: the option is not even shown
    run(go())


def test_a_cart_below_instamarts_minimum_is_not_called_ready():
    async def go():
        swiggy = FakeSwiggy()
        swiggy.min_order = 500
        ch, meta, swiggy, db = await logged_in(swiggy=swiggy)
        await to_cart(ch, meta)
        assert "Heads up: Instamart's minimum order is ₹500." in [t for t in meta.texts() if t.startswith("Your cart at Home:")][0]
        shown = [t for t in meta.texts() if t.startswith("Your cart at Home:")][0]
        assert shown.endswith("Your cart is in your Swiggy account, but Swiggy won't let you check out yet. See the heads up above. I can't place the order from here.")
        assert "ready in the Swiggy app" not in shown
    run(go())


def test_a_token_that_expires_mid_flow_sends_a_fresh_login_link_and_forgets_the_old_token():
    async def go():
        swiggy = FakeSwiggy()
        ch, meta, swiggy, db = await logged_in(swiggy=swiggy)
        await to_items(ch, meta)
        swiggy.raise_on["build_cart"] = SwiggyError("auth_required", "Connect your Swiggy account to continue.", 401)
        await send(ch, button_msg(ALICE, option(meta, ":build")))
        assert meta.last()["interactive"]["type"] == "cta_url" and "has expired" in meta.last()["interactive"]["body"]["text"]
        assert await db.get_token(vault.key_hash(ALICE)) is None
    run(go())


def test_an_expired_stored_token_is_deleted_and_a_login_is_asked_for_without_any_swiggy_call():
    async def go():
        ch, meta, swiggy, db = await logged_in()
        kh = vault.key_hash(ALICE)
        db.tokens[kh]["expires_at"] -= timedelta(days=6)
        await to_items(ch, meta)
        assert swiggy.calls == [] and meta.last()["interactive"]["type"] == "cta_url" and await db.get_token(kh) is None
    run(go())


def test_a_swiggy_outage_and_a_swiggy_refusal_are_honest_never_a_stack_trace():
    async def go():
        swiggy = FakeSwiggy()
        swiggy.raise_on["search"] = ConnectionError("boom 10.0.0.1")
        ch, meta, swiggy, db = await logged_in(swiggy=swiggy)
        await to_items(ch, meta)
        assert meta.texts()[-1] == "Swiggy isn't answering right now, so I couldn't finish. Please try again in a few minutes."
        assert "boom" not in str(meta.sent)
        swiggy2 = FakeSwiggy()
        swiggy2.raise_on["addresses"] = SwiggyError("tool_error", "Swiggy couldn't load your addresses.", 502)
        ch, meta, swiggy2, db = await logged_in(swiggy=swiggy2)
        await to_items(ch, meta)
        assert meta.texts()[-1] == "Swiggy couldn't load your addresses."
    run(go())


def test_my_orders_uses_only_swiggys_own_status_fields():
    async def go():
        swiggy = FakeSwiggy()
        swiggy.orders_data = [
            {"orderId": "o1", "status": "OUT_FOR_DELIVERY", "addressId": "addr-home", "items": [{"name": "Onion", "quantity": 1}, {"name": "Tomato", "quantity": 2}, {"name": "Milk", "quantity": 1}]},
            {"orderId": "o2", "status": "DELIVERED", "addressId": "addr-home", "items": [{"name": "Eggs", "quantity": 12}]},
            {"orderId": "o3", "status": "CANCELLED", "addressId": None, "items": []},
        ]
        swiggy.status_data = {"o1": {"statusText": "On the way", "minutesLeft": 12, "delivered": False, "cancelled": False, "etaText": None},
                              "o2": {"statusText": "Delivered", "minutesLeft": None, "delivered": True, "cancelled": False, "etaText": None}}
        ch, meta, swiggy, db = await logged_in(swiggy=swiggy)
        await send(ch, text_msg(ALICE, "my orders"))
        assert meta.texts()[-1] == ("Your latest orders:\n1. Onion, Tomato and 1 more: On the way, about 12 min left\n2. Eggs: delivered\n"
                                    "3. Order: cancelled\nStatus comes straight from Swiggy.")
    run(go())


def test_my_orders_with_none_and_without_login():
    async def go():
        ch, meta, swiggy, db = await logged_in()
        await send(ch, text_msg(ALICE, "my orders"))
        assert meta.texts()[-1] == "You have no orders on Swiggy yet."
        meta2, swiggy2 = FakeMeta(), FakeSwiggy()
        ch2 = make_swiggy_channel(meta2, swiggy2)
        await send(ch2, text_msg(ALICE, "my orders"))
        assert swiggy2.calls == [] and meta2.last()["interactive"]["type"] == "cta_url"
    run(go())


def test_saved_recipe_can_be_ordered_and_staples_are_left_out():
    async def go():
        ch, meta, swiggy, db = await logged_in()
        await send(ch, button_msg(ALICE, option(meta, ":save")))
        await send(ch, text_msg(ALICE, "saved"))
        await send(ch, list_msg(ALICE, option(meta, ":saved:0")))
        await send(ch, button_msg(ALICE, option(meta, ":saved_order")))
        searched = next(c for c in swiggy.calls if c[0] == "search")[2]
        assert set(searched) == {"egg", "onion", "tomato"} and "salt" not in searched
    run(go())


def test_the_done_row_ends_the_order_and_open_the_app_sends_only_a_link():
    async def go():
        ch, meta, swiggy, db = await logged_in()
        await to_cart(ch, meta)
        done_id = option(meta, ":order_done")
        await send(ch, button_msg(ALICE, option(meta, ":open_app")))
        i = meta.last()["interactive"]
        assert i["type"] == "cta_url" and i["action"]["parameters"]["url"] == "https://app.example.test"
        await send(ch, button_msg(ALICE, done_id))
        assert meta.texts()[-1] == "Anything else, say menu."
    run(go())


class CappingSwiggy(FakeSwiggy):
    """Swiggy holds at most 3 of anything, whatever was asked for."""
    async def build_cart(self, token, address_id, selections):
        return await super().build_cart(token, address_id, [{**x, "quantity": min(x["quantity"], 3)} for x in selections])


def test_a_swap_between_pack_sizes_names_both_and_keeps_the_quantity_the_cart_held():
    async def go():
        ch, meta, swiggy, db = await logged_in(swiggy=CappingSwiggy(), prefs={"budget": 50})
        await to_items(ch, meta)
        await send(ch, text_msg(ALICE, "qty 1 5"))
        await send(ch, button_msg(ALICE, option(meta, ":build")))
        assert swiggy.last_selection[0]["quantity"] == 3  # the cart holds 3, not the 5 asked for
        await send(ch, list_msg(ALICE, option(meta, ":swaps")))
        row = [r for sec in meta.last()["interactive"]["action"]["sections"] for r in sec["rows"]][0]
        assert row["title"] == "Onion Premium" and row["description"] == "500 g instead of 1 kg, saves about ₹30"  # 3 x (40 - 30)
        await send(ch, list_msg(ALICE, option(meta, ":swap:0")))
        assert swiggy.last_selection[0] == {"spin_id": "on2", "sku_id": "sku-on2", "quantity": 3}  # as the web Switch: exactly what the cart held
        assert "Swapped Fresh Onion for Onion Premium. Same quantity: 3 x 500 g instead of 3 x 1 kg." in meta.texts()
    run(go())


def test_no_recipe_message_shows_a_rupee_price_before_a_cart_exists():
    async def go():
        ch, meta, swiggy, db = await logged_in(plan_runner=None) if False else await logged_in()
        assert not any("₹" in t for t in meta.texts())
        assert "rough estimate" not in str(meta.sent)
    run(go())
