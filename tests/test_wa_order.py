"""Ordering in the chat up to and including the reviewed cart: addresses, items, edits with buttons and typed shortcuts, the real cart, budget,
offers, my orders, order again, and failures. Fake Meta, fake Gemini, FAKE SWIGGY: no call leaves the machine, no cart is built anywhere.
(Placing a real order is tests/test_wa_place.py.)"""
import asyncio
from datetime import timedelta

import pytest

from fridge_to_fork.swiggy_common import SwiggyError
from fridge_to_fork.wa import vault
from fridge_to_fork.wa.store import MemoryStore
from tests.wa_fakes import (
    ALICE, FakeMeta, FakeSwiggy, button_msg, env, good_identify, good_planner, list_msg, make_swiggy_channel, meal, opt, send, text_msg, vault_env,
)

READY = "Your cart is ready in the Swiggy app. Open Swiggy to check out."


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    env(monkeypatch)
    vault_env(monkeypatch)


def run(coro):
    return asyncio.run(coro)


def titles_of(meta):
    # the Open Instamart link message (cta_url) carries no options, so skip it
    i = next(m["interactive"] for m in reversed(meta.sent) if m.get("interactive", {}).get("type") != "cta_url")
    if i["type"] == "button":
        return [b["reply"]["title"] for b in i["action"]["buttons"]]
    return [r["title"] for sec in i["action"]["sections"] for r in sec["rows"]]


def option(meta, suffix):
    return next(i for i in meta.option_ids() if i.endswith(suffix))


def tap(meta, suffix):
    i = option(meta, suffix)
    return list_msg(ALICE, i) if meta.last()["interactive"]["type"] == "list" else button_msg(ALICE, i)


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


def cart_text(meta):
    return [t for t in meta.texts() if "*Your cart* at" in t][-1]


def test_order_missing_shows_the_picked_items_with_prices_and_touches_no_cart():
    async def go():
        ch, meta, swiggy, db = await logged_in()
        await to_items(ch, meta)
        text = meta.texts()[-1]
        assert text.startswith("For Egg curry, at Home:\n1. Fresh Onion (1 kg) x1: ₹40\n2. Tomato Hybrid (1 kg) x1: ₹60\n")
        assert "Items: about ₹100. Delivery and fees come after the cart is built." in text and "change 2" not in text  # no typed-command clutter
        assert text.endswith("Build this in your Swiggy cart? It replaces whatever is in your Swiggy cart now. I won't place the order.")
        assert swiggy.names() == ["addresses", "search"] and "build_cart" not in swiggy.names()
        assert titles_of(meta) == ["Build cart", "Edit items", "Cancel"]
        assert set(swiggy.calls[1][2]) == {"onion", "tomato"} and swiggy.calls[0][1] == "swiggy-token"
    run(go())


def test_cancel_leaves_the_swiggy_cart_alone():
    async def go():
        ch, meta, swiggy, db = await logged_in()
        await to_items(ch, meta)
        await send(ch, button_msg(ALICE, option(meta, ":order_cancel")))
        assert meta.texts()[-1] == "Okay, I haven't touched your Swiggy cart." and "build_cart" not in swiggy.names()
    run(go())


def test_build_cart_is_one_message_with_swiggys_bill_in_one_money_format_and_buttons():
    async def go():
        swiggy = FakeSwiggy()
        swiggy.delivery_fee = 35.7
        ch, meta, swiggy, db = await logged_in(swiggy=swiggy)
        await to_cart(ch, meta)
        cart = meta.texts()[-1]
        assert cart == ("*Your cart* at Home\n1. Fresh Onion (1 kg) x1: ₹40\n2. Tomato Hybrid (1 kg) x1: ₹60\nItem total: ₹100\nDelivery fee: ₹35.70\n"
                        "*To pay:* ₹135.70\nPowered by Swiggy\n\n" + READY)
        assert swiggy.last_selection == [{"spin_id": "on1", "sku_id": "sku-on1", "quantity": 1}, {"spin_id": "to1", "sku_id": "sku-to1", "quantity": 1}]
        assert titles_of(meta) == ["Pay in Swiggy", "Edit items"]  # ordering is off by default: no Place order
        assert not any("Fridge to Fork" in t for t in titles_of(meta))
        assert not any(n for n in swiggy.names() if "order" in n and n not in ("orders", "active_order_ids"))
    run(go())


