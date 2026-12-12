"""Adding any grocery item to the cart draft (typed phrases and the pantry list) and the cart pictures. Fake Meta, Gemini and Swiggy only."""
import asyncio
import subprocess

import pytest

from fridge_to_fork.swiggy_common import SwiggyError
from fridge_to_fork.wa import bot_add, commands, vault
from fridge_to_fork.wa.bot_pictures import image_link
from tests.test_wa_order import logged_in, option, run, titles_of, to_cart, to_items
from tests.wa_fakes import ALICE, FakeSwiggy, button_msg, env, list_msg, opt, send, text_msg, vault_env


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    env(monkeypatch)
    vault_env(monkeypatch)
    monkeypatch.delenv("WA_SEARCHES_PER_MINUTE", raising=False)


def shop(**extra):
    s = FakeSwiggy()
    s.catalog = {
        "onion": [opt("on1", "Fresh Onion", 40, "1 kg"), opt("on2", "Onion Premium", 30, "500 g")],
        "tomato": [opt("to1", "Tomato Hybrid", 60, "1 kg")],
        "ginger garlic paste": [opt("gg1", "Ginger Garlic Paste", 55, "200 g"), opt("gg2", "Everest Ginger Garlic Paste", 70, "100 g"),
                                opt("gg3", "GG Paste Jar", 90, "300 g"), opt("gg4", "GG Paste Gone", 20, "50 g", available=False),
                                opt("gg5", "Garlic Paste", 45, "200 g"), opt("gg6", "Ginger Paste", 48, "200 g"), opt("gg7", "Paste 7", 50, "1 kg")],
        "milk": [opt("mi1", "Toned Milk", 30, "500 ml")],
        "salt": [opt("sa1", "Tata Salt", 28, "1 kg")],
        "saffron": [opt("sf1", "Saffron", 300, "1 g", available=False)],
        **extra,
    }
    return s


def visible(meta, since):
    return [m for m in meta.sent[since:] if m.get("type") in ("text", "interactive")]


def searches(swiggy):
    return [c for c in swiggy.calls if c[0] == "search"]


# ---- the cause -------------------------------------------------------------------------------------------------------------

def test_add_phrases_parse_to_a_name_and_a_pack_count():
    p = commands.parse_add
    assert p("add ginger garlic paste") == ("ginger garlic paste", 1)
    assert p("also add 2 milk") == ("milk", 2)
    assert p("I also need salt") == ("salt", 1)
    assert p("add eggs x6") == ("eggs", 6)
    assert p("Add 3x tomatoes") == ("tomatoes", 3)
    assert p("add some salt") == ("salt", 1)
    for not_an_add in ("add on dal", "add", "add 2", "add x6", "butter chicken", "add " + "a" * 60, "add 99 milk"):
        assert p(not_an_add) is None, not_an_add


# ---- typed adds ------------------------------------------------------------------------------------------------------------

def test_ginger_garlic_paste_is_added_from_a_typed_message_with_a_list_to_choose_from():
    async def go():
        ch, meta, swiggy, db = await logged_in(swiggy=shop())
        await to_items(ch, meta)
        before = len(meta.sent)
        await send(ch, text_msg(ALICE, "add ginger garlic paste"))
        assert searches(swiggy)[-1][2] == ["ginger garlic paste"]
        assert len(visible(meta, before)) == 1  # one message: the list
        assert titles_of(meta) == ["Ginger Garlic Paste", "Everest Ginger Garlic Pa", "GG Paste Jar", "Garlic Paste", "Ginger Paste", "Never mind"]  # 5 in stock, then back
        assert "Powered by Swiggy" in meta.texts()[-1]
        assert "build_cart" not in swiggy.names()
        before = len(meta.sent)
        await send(ch, list_msg(ALICE, option(meta, ":addpick:1")))
        assert len(visible(meta, before)) == 1  # the updated review, once
        text = meta.texts()[-1]
        assert text.startswith("Added Everest Ginger Garlic Paste.") and "3. Everest Ginger Garlic Paste (100 g) x1: ₹70" in text
        assert "build_cart" not in swiggy.names() and titles_of(meta) == ["Build cart", "Edit items", "Cancel"]
    run(go())


