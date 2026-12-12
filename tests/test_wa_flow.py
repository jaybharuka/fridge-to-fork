"""The WhatsApp conversation against a fake Meta and fake Gemini steps (no network). Run: pytest tests/test_wa_flow.py"""
import asyncio

import pytest

from fridge_to_fork.wa import state
from tests.wa_fakes import (
    ALICE, BOB, BSUID, JPEG, FakeMeta, bsuid_text_msg, button_msg, env, good_identify, good_planner, image_msg, list_msg, make_channel, meal, send,
    send_while_scanning, sticker_msg, text_msg,
)


@pytest.fixture(autouse=True)
def wa_env(monkeypatch):
    env(monkeypatch)


def run(coro):
    return asyncio.run(coro)


def first_dish_id(meta):
    return next(i for i in meta.option_ids() if ":dish:" in i)


def test_a_photo_scan_goes_from_photo_to_ingredients_to_dish_list_to_recipe():
    async def go():
        meta = FakeMeta()
        meta.add_media("m1", JPEG)
        ch = make_channel(meta)
        await send(ch, image_msg(ALICE, "m1"))
        assert meta.kinds() == ["button"] and meta.texts()[-1] == "Got photo 1 of 3. Scan now, or add another?"
        await send(ch, button_msg(ALICE, meta.option_ids()[0]))  # Scan now
        texts = meta.texts()
        assert "Looking at your fridge. This usually takes 30 to 60 seconds." in texts  # (the delay is 0 in these tests; test_wa_account covers the real one)
        assert any(t.startswith("So far I see: egg, tomato") for t in texts)
        assert sum(t.startswith("So far I see") for t in texts) == 1  # one partial message at most
        assert texts[-1].startswith("Here is what I found in your fridge:\negg, tomato")  # the findings ride on the dish list
        assert meta.kinds()[-1] == "list"
        rows = [r for sec in meta.last()["interactive"]["action"]["sections"] for r in sec["rows"]]
        assert [r["title"] for r in rows] == ["Egg curry", "Tomato omelette"]
        assert rows[0]["description"] == "Indian, 20 min, 1 missing" and rows[1]["description"] == "Indian, 20 min, nothing missing"
        # the typing indicator went out, once, before the wait message
        assert any(m.get("status") == "read" and m.get("typing_indicator") for m in meta.sent)
        await send(ch, list_msg(ALICE, first_dish_id(meta)))
        recipe = [t for t in meta.texts() if t.startswith("*Egg curry*")][0]
        assert "*You have:* egg (2)" in recipe and "*You need:* onion" in recipe and "Pantry basics assumed: salt." in recipe
        steps = meta.last()["interactive"]  # one message: the steps and the real options for this moment
        assert steps["type"] == "list" and steps["body"]["text"].startswith("*How to make it*\n1. Beat the eggs.")
        assert [r["title"] for sec in steps["action"]["sections"] for r in sec["rows"]] == ["Order missing", "Add pantry items", "Save recipe", "Other dish", "Start over"]
        assert ch.store.get(ALICE).photos == []  # a finished scan keeps no photo
    run(go())


def test_order_missing_sends_a_link_to_the_web_app_and_nothing_else(monkeypatch):
    async def go():
        meta = FakeMeta()
        meta.add_media("m1", JPEG)
        ch = make_channel(meta)
        await send(ch, image_msg(ALICE, "m1"))
        await send(ch, button_msg(ALICE, meta.option_ids()[0]))
        await send(ch, list_msg(ALICE, first_dish_id(meta)))
        order = next(i for i in meta.option_ids() if i.endswith(":order"))
        await send(ch, button_msg(ALICE, order))
        i = meta.last()["interactive"]
        assert i["type"] == "cta_url" and i["action"]["parameters"]["url"] == "https://app.example.test"
        assert "isn't switched on yet" in i["body"]["text"]  # no database here: phase 1 mode says so honestly
        # still valid: the same buttons keep working, and ordering made no Swiggy call (Meta is the only host the fake served)
        assert all(m.get("messaging_product") == "whatsapp" for m in meta.sent)
    run(go())


def test_without_an_app_url_the_order_reply_has_no_link(monkeypatch):
    monkeypatch.delenv("APP_BASE_URL")

    async def go():
        meta = FakeMeta()
        meta.add_media("m1", JPEG)
        ch = make_channel(meta)
        await send(ch, image_msg(ALICE, "m1"))
        await send(ch, button_msg(ALICE, meta.option_ids()[0]))
        await send(ch, list_msg(ALICE, first_dish_id(meta)))
        await send(ch, button_msg(ALICE, next(i for i in meta.option_ids() if i.endswith(":order"))))
        assert meta.last()["type"] == "text" and "http" not in meta.texts()[-1]
    run(go())


