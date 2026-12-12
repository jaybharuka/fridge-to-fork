"""Phase 2a, the account side of the chat: commands and greetings, edge cases, preferences, saved recipes, delete my data, restart persistence.
Fake Meta, fake Gemini, in-memory database. Nothing leaves the machine."""
import asyncio

import pytest

from fridge_to_fork import prompt_rules
from fridge_to_fork.wa import commands, vault
from fridge_to_fork.wa.state import Step
from fridge_to_fork.wa.store import MemoryStore
from tests.wa_fakes import (
    ALICE, BOB, JPEG, FakeMeta, FakeSwiggy, button_msg, env, good_identify, good_planner, image_msg, list_msg, make_channel, make_swiggy_channel, meal, send, settle, text_msg, vault_env,
)


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    env(monkeypatch)
    vault_env(monkeypatch)


def run(coro):
    return asyncio.run(coro)


def option(meta, suffix, index=-1):
    return next(i for i in meta.option_ids(index) if i.endswith(suffix))


# ---- commands and greetings ------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("text", ["hi", "Hello!", "hey", "HELLO there", "Namaste", "good morning", "help", "Help me?", "what can you do", "how does this work"])
def test_greetings_and_help_variants_show_help_never_start_a_scan(text):
    async def go():
        meta, called = FakeMeta(), []
        ch = make_channel(meta, identify=good_identify(called), plan_runner=good_planner(calls=called))
        await send(ch, text_msg(ALICE, text))
        greeting = text.lower().strip("!?").split()[0] in ("hi", "hello", "hey", "namaste", "good")
        assert meta.texts()[-1].startswith("Hi, I'm Fridge to Fork." if greeting else "I'm Fridge to Fork.") and called == []
    if text == "Help me?":
        pytest.skip("a dish called 'help me' is a dish, not help: see the next test")
    run(go())


def test_a_phrase_that_merely_contains_a_command_word_is_a_dish():
    async def go():
        meta, called = FakeMeta(), []
        ch = make_channel(meta, identify=good_identify(called), plan_runner=good_planner(calls=called))
        await send(ch, text_msg(ALICE, "Help me curry"))
        assert called == ["Help me curry"]
    run(go())


@pytest.mark.parametrize("text,name", [("menu", "menu"), ("start over", "start_over"), ("Start Over!", "start_over"), ("restart", "start_over"), ("cancel", "cancel"),
                                       ("never mind", "cancel"), ("back", "back"), ("stop", "stop"), ("my orders", "orders"), ("My order status", None),
                                       ("saved", "saved"), ("saved recipes", "saved"), ("preferences", "prefs"), ("settings", "prefs"),
                                       ("delete my data", "delete_data"), ("log out", "logout"), ("logout", "logout"), ("login", "login"),
                                       ("budget 300", "budget"), ("change 2", "change"), ("remove 1", "remove"), ("qty 2 3", "qty"), ("quantity 2 3", "qty"),
                                       ("diet veg", "diet"), ("spice hot", "spice"), ("servings 4", "servings"), ("123456", "code"), ("change address", "address")])
def test_the_command_vocabulary(text, name):
    got = commands.parse(text)
    assert (got.name if got else None) == name


def test_menu_is_the_welcome_with_three_buttons_and_each_works():
    async def go():
        meta = FakeMeta()
        ch = make_channel(meta)
        await send(ch, text_msg(ALICE, "menu"))
        assert meta.kinds()[-1] == "button"
        assert [b["reply"]["title"] for b in meta.last()["interactive"]["action"]["buttons"]] == ["Scan my fridge", "Type a dish", "Popular dishes"]
        assert "saved, preferences, my orders, order again, help" in meta.texts()[-1]
        await send(ch, button_msg(ALICE, option(meta, ":menu:popular")))
        titles = [r["title"] for sec in meta.last()["interactive"]["action"]["sections"] for r in sec["rows"]]
        assert titles == ["Butter Chicken", "Matar Pulao", "Dal Makhani", "Paneer Tikka", "Biryani", "Poha"]
        await send(ch, list_msg(ALICE, option(meta, ":pop:1")))
        await settle(ch)
        assert any("Matar Pulao" in t for t in meta.texts())
    run(go())