def test_the_list_row_texts_fit_whatsapps_limits():
    async def go():
        long = [opt("lg1", "A Very Long Product Name That Goes On And On", 10, "1 kg")]
        ch, meta, swiggy, db = await logged_in(swiggy=shop(**{"long thing": long}))
        await to_items(ch, meta)
        await send(ch, text_msg(ALICE, "add long thing"))
        row = meta.last()["interactive"]["action"]["sections"][0]["rows"][0]
        assert len(row["title"]) <= 24 and len(row["description"]) <= 72
    run(go())


def test_a_quantity_sets_the_pack_count_and_a_single_result_is_still_confirmed():
    async def go():
        ch, meta, swiggy, db = await logged_in(swiggy=shop())
        await to_items(ch, meta)
        await send(ch, text_msg(ALICE, "also add 2 milk"))
        assert titles_of(meta) == ["Toned Milk", "Never mind"] and "(2 packs)" in meta.texts()[-1]  # never added silently
        await send(ch, list_msg(ALICE, option(meta, ":addpick:0")))
        assert "3. Toned Milk (500 ml) x2: ₹60" in meta.texts()[-1]
    run(go())


def test_an_item_already_in_the_draft_gets_its_quantity_bumped_not_a_second_row():
    async def go():
        ch, meta, swiggy, db = await logged_in(swiggy=shop())
        await to_items(ch, meta)
        await send(ch, text_msg(ALICE, "add 2 onion"))
        await send(ch, list_msg(ALICE, option(meta, ":addpick:0")))  # Fresh Onion, already line 1 at x1
        text = meta.texts()[-1]
        assert text.startswith("Fresh Onion is now x3.") and "1. Fresh Onion (1 kg) x3: ₹120" in text and "3. " not in text
    run(go())


def test_an_add_phrase_after_the_cart_is_built_rebuilds_it_with_the_new_item():
    async def go():
        ch, meta, swiggy, db = await logged_in(swiggy=shop())
        await to_cart(ch, meta)
        await send(ch, text_msg(ALICE, "I also need salt"))
        await send(ch, list_msg(ALICE, option(meta, ":addpick:0")))
        assert [s["spin_id"] for s in swiggy.last_selection] == ["on1", "to1", "sa1"]
        text = meta.texts()[-1]
        assert text.startswith("Added Tata Salt.") and "3. Tata Salt (1 kg) x1: ₹28" in text and "*To pay:* ₹143" in text
    run(go())


def test_no_results_and_everything_out_of_stock_say_so_and_change_nothing():
    async def go():
        ch, meta, swiggy, db = await logged_in(swiggy=shop())
        await to_items(ch, meta)
        await send(ch, text_msg(ALICE, "add unobtainium"))
        assert meta.texts()[-1] == "I couldn't find unobtainium on Instamart. Try a different word."
        await send(ch, text_msg(ALICE, "add saffron"))
        assert meta.texts()[-1] == "saffron is out of stock on Instamart right now. Try a different word."
        await send(ch, text_msg(ALICE, "build"))  # the review is still there, unchanged
    run(go())


def test_a_swiggy_search_error_leaves_the_cart_as_it_was():
    async def go():
        ch, meta, swiggy, db = await logged_in(swiggy=shop())
        await to_cart(ch, meta)
        swiggy.raise_on["search"] = SwiggyError("upstream_unavailable", "down")
        await send(ch, text_msg(ALICE, "add milk"))
        assert "build_cart" in swiggy.names() and len([c for c in swiggy.calls if c[0] == "build_cart"]) == 1
        assert meta.texts()[-1] == "I couldn't search right now, try again in a moment. Your cart is unchanged."
        from tests.test_wa_place import ids_sent
        await send(ch, button_msg(ALICE, [i for i in ids_sent(meta) if i.endswith(":edit")][-1]))  # the cart still has its two items
        assert titles_of(meta)[:2] == ["1. Fresh Onion", "2. Tomato Hybrid"]
    run(go())