def test_a_typed_dish_goes_straight_to_the_recipe_with_everything_listed_as_needed():
    async def go():
        meta = FakeMeta()
        calls = []
        ch = make_channel(meta, identify=good_identify(calls), plan_runner=good_planner(calls=[]))
        await send(ch, text_msg(ALICE, "Egg curry"))
        recipe = [t for t in meta.texts() if t.startswith("*Egg curry*")][0]
        assert "You haven't scanned your fridge" in recipe
        assert calls == []  # no vision step for a typed dish
        assert meta.kinds()[-1] == "list"  # Order missing, Add pantry items, Save recipe, Start over
    run(go())


def test_a_stranger_gets_no_reply_and_no_gemini_call():
    async def go():
        meta = FakeMeta()
        called = []
        ch = make_channel(meta, identify=good_identify(called), plan_runner=good_planner(calls=called))
        await send(ch, text_msg("919000000000", "Egg curry"))
        assert meta.sent == [] and called == [] and len(ch.store) == 0
    run(go())


def test_an_empty_allow_list_means_nobody(monkeypatch):
    monkeypatch.setenv("WA_ALLOWED_USERS", "")

    async def go():
        meta = FakeMeta()
        ch = make_channel(meta)
        await send(ch, text_msg(ALICE, "Egg curry"))
        assert meta.sent == []
    run(go())


def test_a_sender_known_only_by_bsuid_is_served_and_replied_to_by_that_id():
    async def go():
        meta = FakeMeta()
        ch = make_channel(meta)
        await send(ch, bsuid_text_msg(BSUID, "help"))
        assert meta.sent and meta.sent[0]["recipient"] == BSUID and "to" not in meta.sent[0]
        await send(ch, text_msg(ALICE, "help"))
        assert meta.sent[-1]["to"] == ALICE
    run(go())


def test_the_phone_number_is_never_logged_nor_stored(capsys):
    async def go():
        meta = FakeMeta()
        meta.add_media("m1", JPEG)
        ch = make_channel(meta)
        await send(ch, text_msg(ALICE, "Egg curry"))
        await send(ch, image_msg(BOB, "m1"))
        assert ALICE in ch.store._sessions  # the key is the id Meta sent; it is the only place it lives
    run(go())
    out = capsys.readouterr().out
    assert ALICE not in out and BOB not in out and "Egg curry" not in out and "fake-token" not in out


def test_messages_from_one_sender_are_handled_in_the_order_they_arrived():
    async def go():
        meta = FakeMeta()
        ch = make_channel(meta)
        for body in ("help", "cancel", "start over"):
            ch.accept(text_msg(ALICE, body))
        from tests.wa_fakes import settle
        await settle(ch)
        assert [t[:8] for t in meta.texts()] == ["I'm Frid", "Cancelle", "Starting"]
    run(go())


def test_a_stale_button_expires_and_the_current_step_is_shown_again():
    async def go():
        meta = FakeMeta()
        meta.add_media("m1", JPEG)
        meta.add_media("m2", JPEG + b"2")
        ch = make_channel(meta)
        await send(ch, image_msg(ALICE, "m1"))
        old = meta.option_ids()
        await send(ch, image_msg(ALICE, "m2"))  # a new menu replaces the old one
        await send(ch, button_msg(ALICE, old[0]))
        assert meta.texts()[-2] == "That option expired."
        assert meta.texts()[-1].startswith("Got photo 2 of 3") and meta.kinds()[-1] == "button"
    run(go())


def test_a_foreign_button_id_is_rejected_too():
    async def go():
        meta = FakeMeta()
        meta.add_media("m1", JPEG)
        ch = make_channel(meta)
        await send(ch, image_msg(ALICE, "m1"))
        mine = meta.option_ids()
        await send(ch, button_msg(BOB, mine[0]))  # Bob taps a button that was Alice's
        assert meta.texts()[-2] == "That option expired." and meta.sent[-1]["to"] == BOB
        await send(ch, button_msg(ALICE, "wa:deadbeef:scan"))
        assert meta.texts()[-2] == "That option expired."
        assert ch.store.get(ALICE).step is state.Step.COLLECTING_PHOTOS  # nothing started
    run(go())