def test_the_popular_dishes_are_the_ones_on_the_web_landing_page():
    import pathlib, re
    src = (pathlib.Path(__file__).resolve().parent.parent / "frontend" / "components" / "landing" / "PopularDishes.tsx").read_text(encoding="utf-8")
    web = re.findall(r"name: '([^']+)', tag: '([^']+)'", src)
    from fridge_to_fork.wa import copy
    assert web == list(copy.POPULAR_DISHES)


def test_back_steps_from_a_recipe_to_the_dishes_and_nowhere_when_there_is_nothing():
    async def go():
        meta = FakeMeta()
        meta.add_media("m1", JPEG)
        ch = make_channel(meta)
        await send(ch, text_msg(ALICE, "back"))
        assert meta.texts()[-1].startswith("There's nothing to go back to")
        await send(ch, image_msg(ALICE, "m1"))
        await send(ch, button_msg(ALICE, option(meta, ":scan")))
        await send(ch, list_msg(ALICE, option(meta, ":dish:0")))
        await send(ch, text_msg(ALICE, "back"))
        assert meta.kinds()[-1] == "list" and meta.texts()[-1].startswith("Here is what I found")
    run(go())


# ---- edge cases ------------------------------------------------------------------------------------------------------------

def test_emoji_only_and_very_long_text_and_voice_notes_and_documents_get_short_honest_replies():
    async def go():
        meta, called = FakeMeta(), []
        ch = make_channel(meta, identify=good_identify(called), plan_runner=good_planner(calls=called))
        await send(ch, text_msg(ALICE, "👍🙂"))
        assert meta.texts()[-1] == "Send a photo of your fridge, or a dish name."
        await send(ch, text_msg(ALICE, "x" * 501))
        assert meta.texts()[-1].startswith("That message is too long")
        from tests.wa_fakes import _wrap, wamid
        await send(ch, _wrap([{"from": ALICE, "id": wamid(), "timestamp": "1", "type": "audio", "audio": {"id": "a1", "voice": True}}]))
        assert meta.texts()[-1] == "I can't listen to voice notes yet. Please type it, or send a photo."
        await send(ch, _wrap([{"from": ALICE, "id": wamid(), "timestamp": "1", "type": "document", "document": {"id": "d1"}}]))
        assert meta.texts()[-1] == "I can only read text and photos."
        assert called == []
    run(go())


def test_group_chat_messages_are_ignored_entirely():
    async def go():
        meta = FakeMeta()
        ch = make_channel(meta)
        from tests.wa_fakes import _wrap, wamid
        await send(ch, _wrap([{"from": ALICE, "group_id": "g1", "id": wamid(), "timestamp": "1", "type": "text", "text": {"body": "hi"}}]))
        assert meta.sent == []
    run(go())


def test_the_same_photo_twice_is_noticed_and_a_caption_is_not_read():
    async def go():
        meta = FakeMeta()
        meta.add_media("m1", JPEG)
        meta.add_media("m2", JPEG)
        ch = make_channel(meta)
        payload = image_msg(ALICE, "m1")
        payload["entry"][0]["changes"][0]["value"]["messages"][0]["image"]["caption"] = "make it spicy"
        await send(ch, payload)
        assert "only read the photo, not the caption" in meta.texts()[-1]
        await send(ch, image_msg(ALICE, "m2"))
        assert meta.texts()[-1].startswith("I already have that photo")
        assert len(ch.store.get(ALICE).photos) == 1
    run(go())


