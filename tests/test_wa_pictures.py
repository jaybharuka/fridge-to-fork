"""Product pictures in the cart review, by link, one message each, then the complete text review last. Fake Meta and fake Swiggy only."""
from fridge_to_fork.wa import vault
from fridge_to_fork.wa.bot_pictures import image_link
from tests.test_wa_order import logged_in, option, run, titles_of, to_cart, to_items
from tests.test_wa_add import shop, visible
from tests.wa_fakes import ALICE, button_msg, env, opt, send, text_msg, vault_env
import pytest

NAMES = ["onion", "tomato", "milk", "salt", "rice", "dal", "ghee"]


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    env(monkeypatch)
    vault_env(monkeypatch)


def many(n):
    s = shop()
    for i, name in enumerate(NAMES):
        s.catalog[name] = [opt(f"p{i}", f"Item {i}", 10 + i, "1 kg")]
    return s, tuple(NAMES[:n])


def test_six_items_give_six_pictures_in_order_then_one_text_review_with_buttons_last():
    async def go():
        swiggy, missing = many(6)
        ch, meta, swiggy, db = await logged_in(swiggy=swiggy, missing=missing)
        await to_items(ch, meta)
        before = len(meta.sent)
        await send(ch, button_msg(ALICE, option(meta, ":build")))
        kinds = [m.get("type") for m in meta.sent[before:] if m.get("type") in ("image", "text", "interactive")]
        assert kinds == ["image"] * 6 + ["interactive"]
        assert [i["link"] for i in meta.images()] == [f"https://img.example/p{i}.jpg" for i in range(6)]
        assert meta.images()[0]["caption"] == "Item 0 (1 kg)\nx1: ₹10"
        assert meta.sent[-1]["interactive"]["type"] == "button" and "*Your cart*" in meta.texts()[-1]  # the buttons message is last
    run(go())


def test_seven_items_give_six_pictures_and_an_and_n_more_note():
    async def go():
        swiggy, missing = many(7)
        ch, meta, swiggy, db = await logged_in(swiggy=swiggy, missing=missing)
        await to_cart(ch, meta)
        assert len(meta.images()) == 6
        assert "Pictures for the first 6 items, and 1 more." in meta.texts()[-1] and "7. Item 6" in meta.texts()[-1]
    run(go())


def test_a_rejected_picture_never_blocks_the_review_and_logs_only_counts_and_the_code(capsys):
    async def go():
        ch, meta, swiggy, db = await logged_in(swiggy=shop())
        meta.reject_images = True
        await to_cart(ch, meta)
        assert meta.images() == [] and "*Your cart*" in meta.texts()[-1] and titles_of(meta)[-1] == "Edit items"
        out = capsys.readouterr().out
        assert "pictures failed 2 of 2 codes=131053" in out and "img.example" not in out
        # most failed: no more pictures this session
        meta.reject_images = False
        await send(ch, text_msg(ALICE, "start over"))
        await send(ch, text_msg(ALICE, "Egg curry"))
        await to_cart(ch, meta)
        assert meta.images() == []
    run(go())


def test_pictures_off_sends_text_only_and_is_remembered_and_deleted_with_the_data():
    async def go():
        ch, meta, swiggy, db = await logged_in(swiggy=shop())
        await send(ch, text_msg(ALICE, "pictures off"))
        assert meta.texts()[-1] == "Okay, no pictures. Your cart will be text only."
        assert (await db.get_prefs(vault.key_hash(ALICE))).get("pictures") == "off"
        await send(ch, text_msg(ALICE, "preferences"))
        assert "Pictures: off (say pictures on)" in meta.texts()[-1]
        await send(ch, text_msg(ALICE, "Egg curry"))  # a fresh recipe, then order it
        await to_cart(ch, meta)
        assert meta.images() == []
        await db.delete_user(vault.key_hash(ALICE))
        assert (await db.get_prefs(vault.key_hash(ALICE))).get("pictures") is None
        await send(ch, text_msg(ALICE, "pictures on"))
        assert meta.texts()[-1] == "Okay, your cart will show pictures."
    run(go())


def test_an_item_with_no_image_link_is_skipped_without_error():
    async def go():
        swiggy = shop()
        swiggy.image_for = {"on1": None}
        ch, meta, swiggy, db = await logged_in(swiggy=swiggy)
        await to_cart(ch, meta)
        assert [i["link"] for i in meta.images()] == ["https://img.example/to1.jpg"] and "*Your cart*" in meta.texts()[-1]
    run(go())


def test_pictures_are_sent_once_for_a_new_cart_not_after_every_edit():
    async def go():
        ch, meta, swiggy, db = await logged_in(swiggy=shop())
        await to_cart(ch, meta)
        n = len(meta.images())
        await send(ch, text_msg(ALICE, "qty 1 3"))
        assert len(meta.images()) == n
    run(go())


def test_webp_links_become_jpeg_when_the_url_shape_allows_it_else_are_skipped():
    assert image_link("https://cdn.example/image/upload/f_auto,q_80/abc.webp") == "https://cdn.example/image/upload/f_jpg,q_80/abc.jpg"
    assert image_link("https://cdn.example/image/upload/f_auto,q_80/abc") == "https://cdn.example/image/upload/f_jpg,q_80/abc"
    assert image_link("https://cdn.example/other/abc.webp") is None
    assert image_link("https://cdn.example/other/abc.png?x=1") == "https://cdn.example/other/abc.png?x=1"
    assert image_link("http://cdn.example/a.jpg") is None and image_link(None) is None and image_link("https://x/a b.jpg") is None


def test_a_slow_picture_never_holds_the_review_for_long(monkeypatch):
    import asyncio
    from fridge_to_fork.wa import bot_pictures
    monkeypatch.setattr(bot_pictures, "PICTURES_BUDGET", 0.05)

    async def go():
        ch, meta, swiggy, db = await logged_in(swiggy=shop())

        async def slow(*a, **k):
            await asyncio.sleep(1)
        ch.bot.graph.send_image = slow
        await to_cart(ch, meta)
        assert "*Your cart*" in meta.texts()[-1] and meta.images() == []
    run(go())


def test_the_review_says_pictures_only_when_some_went_out():
    async def go():
        swiggy, missing = many(7)
        swiggy.image_for = {f"p{i}": None for i in range(7)}  # no links at all
        ch, meta, swiggy, db = await logged_in(swiggy=swiggy, missing=missing)
        await to_cart(ch, meta)
        assert "Pictures for the first" not in meta.texts()[-1]
    run(go())