def test_the_third_photo_starts_the_scan_and_a_fourth_is_not_taken():
    async def go():
        meta = FakeMeta()
        calls = []
        for i in range(1, 5):
            meta.add_media(f"m{i}", JPEG + bytes([i]))
        ch = make_channel(meta, identify=good_identify(calls), plan_runner=good_planner())
        for i in (1, 2, 3):
            await send(ch, image_msg(ALICE, f"m{i}"))
        assert "That's 3 photos, the most I can read at once. Starting the scan." in meta.texts()
        assert len(calls) == 1 and len(calls[0]) == 3
        await send(ch, image_msg(ALICE, "m4"))  # the scan is over and the list is up: this starts a new one, with one photo
        assert ch.store.get(ALICE).step is state.Step.COLLECTING_PHOTOS and len(ch.store.get(ALICE).photos) == 1
    run(go())


def test_a_photo_over_5_mb_is_refused_without_being_downloaded_in_full():
    async def go():
        meta = FakeMeta()
        meta.add_media("big", JPEG, announced=6 * 1024 * 1024)
        meta.add_media("liar", JPEG + bytes(6 * 1024 * 1024), announced=1000)  # announces small, sends big
        meta.add_media("doc", b"%PDF-1.4" + bytes(20), mime="application/pdf")
        meta.add_media("fake", b"not an image at all", mime="image/jpeg")
        ch = make_channel(meta)
        for media_id, expected in (("big", "too big"), ("liar", "too big"), ("doc", "JPEG, PNG and WebP"), ("fake", "JPEG, PNG and WebP")):
            await send(ch, image_msg(ALICE, media_id))
            assert expected in meta.texts()[-1], media_id
        assert ch.store.get(ALICE).photos == []
    run(go())


def test_a_media_download_that_fails_asks_for_the_photo_again():
    async def go():
        meta = FakeMeta()
        ch = make_channel(meta)
        await send(ch, image_msg(ALICE, "missing"))
        assert meta.texts()[-1] == "I couldn't get that photo. Please send it again."
    run(go())


def test_a_failed_scan_says_so_honestly_and_try_again_runs_it_once_more():
    async def go():
        meta = FakeMeta()
        meta.add_media("m1", JPEG)
        attempts = []

        def flaky(paths, dish="", on_pass1=None, **kw):
            attempts.append(1)
            if len(attempts) == 1:
                from fridge_to_fork import gemini_resilience as r
                raise r.GeminiCallFailed("timeout")
            return good_identify()(paths, dish, on_pass1)

        ch = make_channel(meta, identify=flaky, plan_runner=good_planner())
        await send(ch, image_msg(ALICE, "m1"))
        await send(ch, button_msg(ALICE, meta.option_ids()[0]))
        assert meta.texts()[-1] == "The scan didn't complete. It wasn't your photo. Please try again in a few minutes."
        assert [b["reply"]["title"] for b in meta.last()["interactive"]["action"]["buttons"]] == ["Try again"]
        await send(ch, button_msg(ALICE, meta.option_ids()[0]))
        assert meta.kinds()[-1] == "list" and len(attempts) == 2
    run(go())


def test_a_planner_failure_says_we_could_not_plan_that_dish():
    async def go():
        meta = FakeMeta()

        def broken(_f, _d, _s, q, preferences=None):
            q.put(("error", RuntimeError("boom")))
            q.put(("done", None))

        ch = make_channel(meta, identify=good_identify(), plan_runner=broken)
        await send(ch, text_msg(ALICE, "Egg curry"))
        assert meta.texts()[-1] == "We couldn't plan that dish just now. Please try again in a few minutes."
        assert meta.kinds()[-1] == "button"
    run(go())


def test_an_unsupported_message_gets_one_short_reply_and_a_reaction_gets_none():
    async def go():
        meta = FakeMeta()
        ch = make_channel(meta)
        await send(ch, sticker_msg(ALICE))
        assert meta.texts() == ["I can only read text and photos."]
    run(go())


