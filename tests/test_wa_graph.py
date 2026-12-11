"""The Graph client's request shapes and limits, and the bot copy's limits, against a fake Meta."""
import asyncio

import httpx
import pytest

from fridge_to_fork.wa import copy
from fridge_to_fork.wa.graph import GraphClient, GraphError, MediaBadType, MediaTooLarge
from tests.wa_fakes import ALICE, BSUID, GRAPH_BASE, JPEG, FakeMeta, env


@pytest.fixture(autouse=True)
def wa_env(monkeypatch):
    env(monkeypatch)


def client(meta):
    return GraphClient(transport=meta.transport)


def run(coro):
    return asyncio.run(coro)


def test_every_send_goes_through_the_configured_base_version_and_phone_number_id_with_the_bearer_token():
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((str(request.url), request.headers["authorization"]))
        return httpx.Response(200, json={})

    async def go():
        g = GraphClient(transport=httpx.MockTransport(handler))
        await g.send_text(ALICE, "hi")
        await g.send_typing("wamid.1")
    run(go())
    assert seen == [(f"{GRAPH_BASE}/v99.0/111/messages", "Bearer fake-token")] * 2


def test_a_text_reply_shape():
    meta = FakeMeta()
    run(client(meta).send_text(ALICE, "hello"))
    assert meta.sent == [{"messaging_product": "whatsapp", "recipient_type": "individual", "to": ALICE, "type": "text", "text": {"body": "hello", "preview_url": False}}]


def test_a_bsuid_goes_in_recipient_not_to():
    meta = FakeMeta()
    run(client(meta).send_text(BSUID, "hello"))
    assert meta.sent[0]["recipient"] == BSUID and "to" not in meta.sent[0]


def test_button_limits():
    g = client(FakeMeta())
    run(g.send_buttons(ALICE, "x" * 1024, [("a", "t" * 20), ("b", "b"), ("c", "c")]))
    for bad in (
        lambda: g.send_buttons(ALICE, "x", [("a", "1"), ("b", "2"), ("c", "3"), ("d", "4")]),   # 4 buttons
        lambda: g.send_buttons(ALICE, "x", [("a", "t" * 21)]),                                     # title 21
        lambda: g.send_buttons(ALICE, "x" * 1025, [("a", "t")]),                                   # body 1025
        lambda: g.send_buttons(ALICE, "x", []),
    ):
        with pytest.raises(ValueError):
            run(bad())


def test_list_limits():
    meta = FakeMeta()
    g = client(meta)
    rows = [(f"id{i}", "t" * 24, "d" * 72) for i in range(10)]
    run(g.send_list(ALICE, "x" * 4096, "b" * 20, rows))
    assert len(meta.sent[0]["interactive"]["action"]["sections"][0]["rows"]) == 10
    for bad in (
        lambda: g.send_list(ALICE, "x", "b", rows + [("id10", "t", "d")]),        # 11 rows
        lambda: g.send_list(ALICE, "x", "b", [("i", "t" * 25, "d")]),            # row title 25
        lambda: g.send_list(ALICE, "x", "b", [("i", "t", "d" * 73)]),            # description 73
        lambda: g.send_list(ALICE, "x", "b", [("i" * 201, "t", "d")]),           # row id 201
        lambda: g.send_list(ALICE, "x", "b" * 21, [("i", "t", "d")]),            # button label 21
        lambda: g.send_list(ALICE, "x" * 4097, "b", [("i", "t", "d")]),          # body 4097
    ):
        with pytest.raises(ValueError):
            run(bad())


def test_a_link_button_is_https_only_and_labelled():
    meta = FakeMeta()
    g = client(meta)
    run(g.send_link_button(ALICE, "body", "Open the app", "https://app.example.test"))
    assert meta.sent[0]["interactive"]["action"] == {"name": "cta_url", "parameters": {"display_text": "Open the app", "url": "https://app.example.test"}}
    with pytest.raises(ValueError):
        run(g.send_link_button(ALICE, "body", "Open", "http://insecure.test"))


def test_a_text_over_4096_is_refused_before_it_is_sent():
    meta = FakeMeta()
    with pytest.raises(ValueError):
        run(client(meta).send_text(ALICE, "x" * 4097))
    assert meta.sent == []


def test_a_5xx_is_retried_once_and_a_4xx_is_not():
    meta = FakeMeta()
    meta.fail_sends = [503]
    run(client(meta).send_text(ALICE, "hi"))
    assert len(meta.sent) == 1
    meta.fail_sends = [400]
    with pytest.raises(GraphError) as e:
        run(client(meta).send_text(ALICE, "hi"))
    assert (e.value.status, e.value.code) == (400, 131000) and "hi" not in str(e.value) and ALICE not in str(e.value)


def test_media_is_fetched_in_two_steps_with_the_token_and_returned_in_memory():
    meta = FakeMeta()
    meta.add_media("m1", JPEG)
    assert run(client(meta).download_media("m1")) == JPEG
    assert meta.media_requests == ["m1"] and all(h == "Bearer fake-token" for h in meta.auth_headers)


@pytest.mark.parametrize("announced,data,mime,error", [
    pytest.param(6 * 1024 * 1024, JPEG, "image/jpeg", MediaTooLarge, id="announced-over-5mb"),
    pytest.param(10, JPEG + bytes(5 * 1024 * 1024), "image/jpeg", MediaTooLarge, id="announces-small-streams-big"),
    pytest.param(None, b"%PDF-1.4" + bytes(8), "application/pdf", MediaBadType, id="pdf"),
    pytest.param(None, b"GIF89a" + bytes(8), "image/gif", MediaBadType, id="gif"),
    pytest.param(None, b"just text, not a photo", "image/jpeg", MediaBadType, id="label-says-jpeg-bytes-say-no"),
])
def test_media_that_is_too_big_or_not_a_photo_is_refused(announced, data, mime, error):
    meta = FakeMeta()
    meta.add_media("m", data, mime, announced)
    with pytest.raises(error):
        run(client(meta).download_media("m"))


def test_a_media_id_cannot_smuggle_a_path():
    with pytest.raises(ValueError):
        run(client(FakeMeta()).download_media("../../secret"))


def test_the_media_url_must_be_https():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"url": "http://evil.test/x", "mime_type": "image/jpeg", "file_size": 10})

    with pytest.raises(GraphError):
        run(GraphClient(transport=httpx.MockTransport(handler)).download_media("m"))


# ---- the bot copy -----------------------------------------------------------------------------------------------------------

STRINGS = {k: v for k, v in vars(copy).items() if k.isupper() and isinstance(v, str)}


def test_no_bot_copy_has_an_em_or_en_dash_and_clean_removes_them_from_model_text():
    for name, text in STRINGS.items():
        assert chr(0x2014) not in text and chr(0x2013) not in text, name
    assert copy.clean(f"a {chr(0x2014)} b") == "a - b"


def test_button_and_list_labels_fit_whatsapps_limits():
    for name, text in STRINGS.items():
        if name.startswith("BTN_") or name in ("DISH_LIST_BUTTON", "ORDER_LINK_BUTTON"):
            assert len(text) <= 20, name
    assert len(copy.PHOTO_BODY.format(n=3)) <= 1024 and len(copy.NEXT_BODY) <= 1024 and len(copy.ORDER_LINK_BODY) <= 1024
    assert len(copy.DISH_LIST_BODY) <= 4096
    assert copy.cut("x" * 40, 24) == "x" * 24