def test_each_step_sends_exactly_one_message():
    """Nothing in the address, items, build or cart steps can send a message twice."""
    async def go():
        ch, meta, swiggy, db = await logged_in()
        before = len(meta.sent)
        await to_items(ch, meta)
        assert len(meta.sent) - before == 2 and meta.texts().count(meta.texts()[-1]) == 1  # (the typing indicator) + the items message
        before = len(meta.sent)
        await send(ch, button_msg(ALICE, option(meta, ":build")))
        visible = [m for m in meta.sent[before:] if m.get("type") in ("text", "interactive")]
        assert len(visible) == 1 and visible[0]["type"] == "interactive"  # the cart and its buttons are ONE message (a wait notice only if it is long)
    run(go())


def test_typed_shortcuts_still_work_before_and_after_the_cart_is_built():
    async def go():
        ch, meta, swiggy, db = await logged_in()
        await to_items(ch, meta)
        await send(ch, text_msg(ALICE, "qty 1 3"))
        assert "1. Fresh Onion (1 kg) x3: ₹120" in meta.texts()[-1]
        await send(ch, text_msg(ALICE, "change 1"))
        assert titles_of(meta) == ["Onion Premium", "Onion Pack"]  # the unavailable one is not offered
        assert [r["description"] for sec in meta.last()["interactive"]["action"]["sections"] for r in sec["rows"]][0] == "500 g ₹30"
        await send(ch, list_msg(ALICE, option(meta, ":alt:1")))
        assert "1. Onion Premium (500 g) x3: ₹90" in meta.texts()[-1]
        await send(ch, button_msg(ALICE, option(meta, ":build")))
        assert swiggy.last_selection[0] == {"spin_id": "on2", "sku_id": "sku-on2", "quantity": 3}
        await send(ch, text_msg(ALICE, "remove 2"))  # after the build: the cart is rebuilt
        assert swiggy.names().count("build_cart") == 2 and len(swiggy.last_selection) == 1
        await send(ch, text_msg(ALICE, "remove 1"))
        assert meta.texts()[-1].startswith("That was the last item")
        await send(ch, text_msg(ALICE, "change 7"))
        assert meta.texts()[-1].startswith("Send a photo of your fridge first")
    run(go())


def test_edit_items_with_buttons_quantity_swap_and_remove():
    async def go():
        ch, meta, swiggy, db = await logged_in()
        await to_cart(ch, meta)
        await send(ch, button_msg(ALICE, option(meta, ":edit")))
        assert titles_of(meta) == ["1. Fresh Onion", "2. Tomato Hybrid", "See offers", "Back to cart"]
        await send(ch, list_msg(ALICE, option(meta, ":item:0")))
        assert meta.texts()[-1] == "Fresh Onion (1 kg)\nx1: ₹40" and titles_of(meta) == ["Quantity", "Swap", "Remove"]
        await send(ch, button_msg(ALICE, option(meta, ":item_qty")))
        assert titles_of(meta)[:3] == ["1", "2", "3"] and len(titles_of(meta)) == 8
        await send(ch, list_msg(ALICE, option(meta, ":qty:3")))
        assert swiggy.last_selection[0]["quantity"] == 3 and "Fresh Onion (1 kg) x3: ₹120" in cart_text(meta)
        await send(ch, button_msg(ALICE, option(meta, ":edit")))
        await send(ch, list_msg(ALICE, option(meta, ":item:0")))
        await send(ch, button_msg(ALICE, option(meta, ":item_swap")))
        assert titles_of(meta) == ["Onion Premium", "Onion Pack"]
        await send(ch, list_msg(ALICE, option(meta, ":alt:1")))
        assert swiggy.last_selection[0]["spin_id"] == "on2"
        await send(ch, button_msg(ALICE, option(meta, ":edit")))
        await send(ch, list_msg(ALICE, option(meta, ":item:1")))
        await send(ch, button_msg(ALICE, option(meta, ":item_remove")))
        assert len(swiggy.last_selection) == 1 and "Tomato" not in cart_text(meta)
    run(go())