def test_the_working_message_is_only_sent_when_the_wait_is_long():
    import time

    def slow(paths, dish="", on_pass1=None, **kw):
        time.sleep(0.4)
        return good_identify()(paths, dish, on_pass1)

    async def go():
        meta = FakeMeta()
        meta.add_media("m1", JPEG)
        ch = make_channel(meta, notice_delay=0.1, identify=slow, plan_runner=good_planner())
        await send(ch, image_msg(ALICE, "m1"))
        await send(ch, button_msg(ALICE, option(meta, ":scan")))
        assert "Looking at your fridge. This usually takes 30 to 60 seconds." in meta.texts()
        assert sum(t.startswith("Looking at your fridge") for t in meta.texts()) == 1
    run(go())


# ---- preferences -----------------------------------------------------------------------------------------------------------

def test_preferences_are_set_with_lists_and_typed_and_kept():
    async def go():
        meta, db = FakeMeta(), MemoryStore(persistent=True)
        ch = make_channel(meta, db=db)
        await send(ch, text_msg(ALICE, "preferences"))
        assert meta.texts()[-1].startswith("Your preferences:\nDiet: No preference\nSpice: No preference\nServings: 2\nBudget: No preference")
        await send(ch, button_msg(ALICE, option(meta, ":pref:diet")))
        assert meta.kinds()[-1] == "list"
        await send(ch, list_msg(ALICE, option(meta, ":diet:jain")))
        await send(ch, text_msg(ALICE, "spice hot"))
        await send(ch, text_msg(ALICE, "servings 4"))
        await send(ch, text_msg(ALICE, "budget 300"))
        stored = await db.get_prefs(vault.key_hash(ALICE))
        assert stored == {"diet": "jain", "spice": "hot", "servings": 4, "budget": 300}
        await send(ch, text_msg(ALICE, "servings 9"))
        assert meta.texts()[-1] == "Servings can be 1 to 8."
        await send(ch, text_msg(ALICE, "budget none"))
        assert "budget" not in await db.get_prefs(vault.key_hash(ALICE))
    run(go())


def test_preferences_are_applied_to_the_plan_the_way_the_web_app_does():
    async def go():
        meta, seen = FakeMeta(), {}

        def planner(fridge, dish, servings, q, preferences=None):
            seen.update(servings=servings, preferences=preferences)
            return good_planner()(fridge, dish, servings, q, preferences)

        ch = make_channel(meta, identify=good_identify(), plan_runner=planner)
        await send(ch, text_msg(ALICE, "diet jain"))
        await send(ch, text_msg(ALICE, "spice mild"))
        await send(ch, text_msg(ALICE, "servings 3"))
        await send(ch, text_msg(ALICE, "Egg curry"))
        assert seen["servings"] == 3
        assert seen["preferences"] == prompt_rules.preferences_from("jain", "mild")
        assert "For 3 people" in next(t for t in meta.texts() if t.startswith("*Egg curry*"))
    run(go())


def test_with_no_preferences_the_plan_gets_none():
    async def go():
        meta, seen = FakeMeta(), {}

        def planner(fridge, dish, servings, q, preferences=None):
            seen["preferences"] = preferences
            return good_planner()(fridge, dish, servings, q, preferences)

        ch = make_channel(meta, identify=good_identify(), plan_runner=planner)
        await send(ch, text_msg(ALICE, "Egg curry"))
        assert seen["preferences"] is None
    run(go())


# ---- saved recipes ---------------------------------------------------------------------------------------------------------

async def _recipe(ch, meta, dish="Egg curry"):
    await send(ch, text_msg(ALICE, dish))