def test_the_web_apps_cart_cap_is_enforced(monkeypatch):
    assert bot_add.MAX_LINES == 40  # instamart_routes.Selection list max_length
    monkeypatch.setattr(bot_add, "MAX_LINES", 2)

    async def go():
        ch, meta, swiggy, db = await logged_in(swiggy=shop())
        await to_items(ch, meta)
        n = len(searches(swiggy))
        await send(ch, text_msg(ALICE, "add milk"))
        assert meta.texts()[-1] == "Your cart is full. Swiggy takes at most 2 different items at once." and len(searches(swiggy)) == n
    run(go())


def test_searches_are_rate_limited_per_person(monkeypatch):
    monkeypatch.setenv("WA_SEARCHES_PER_MINUTE", "2")

    async def go():
        ch, meta, swiggy, db = await logged_in(swiggy=shop())
        await to_items(ch, meta)
        for _ in range(3):
            await send(ch, text_msg(ALICE, "add milk"))
        assert len(searches(swiggy)) == 1 + 2  # the order's own search, then two adds
        assert "a lot of searches" in meta.texts()[-1]
    run(go())


def test_a_dish_name_containing_add_is_not_hijacked():
    async def go():
        ch, meta, swiggy, db = await logged_in(swiggy=shop())
        await to_items(ch, meta)
        n = len(searches(swiggy))
        await send(ch, text_msg(ALICE, "add on dal"))  # inside an order: just the review again
        assert len(searches(swiggy)) == n and titles_of(meta) == ["Build cart", "Edit items", "Cancel"]
        await send(ch, text_msg(ALICE, "start over"))
        await send(ch, text_msg(ALICE, "add ginger garlic paste"))  # outside an order it is a dish name, as before
        assert len(searches(swiggy)) == n and "Egg curry" in " ".join(meta.texts()) and "Instamart has these" not in meta.texts()[-1]
        await send(ch, text_msg(ALICE, "add on dal"))
        assert len(searches(swiggy)) == n
    run(go())


# ---- the pantry list ---------------------------------------------------------------------------------------------------------

def test_the_pantry_button_lists_the_basics_and_runs_the_same_search():
    async def go():
        ch, meta, swiggy, db = await logged_in(swiggy=shop())
        assert "Add pantry items" in titles_of(meta)
        await send(ch, list_msg(ALICE, option(meta, ":pantry")))
        assert titles_of(meta) == ["salt"] and meta.texts()[-1].startswith("Which pantry item")
        await send(ch, list_msg(ALICE, option(meta, ":pantry:0")))
        assert searches(swiggy)[-1][2] == ["salt"] and titles_of(meta) == ["Tata Salt", "Never mind"]
        await send(ch, list_msg(ALICE, option(meta, ":addpick:0")))
        text = meta.texts()[-1]
        assert "1. Fresh Onion" in text and "3. Tata Salt (1 kg) x1: ₹28" in text and "build_cart" not in swiggy.names()
    run(go())


def test_more_than_nine_basics_get_a_more_row(monkeypatch):
    from tests.wa_fakes import good_identify, good_planner, meal, make_swiggy_channel, FakeMeta
    from fridge_to_fork.wa.store import MemoryStore
    from datetime import timedelta
    from fridge_to_fork.wa import vault as v
    names = [f"spice{i}" for i in range(12)]

    async def go():
        m = meal("Egg curry")
        m.recipe_ingredients += [type(m.recipe_ingredients[0])(name=n, quantity="", estimated_price_inr=0, found_in_fridge=False, is_staple=True, category="pantry") for n in names]
        meta, swiggy, db = FakeMeta(), shop(), MemoryStore(persistent=True)
        ch = make_swiggy_channel(meta, swiggy, db, identify=good_identify(), plan_runner=good_planner([m]))
        await send(ch, text_msg(ALICE, "Egg curry"))
        await send(ch, list_msg(ALICE, option(meta, ":pantry")))
        t = titles_of(meta)
        assert len(t) == 10 and t[-1] == "More" and t[0] == "salt"
        await send(ch, list_msg(ALICE, option(meta, ":pantry_more")))
        assert titles_of(meta)[-1] == "More" and titles_of(meta)[0] != "salt"
    run(go())