def test_edit_items_before_the_cart_is_built_changes_only_the_picks():
    async def go():
        ch, meta, swiggy, db = await logged_in()
        await to_items(ch, meta)
        await send(ch, button_msg(ALICE, option(meta, ":edit")))
        await send(ch, list_msg(ALICE, option(meta, ":item:1")))
        await send(ch, button_msg(ALICE, option(meta, ":item_qty")))
        await send(ch, list_msg(ALICE, option(meta, ":qty:2")))
        assert "2. Tomato Hybrid (1 kg) x2: ₹120" in meta.texts()[-1] and "build_cart" not in swiggy.names()
        await send(ch, text_msg(ALICE, "back"))  # back from nowhere special: still the items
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


def two_addresses():
    swiggy = FakeSwiggy()
    swiggy.addresses_data = [{"id": "a1", "label": "Home", "addressLine": "12 MG Road, Indiranagar, Bengaluru", "category": "HOME"},
                             {"id": "a2", "label": "Work", "addressLine": "Tower B, Whitefield", "category": "WORK"},
                             {"id": "a3", "label": "Work", "addressLine": "Tower C, Whitefield", "category": "WORK"}]
    return swiggy


def test_two_saved_addresses_ask_by_label_only_then_remember_with_order_here_or_change():
    async def go():
        ch, meta, swiggy, db = await logged_in(swiggy=two_addresses())
        await to_items(ch, meta)
        assert titles_of(meta) == ["Home", "Work 1", "Work 2"] and all(not r.get("description") for sec in meta.last()["interactive"]["action"]["sections"] for r in sec["rows"])
        wire = str(meta.sent)
        assert "MG Road" not in wire and "Whitefield" not in wire  # no address line ever leaves the server
        await send(ch, list_msg(ALICE, option(meta, ":addr:1")))
        assert meta.texts()[-1].startswith("For Egg curry, at Work 1:")
        assert (await db.get_prefs(vault.key_hash(ALICE)))["address_id"] == "a2"
        await send(ch, text_msg(ALICE, "start over"))
        await send(ch, text_msg(ALICE, "Egg curry"))
        await to_items(ch, meta)
        assert meta.texts()[-1] == "Delivering to Work 1." and titles_of(meta) == ["Order here", "Change"]  # remembered: one tap, not a list
        await send(ch, button_msg(ALICE, option(meta, ":addr_here")))
        assert meta.texts()[-1].startswith("For Egg curry, at Work 1:")
        await send(ch, text_msg(ALICE, "start over"))
        await send(ch, text_msg(ALICE, "Egg curry"))
        await to_items(ch, meta)
        await send(ch, button_msg(ALICE, option(meta, ":addr_change")))
        assert titles_of(meta) == ["Home", "Work 1", "Work 2"]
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
        assert "That's ₹15 over your ₹100 budget." in cart_text(meta)
        await send(ch, button_msg(ALICE, option(meta, ":edit")))
        assert "Cheaper options" in titles_of(meta)
        await send(ch, list_msg(ALICE, option(meta, ":swaps")))
        rows = [r for sec in meta.last()["interactive"]["action"]["sections"] for r in sec["rows"]]
        assert rows[0]["title"] == "Onion Premium" and rows[0]["description"] == "500 g instead of 1 kg, saves about ₹10"
        await send(ch, list_msg(ALICE, option(meta, ":swap:0")))
        assert swiggy.last_selection[0]["spin_id"] == "on2"
        assert cart_text(meta).startswith("Swapped Fresh Onion for Onion Premium. Same quantity: 1 x 500 g instead of 1 x 1 kg.\n\n*Your cart* at Home")
    run(go())


def test_under_budget_and_no_budget():
    async def go():
        ch, meta, swiggy, db = await logged_in(prefs={"budget": 500})
        await to_cart(ch, meta)
        assert "That's within your ₹500 budget." in cart_text(meta)
        ch, meta, swiggy, db = await logged_in()
        await to_cart(ch, meta)
        assert "budget" not in cart_text(meta)
    run(go())