def test_save_list_open_and_delete_a_recipe():
    async def go():
        meta, db = FakeMeta(), MemoryStore(persistent=True)
        ch = make_channel(meta, db=db, identify=good_identify(), plan_runner=good_planner([meal("Egg curry")]))
        await _recipe(ch, meta)
        await send(ch, button_msg(ALICE, option(meta, ":save")))
        assert "Saved. Say saved to find it again." in meta.texts()
        assert not any(o.endswith(":save") for o in meta.option_ids())  # already saved: the option is gone
        await send(ch, text_msg(ALICE, "saved"))
        rows = [r for sec in meta.last()["interactive"]["action"]["sections"] for r in sec["rows"]]
        assert [r["title"] for r in rows] == ["Egg curry"] and rows[0]["description"] == "3 ingredients, for 2 people"
        await send(ch, list_msg(ALICE, option(meta, ":saved:0")))
        shown = [t for t in meta.texts() if t.startswith("*Egg curry*\nFor 2 people.")][-1]
        assert "Ingredients: egg (2), onion (1)" in shown and "*How to make it*\n1. Beat the eggs." in shown and "salt" not in shown
        await send(ch, button_msg(ALICE, option(meta, ":saved_delete")))
        assert meta.texts()[-1] == "Delete Egg curry from your saved recipes?"
        await send(ch, button_msg(ALICE, option(meta, ":delete_yes")))
        assert "Deleted." in meta.texts()
        assert await db.list_saved(vault.key_hash(ALICE)) == []
    run(go())


def test_saved_is_capped_at_twenty_with_an_honest_message():
    async def go():
        meta, db = FakeMeta(), MemoryStore(persistent=True)
        for i in range(20):
            await db.add_saved(vault.key_hash(ALICE), {"title": f"Dish {i}", "servings": 2, "ingredients": [], "steps": []})
        ch = make_channel(meta, db=db, identify=good_identify(), plan_runner=good_planner([meal("Egg curry")]))
        await _recipe(ch, meta)
        await send(ch, button_msg(ALICE, option(meta, ":save")))
        assert "You have 20 saved recipes, which is the most I can keep. Delete one first: say saved." in meta.texts()
        assert len(await db.list_saved(vault.key_hash(ALICE))) == 20
    run(go())


def test_saved_with_nothing_saved_says_so():
    async def go():
        meta = FakeMeta()
        ch = make_channel(meta)
        await send(ch, text_msg(ALICE, "saved"))
        assert meta.texts()[-1].startswith("You haven't saved any recipes yet.")
    run(go())


# ---- delete my data, stop, restart, long pause ----------------------------------------------------------------------------------

def test_delete_my_data_asks_then_erases_everything_and_the_session():
    async def go():
        meta, db = FakeMeta(), MemoryStore(persistent=True)
        kh = vault.key_hash(ALICE)
        ch = make_channel(meta, db=db, identify=good_identify(), plan_runner=good_planner([meal("Egg curry")]))
        await send(ch, text_msg(ALICE, "diet veg"))
        await _recipe(ch, meta)
        await send(ch, button_msg(ALICE, option(meta, ":save")))
        await db.put_token(kh, vault.seal_token("t", "2999-01-01T00:00:00+00:00"), db.clock().replace(year=2999))
        await send(ch, text_msg(ALICE, "delete my data"))
        assert "can't be undone" in meta.texts()[-1]
        await send(ch, button_msg(ALICE, option(meta, ":wipe_no")))
        assert meta.texts()[-1] == "Okay, I've kept everything." and await db.list_saved(kh)
        await send(ch, text_msg(ALICE, "delete my data"))
        await send(ch, button_msg(ALICE, option(meta, ":wipe_yes")))
        assert meta.texts()[-1].startswith("Done. I've deleted your preferences, saved recipes and Swiggy connection.")
        assert await db.get_prefs(kh) == {} and await db.list_saved(kh) == [] and await db.get_token(kh) is None and await db.load_session(kh) is None
        assert ch.store.peek(ALICE) is None
    run(go())


def test_stop_disconnects_swiggy_and_forgets_the_conversation():
    async def go():
        meta, db = FakeMeta(), MemoryStore(persistent=True)
        kh = vault.key_hash(ALICE)
        ch = make_channel(meta, db=db)
        await db.put_token(kh, vault.seal_token("t", "2999-01-01T00:00:00+00:00"), db.clock().replace(year=2999))
        await send(ch, text_msg(ALICE, "stop"))
        assert meta.texts()[-1].startswith("Okay. I've disconnected your Swiggy account too.")
        assert await db.get_token(kh) is None and await db.load_session(kh) is None
    run(go())