# ---- ordering code is untouched ----------------------------------------------------------------------------------------------

def test_the_checkout_files_have_an_empty_diff_against_main():
    try:
        base = subprocess.run(["git", "merge-base", "HEAD", "main"], capture_output=True, text=True, timeout=20).stdout.strip()
        head = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, timeout=20).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        pytest.skip("git not available")
    if not base or base == head:
        pytest.skip("on main, or main is not available")
    files = ["fridge_to_fork/swiggy_common.py", "fridge_to_fork/instamart.py", "fridge_to_fork/food.py", "fridge_to_fork/order_hooks.py",
             "fridge_to_fork/wa/bot_confirm.py", "fridge_to_fork/wa/ordering.py", "frontend"]
    changed = subprocess.run(["git", "diff", "--name-only", base, "HEAD", "--", *files], capture_output=True, text=True, timeout=20).stdout.split()
    assert changed == []


def test_units_glued_to_digits_and_chatter_are_not_misread_as_adds():
    for text in ("add 100 gm sugar", "add 10kg rice", "add 1l milk", "add 2% milk", "add 7up", "I also need to stop", "I also want to cancel"):
        assert commands.parse_add(text) is None, text
    assert commands.parse_add("add 2 x tomatoes") == ("tomatoes", 2)


def test_a_pantry_pick_with_nothing_found_returns_to_the_recipe_not_a_dead_end():
    async def go():
        swiggy = shop()
        swiggy.catalog.pop("salt")
        ch, meta, swiggy, db = await logged_in(swiggy=swiggy, missing=())
        await send(ch, list_msg(ALICE, option(meta, ":pantry")))
        await send(ch, list_msg(ALICE, option(meta, ":pantry:0")))
        assert "couldn't find salt" in " ".join(meta.texts()[-3:]) and "Add pantry items" in titles_of(meta)  # the recipe's choices again
    run(go())


def test_pantry_picks_share_the_per_user_search_limit_with_typed_adds(monkeypatch):
    monkeypatch.setenv("WA_SEARCHES_PER_MINUTE", "1")

    async def go():
        # one search a minute: the pantry pick takes it (once, not twice), so a typed add right after is turned away
        ch, meta, swiggy, db = await logged_in(swiggy=shop())
        await send(ch, list_msg(ALICE, option(meta, ":pantry")))
        await send(ch, list_msg(ALICE, option(meta, ":pantry:0")))
        assert titles_of(meta) == ["Tata Salt", "Never mind"]
        await send(ch, list_msg(ALICE, option(meta, ":addpick:0")))
        n = len(searches(swiggy))
        await send(ch, text_msg(ALICE, "add milk"))
        assert "a lot of searches" in meta.texts()[-1] and len(searches(swiggy)) == n
    run(go())

    async def over_the_limit():
        # the minute's search is already used: a pantry pick is refused before any Swiggy call, and the list stays usable
        ch, meta, swiggy, db = await logged_in(swiggy=shop())
        assert ch.bot.limiter.check(f"search:{ALICE}", 1, 60.0)
        await send(ch, list_msg(ALICE, option(meta, ":pantry")))
        calls = len(swiggy.calls)
        await send(ch, list_msg(ALICE, option(meta, ":pantry:0")))
        assert "a lot of searches" in " ".join(meta.texts()[-2:]) and len(swiggy.calls) == calls
    run(over_the_limit())