def test_offers_are_listed_in_edit_items_applied_and_the_new_total_shown_in_the_cart():
    async def go():
        ch, meta, swiggy, db = await logged_in()
        await to_cart(ch, meta)
        await send(ch, button_msg(ALICE, option(meta, ":edit")))
        assert "See offers" in titles_of(meta)
        await send(ch, list_msg(ALICE, option(meta, ":offers")))
        assert titles_of(meta) == ["Save 20 rupees"]  # the one that does not apply is not offered
        await send(ch, list_msg(ALICE, option(meta, ":offer:0")))
        assert cart_text(meta).startswith("Applied Save 20 rupees. You save ₹20. New total: ₹95.\n\n*Your cart* at Home")
        assert "*To pay:* ₹95" in cart_text(meta)
        assert swiggy.calls[-1][:3] == ("apply_coupon", "swiggy-token", "addr-home") and swiggy.calls[-1][3] == "SAVE20"
    run(go())


def test_offers_row_is_hidden_when_none_apply():
    async def go():
        swiggy = FakeSwiggy()
        swiggy.coupons = {"available": True, "items": [{"code": "X", "title": "X", "applicable": False}]}
        ch, meta, swiggy, db = await logged_in(swiggy=swiggy)
        await to_cart(ch, meta)
        await send(ch, button_msg(ALICE, option(meta, ":edit")))
        assert "See offers" not in titles_of(meta)
    run(go())


def test_a_cart_below_instamarts_minimum_is_not_called_ready():
    async def go():
        swiggy = FakeSwiggy()
        swiggy.min_order = 500
        ch, meta, swiggy, db = await logged_in(swiggy=swiggy)
        await to_cart(ch, meta)
        shown = cart_text(meta)
        assert "Heads up: Instamart's minimum order is ₹500." in shown
        assert shown.endswith("Swiggy won't let you check out yet. See the heads up above.") and "ready in the Swiggy app" not in shown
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


ORDERS = [
    {"orderId": "o1", "status": "OUT_FOR_DELIVERY", "addressId": "addr-home", "items": [{"name": "Onion", "quantity": 1}, {"name": "Tomato", "quantity": 2}, {"name": "Milk", "quantity": 1}]},
    {"orderId": "o2", "status": "DELIVERED", "addressId": "addr-home", "items": [{"name": "Eggs", "quantity": 12}]},
    {"orderId": "o3", "status": "CANCELLED", "addressId": None, "items": []},
]


def test_my_orders_uses_only_swiggys_own_status_fields_and_offers_order_again():
    async def go():
        swiggy = FakeSwiggy()
        swiggy.orders_data = ORDERS
        swiggy.status_data = {"o1": {"statusText": "On the way", "minutesLeft": 12, "delivered": False, "cancelled": False, "etaText": None},
                              "o2": {"statusText": "Delivered", "minutesLeft": None, "delivered": True, "cancelled": False, "etaText": None}}
        ch, meta, swiggy, db = await logged_in(swiggy=swiggy)
        await send(ch, text_msg(ALICE, "my orders"))
        assert meta.texts()[-1] == ("Your latest orders:\n1. Onion, Tomato and 1 more: On the way, about 12 min left\n2. Eggs: delivered\n"
                                    "3. Order: cancelled\nStatus comes straight from Swiggy.")
        assert titles_of(meta) == ["Order again"]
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


def test_order_again_lists_recent_orders_and_starts_a_new_cart_review_with_the_same_items_and_quantities():
    async def go():
        swiggy = FakeSwiggy()
        swiggy.orders_data = [ORDERS[0]]
        swiggy.catalog = {"onion": [opt("on1", "Fresh Onion", 40, "1 kg")], "tomato": [opt("to1", "Tomato Hybrid", 60, "1 kg")], "milk": [opt("mi1", "Milk", 30, "500 ml")]}
        ch, meta, swiggy, db = await logged_in(swiggy=swiggy)
        await send(ch, text_msg(ALICE, "order again"))
        assert titles_of(meta) == ["Onion, Tomato +1"] and "wa:" in meta.option_ids()[0]
        await send(ch, list_msg(ALICE, option(meta, ":again:0")))
        text = meta.texts()[-1]
        assert text.startswith("For Your earlier order, at Home:") and "2. Tomato Hybrid (1 kg) x2: ₹120" in text  # the quantity of 2 is kept
        assert "build_cart" not in swiggy.names()  # a review only: nothing is built until Build cart
        assert titles_of(meta) == ["Build cart", "Edit items", "Cancel"]
    run(go())