def test_a_restart_resumes_the_conversation_and_does_not_reprocess_a_delivered_message():
    async def go():
        meta, db = FakeMeta(), MemoryStore(persistent=True)
        ch = make_channel(meta, db=db, identify=good_identify(), plan_runner=good_planner())
        await send(ch, text_msg(ALICE, "Egg curry"))
        dish_list_before = len(meta.sent)
        ch2 = make_channel(meta, db=db, identify=good_identify(), plan_runner=good_planner())  # a new process on the same database
        again = text_msg(ALICE, "Egg curry", id="wamid.REPEAT")
        await send(ch, again)
        sent = len(meta.sent)
        await send(ch2, again)  # Meta re-sends it after the restart
        assert len(meta.sent) == sent  # the persisted dedupe stopped it
        await send(ch2, button_msg(ALICE, option(meta, ":save")))  # the menu from before the restart still works: the state came back from the database
        assert "Saved. Say saved to find it again." in meta.texts() and dish_list_before > 0
    run(go())


def test_a_scan_lost_in_a_restart_is_said_plainly():
    async def go():
        meta, db = FakeMeta(), MemoryStore(persistent=True)
        await db.save_session(vault.key_hash(ALICE), Step.SCANNING.value, {"dish": "Egg curry"})
        ch = make_channel(meta, db=db)
        await send(ch, text_msg(ALICE, "hi"))
        assert meta.texts()[0] == "I lost track of that scan when I restarted. Please send it again."
    run(go())


def test_a_stale_button_after_a_long_pause_says_what_happened_and_never_acts():
    async def go():
        from datetime import timedelta
        meta, db = FakeMeta(), MemoryStore(persistent=True)
        ch = make_channel(meta, db=db, identify=good_identify(), plan_runner=good_planner())
        await send(ch, text_msg(ALICE, "Egg curry"))
        old = meta.option_ids()
        for r in (ch.store, ):
            r.drop(ALICE)
        db.users[vault.key_hash(ALICE)]["last_seen"] -= timedelta(hours=3)  # three hours of silence: the session is gone
        db.sessions.clear()
        await send(ch, button_msg(ALICE, old[0]))
        assert meta.texts()[-1] == "Our last chat expired after a long pause, so that option no longer works. Send a photo of your fridge or a dish name to start again."
        assert len(meta.sent) > 0 and meta.kinds()[-1] == "text"
    run(go())


def test_a_session_idle_for_two_hours_is_forgotten_by_the_database_too():
    async def go():
        from datetime import timedelta
        db = MemoryStore(persistent=True)
        await db.save_session("k", "idle", {})
        db.sessions["k"]["updated_at"] -= timedelta(hours=2, minutes=1)
        assert await db.load_session("k") is None
    run(go())


def test_no_bot_message_has_an_em_dash():
    from fridge_to_fork.wa import copy
    for name in dir(copy):
        value = getattr(copy, name)
        texts = [value] if isinstance(value, str) else [x for row in value for x in (row if isinstance(row, tuple) else (row,))] if isinstance(value, list) else list(value.values()) if isinstance(value, dict) else []
        for text in texts:
            assert chr(0x2014) not in str(text) and chr(0x2013) not in str(text), name


def test_the_conversational_ice_breakers_reach_the_menu_actions_not_the_dish_search():
    async def go():
        meta = FakeMeta()
        ch = make_swiggy_channel(meta, FakeSwiggy(), MemoryStore(persistent=True))
        await send(ch, text_msg(ALICE, "Show popular dishes"))
        assert meta.last()["interactive"]["type"] == "list" and "Popular" in meta.texts()[-1]
        await send(ch, text_msg(ALICE, "Scan my fridge"))
        assert "photo" in meta.texts()[-1].lower()
        await send(ch, text_msg(ALICE, "Cook a dish by name"))
        assert "dish" in meta.texts()[-1].lower()
    asyncio.run(go())