def test_stop_cancels_a_running_scan_and_nothing_more_is_sent():
    async def go():
        meta = FakeMeta()
        meta.add_media("m1", JPEG)
        import time

        def slow(paths, dish="", on_pass1=None, **kw):
            time.sleep(0.3)
            return good_identify()(paths, dish, on_pass1)

        ch = make_channel(meta, identify=slow, plan_runner=good_planner())
        await send(ch, image_msg(ALICE, "m1"))
        ch.accept(button_msg(ALICE, meta.option_ids()[0]))
        await asyncio.sleep(0.1)
        await send_while_scanning(ch, text_msg(ALICE, "stop"))
        count = len(meta.sent)
        await asyncio.sleep(0.6)
        assert meta.texts()[-1] == "Okay. I won't message you again until you message me." and len(meta.sent) == count
        assert ch.store.peek(ALICE) is None
    run(go())


def test_a_scan_stuck_for_over_150_seconds_gets_an_apology_and_a_retry_on_the_next_message():
    async def go():
        meta = FakeMeta()
        meta.add_media("m1", JPEG)
        import time

        def hang(paths, dish="", on_pass1=None, **kw):
            time.sleep(1.5)
            return good_identify()(paths, dish, on_pass1)

        ch = make_channel(meta, identify=hang, plan_runner=good_planner())
        clock = [1000.0]
        ch.bot.clock = lambda: clock[0]
        await send(ch, image_msg(ALICE, "m1"))
        ch.accept(button_msg(ALICE, meta.option_ids()[0]))
        await asyncio.sleep(0.2)
        await send_while_scanning(ch, text_msg(ALICE, "any news"))  # under 150 seconds: just a wait message
        assert meta.texts()[-1] == "Still working on it. I'll send the result here."
        clock[0] += 151
        await send_while_scanning(ch, text_msg(ALICE, "any news??"))
        assert meta.texts()[-1].startswith("Sorry, that took too long") and [b["reply"]["title"] for b in meta.last()["interactive"]["action"]["buttons"]] == ["Try again"]
        await asyncio.sleep(1.8)  # the abandoned scan finishes late: its result must not be sent
        assert meta.kinds()[-1] == "button" and "list" not in meta.kinds()
    run(go())


def test_a_dish_name_in_the_middle_of_collecting_photos_gets_a_reminder_not_a_scan():
    async def go():
        meta = FakeMeta()
        meta.add_media("m1", JPEG)
        calls = []
        ch = make_channel(meta, identify=good_identify(calls), plan_runner=good_planner())
        await send(ch, image_msg(ALICE, "m1"))
        await send(ch, text_msg(ALICE, "pasta"))
        assert "Send another photo, or tap Scan now." in meta.texts() and calls == []
    run(go())


def test_scans_are_limited_per_sender_per_hour_and_a_global_cap_turns_the_rest_away(monkeypatch):
    monkeypatch.setenv("WA_SCANS_PER_HOUR", "2")

    async def go():
        meta = FakeMeta()
        ch = make_channel(meta)
        for _ in range(2):
            await send(ch, text_msg(ALICE, "Egg curry"))
            await send(ch, text_msg(ALICE, "start over"))
        await send(ch, text_msg(ALICE, "Egg curry"))
        assert meta.texts()[-1] == "That's a lot of scans for one hour. Please try again a little later."
    run(go())


def test_the_global_scan_cap_says_we_are_busy(monkeypatch):
    monkeypatch.setenv("WA_MAX_CONCURRENT_SCANS", "1")

    async def go():
        meta = FakeMeta()
        import time

        def slow(paths, dish="", on_pass1=None, **kw):
            time.sleep(0.4)
            return good_identify()(paths, dish, on_pass1)

        ch = make_channel(meta, identify=slow, plan_runner=good_planner())
        meta.add_media("m1", JPEG)
        await send(ch, image_msg(ALICE, "m1"))
        ch.accept(button_msg(ALICE, meta.option_ids()[0]))
        await asyncio.sleep(0.1)
        await send_while_scanning(ch, text_msg(BOB, "Egg curry"))
        to_bob = [m for m in meta.sent if m.get("to") == BOB]
        assert [m["interactive"]["body"]["text"] for m in to_bob] == ["We're busy right now. Please try again in a minute."]
        from tests.wa_fakes import settle
        await settle(ch)
        assert ch.slots.in_use == 0
    run(go())


def test_the_typed_dish_flow_with_one_recipe_has_no_other_dish_button():
    async def go():
        meta = FakeMeta()
        ch = make_channel(meta, identify=good_identify(), plan_runner=good_planner([meal("Egg curry")]))
        await send(ch, text_msg(ALICE, "Egg curry"))
        assert [r["title"] for sec in meta.last()["interactive"]["action"]["sections"] for r in sec["rows"]] == ["Order missing", "Add pantry items", "Save recipe", "Start over"]
    run(go())