def test_order_again_with_no_orders_says_so():
    async def go():
        ch, meta, swiggy, db = await logged_in()
        await send(ch, text_msg(ALICE, "order again"))
        assert meta.texts()[-1] == "You have no earlier orders to repeat."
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


def test_pay_in_swiggy_hands_over_with_the_open_instamart_button_and_leaves_nothing_open():
    async def go():
        ch, meta, swiggy, db = await logged_in()
        await to_cart(ch, meta)
        await send(ch, button_msg(ALICE, option(meta, ":pay_swiggy")))
        i = meta.last()["interactive"]
        assert i["type"] == "cta_url"  # a link to Instamart, never an invented cart URL
        assert i["action"]["parameters"]["url"] == "https://www.swiggy.com/instamart"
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
        await send(ch, button_msg(ALICE, option(meta, ":edit")))
        await send(ch, list_msg(ALICE, option(meta, ":swaps")))
        row = [r for sec in meta.last()["interactive"]["action"]["sections"] for r in sec["rows"]][0]
        assert row["title"] == "Onion Premium" and row["description"] == "500 g instead of 1 kg, saves about ₹30"  # 3 x (40 - 30)
        await send(ch, list_msg(ALICE, option(meta, ":swap:0")))
        assert swiggy.last_selection[0] == {"spin_id": "on2", "sku_id": "sku-on2", "quantity": 3}  # as the web Switch: exactly what the cart held
        assert "Swapped Fresh Onion for Onion Premium. Same quantity: 3 x 500 g instead of 3 x 1 kg." in cart_text(meta)
    run(go())


def test_no_recipe_message_shows_a_rupee_price_before_a_cart_exists():
    async def go():
        ch, meta, swiggy, db = await logged_in()
        assert not any("₹" in t for t in meta.texts())
        assert "rough estimate" not in str(meta.sent)
    run(go())


def test_done_cancel_and_back_after_the_session_expired_get_a_gentle_reply():
    async def go():
        ch, meta, swiggy, db = await logged_in()
        await to_items(ch, meta)
        cancel_id, done_id = option(meta, ":order_cancel"), "wa:abcd:order_done"
        db.sessions.clear()  # the stored conversation expired
        ch.bot.store.drop(ALICE)
        for stale in (cancel_id, done_id, "wa:abcd:confirm_cancel", "wa:abcd:edit_back"):
            await send(ch, button_msg(ALICE, stale))
            assert meta.texts()[-1] == "No problem. Send a photo of your fridge or a dish name whenever you like."
        await send(ch, button_msg(ALICE, "wa:abcd:build"))  # anything that would DO something is still refused
        assert "That option expired." in meta.texts()
    run(go())


def test_a_message_delivered_twice_is_answered_once_even_by_a_restarted_channel():
    async def go():
        ch, meta, swiggy, db = await logged_in()
        before = len(meta.sent)
        msg = button_msg(ALICE, option(meta, ":order"), id="wamid.dup")
        await send(ch, msg)
        after_first = len(meta.sent)
        await send(ch, msg)  # Meta redelivers: same process
        ch2 = make_swiggy_channel(meta, swiggy, db, identify=good_identify(), plan_runner=good_planner())  # a fresh process on the same database
        await send(ch2, msg)
        assert after_first > before and len(meta.sent) == after_first
    run(go())


def test_both_cart_reviews_say_powered_by_swiggy():
    async def go():
        ch, meta, swiggy, db = await logged_in()
        await to_items(ch, meta)
        assert "Items: about" in meta.texts()[-1] and "\nPowered by Swiggy\n" in meta.texts()[-1]  # the pre-build review
        await send(ch, button_msg(ALICE, option(meta, ":build")))
        assert "*Your cart*" in meta.texts()[-1] and "\nPowered by Swiggy\n" in meta.texts()[-1]  # the built cart
    run(go())
