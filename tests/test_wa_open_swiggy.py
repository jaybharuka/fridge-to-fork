"""The Pay in Swiggy hand-over: an Open Instamart button when a link is configured, the plain text otherwise. Fakes only."""
import pytest

from tests.test_wa_order import logged_in, option, run, titles_of, to_cart
from tests.test_wa_place import ids_sent
from tests.wa_fakes import ALICE, button_msg, env, send, vault_env

URL = "https://www.swiggy.com/instamart"
TEXT = "Your cart is ready in the Swiggy app. Open Swiggy, check the cart and pay there.\nPowered by Swiggy"


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    env(monkeypatch)
    vault_env(monkeypatch)
    monkeypatch.delenv("WA_SWIGGY_OPEN_URL", raising=False)


def pay_button(meta):
    return [i for i in ids_sent(meta) if i.endswith(":pay_swiggy")][-1]


def ctas(meta):
    return [m["interactive"] for m in meta.sent if m.get("interactive", {}).get("type") == "cta_url"]


def test_pay_in_swiggy_sends_an_open_instamart_button_to_the_default_url():
    async def go():
        ch, meta, swiggy, db = await logged_in()
        await to_cart(ch, meta)
        await send(ch, button_msg(ALICE, pay_button(meta)))
        cta = ctas(meta)[-1]
        assert cta["action"]["parameters"] == {"display_text": "Open Instamart", "url": URL}
        assert cta["body"]["text"] == ("Your cart is ready in Swiggy. Open Instamart and sign in with the same Swiggy account to check it and pay.\n"
                                      "Powered by Swiggy")
        assert len(cta["action"]["parameters"]["display_text"]) <= 20
    run(go())


def test_the_url_comes_from_the_setting(monkeypatch):
    monkeypatch.setenv("WA_SWIGGY_OPEN_URL", "https://example.test/open")

    async def go():
        ch, meta, swiggy, db = await logged_in()
        await to_cart(ch, meta)
        await send(ch, button_msg(ALICE, pay_button(meta)))
        assert ctas(meta)[-1]["action"]["parameters"]["url"] == "https://example.test/open"
    run(go())


def test_an_empty_setting_falls_back_to_the_text_message(monkeypatch):
    monkeypatch.setenv("WA_SWIGGY_OPEN_URL", "")

    async def go():
        ch, meta, swiggy, db = await logged_in()
        await to_cart(ch, meta)
        await send(ch, button_msg(ALICE, pay_button(meta)))
        assert ctas(meta) == [] and meta.texts()[-1] == TEXT
    run(go())


def test_a_failed_send_falls_back_to_the_text_message():
    async def go():
        ch, meta, swiggy, db = await logged_in()
        await to_cart(ch, meta)
        meta.fail_sends = [400]  # Meta refuses the button message; the text goes out next
        await send(ch, button_msg(ALICE, pay_button(meta)))
        assert ctas(meta) == [] and meta.texts()[-1] == TEXT
    run(go())


def test_a_link_that_is_not_https_is_never_sent(monkeypatch):
    monkeypatch.setenv("WA_SWIGGY_OPEN_URL", "http://insecure.test")

    async def go():
        ch, meta, swiggy, db = await logged_in()
        await to_cart(ch, meta)
        await send(ch, button_msg(ALICE, pay_button(meta)))
        assert ctas(meta) == [] and meta.texts()[-1] == TEXT
    run(go())


def test_the_over_limit_cart_still_shows_its_message_and_buttons_and_adds_the_open_button(monkeypatch):
    monkeypatch.setenv("WA_ORDERING_ENABLED", "1")
    monkeypatch.setenv("WA_MAX_ORDER_VALUE", "100")

    async def go():
        ch, meta, swiggy, db = await logged_in()
        await to_cart(ch, meta)
        cart = [m for m in meta.sent if m.get("type") == "interactive" and "*Your cart*" in m["interactive"]["body"]["text"]][-1]["interactive"]
        assert "Orders above ₹100 are paid in the Swiggy app. Your cart is ready there." in cart["body"]["text"]
        assert [b["reply"]["title"] for b in cart["action"]["buttons"]] == ["Pay in Swiggy", "Edit items"]
        assert ctas(meta)[-1]["action"]["parameters"]["url"] == URL and "Powered by Swiggy" in ctas(meta)[-1]["body"]["text"]
        await send(ch, button_msg(ALICE, pay_button(meta)))  # the buttons still work after the extra message
        assert len(ctas(meta)) == 2
    run(go())


def test_over_limit_with_no_setting_is_the_old_message_only(monkeypatch):
    monkeypatch.setenv("WA_ORDERING_ENABLED", "1")
    monkeypatch.setenv("WA_MAX_ORDER_VALUE", "100")
    monkeypatch.setenv("WA_SWIGGY_OPEN_URL", "")

    async def go():
        ch, meta, swiggy, db = await logged_in()
        await to_cart(ch, meta)
        assert ctas(meta) == [] and "Orders above ₹100 are paid in the Swiggy app." in meta.texts()[-1]
    run(go())
