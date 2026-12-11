"""The /wa/webhook door: handshake, signature, kill switch, allow-list, de-duplication, rate limits, immediate ACK. Fake Meta, fake Gemini."""
import json
import time

import pytest
from fastapi.testclient import TestClient

import app as a
from fridge_to_fork.wa import webhook
from tests.wa_fakes import (
    ALICE, APP_SECRET, JPEG, VERIFY_TOKEN, FakeMeta, env, good_identify, good_planner, image_msg, make_channel, signed, sign, status_msg, text_msg,
)


@pytest.fixture
def meta(monkeypatch):
    env(monkeypatch)
    m = FakeMeta()
    webhook.set_channel(make_channel(m))
    yield m
    webhook.set_channel(None)


@pytest.fixture
def client(meta):
    with TestClient(a.app) as c:  # the context keeps one event loop alive, so background tasks started by a request can finish
        yield c


def wait(timeout=5.0):
    ch = webhook.get_channel()
    deadline = time.monotonic() + timeout
    while ch.tasks or ch.bot.tasks:
        assert time.monotonic() < deadline, "did not settle"
        time.sleep(0.02)


def post(client, payload, headers=None):
    raw, good = signed(payload)
    return client.post("/wa/webhook", content=raw, headers=headers if headers is not None else good)


# ---- handshake -------------------------------------------------------------------------------------------------------------

def test_the_handshake_echoes_the_challenge_for_the_right_token(client):
    r = client.get("/wa/webhook", params={"hub.mode": "subscribe", "hub.verify_token": VERIFY_TOKEN, "hub.challenge": "1158201444"})
    assert (r.status_code, r.text) == (200, "1158201444")


@pytest.mark.parametrize("params", [
    {"hub.mode": "subscribe", "hub.verify_token": "wrong", "hub.challenge": "1"},
    {"hub.mode": "subscribe", "hub.challenge": "1"},
    {"hub.mode": "unsubscribe", "hub.verify_token": VERIFY_TOKEN, "hub.challenge": "1"},
])
def test_the_handshake_refuses_a_wrong_missing_or_misplaced_token(client, params):
    assert client.get("/wa/webhook", params=params).status_code == 403


def test_the_handshake_refuses_everything_when_no_verify_token_is_configured(client, monkeypatch):
    monkeypatch.setenv("WHATSAPP_VERIFY_TOKEN", "")
    assert client.get("/wa/webhook", params={"hub.mode": "subscribe", "hub.verify_token": "", "hub.challenge": "1"}).status_code == 403


# ---- signature -------------------------------------------------------------------------------------------------------------

def test_a_correctly_signed_body_is_accepted_and_answered_at_once(client, meta):
    assert post(client, text_msg(ALICE, "help")).status_code == 200
    wait()
    assert meta.texts() and meta.texts()[0].startswith("I'm Fridge to Fork")


@pytest.mark.parametrize("make_headers", [
    lambda raw: {},                                                               # unsigned
    lambda raw: {"X-Hub-Signature-256": sign(raw, "another-secret")},           # signed with the wrong secret
    lambda raw: {"X-Hub-Signature-256": sign(raw)[:-2] + "00"},                 # one byte off
    lambda raw: {"X-Hub-Signature-256": sign(raw).replace("sha256=", "sha1=")}, # wrong scheme
    lambda raw: {"X-Hub-Signature-256": sign(raw + b" ")},                      # signature of a different body
])
def test_an_unsigned_or_wrongly_signed_body_is_refused_with_403_and_nothing_runs(client, meta, make_headers):
    raw = json.dumps(text_msg(ALICE, "help")).encode()
    assert client.post("/wa/webhook", content=raw, headers=make_headers(raw)).status_code == 403
    wait()
    assert meta.sent == [] and len(webhook.get_channel().store) == 0


def test_with_no_app_secret_configured_nothing_is_accepted(client, meta, monkeypatch):
    monkeypatch.setenv("WHATSAPP_APP_SECRET", "")
    raw = json.dumps(text_msg(ALICE, "help")).encode()
    assert client.post("/wa/webhook", content=raw, headers={"X-Hub-Signature-256": sign(raw, "")}).status_code == 403


def test_a_huge_body_is_refused_before_anything_else(client):
    assert client.post("/wa/webhook", content=b"x" * (1024 * 1024 + 1), headers={"X-Hub-Signature-256": "sha256=00"}).status_code == 413


# ---- kill switch -----------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("value", ["", "0", "false", "no", "off"])
def test_with_the_kill_switch_off_the_whole_wa_path_is_404(client, meta, monkeypatch, value):
    monkeypatch.setenv("WA_ENABLED", value)
    assert client.get("/wa/webhook", params={"hub.mode": "subscribe", "hub.verify_token": VERIFY_TOKEN, "hub.challenge": "1"}).status_code == 404
    assert post(client, text_msg(ALICE, "help")).status_code == 404  # even correctly signed
    assert client.get("/wa/anything-else").status_code == 404
    assert meta.sent == []


def test_the_kill_switch_is_off_when_the_variable_is_missing(client, monkeypatch):
    monkeypatch.delenv("WA_ENABLED")
    assert post(client, text_msg(ALICE, "help")).status_code == 404


# ---- allow-list, duplicates, statuses, limits ------------------------------------------------------------------------------

def test_a_sender_off_the_allow_list_gets_no_reply_and_no_gemini_call(client, meta):
    called = []
    webhook.set_channel(make_channel(meta, identify=good_identify(called), plan_runner=good_planner(calls=called)))
    assert post(client, text_msg("919000000000", "Egg curry")).status_code == 200  # still 200: Meta must not retry
    wait()
    assert meta.sent == [] and called == []


def test_the_same_message_delivered_twice_is_handled_once(client, meta):
    payload = text_msg(ALICE, "help", id="wamid.SAME")
    post(client, payload)
    post(client, payload)
    wait()
    assert len(meta.sent) == 1


def test_a_status_update_is_ignored(client, meta):
    assert post(client, status_msg()).status_code == 200
    wait()
    assert meta.sent == []


def test_a_sender_over_the_message_rate_limit_gets_no_reply(client, meta, monkeypatch):
    monkeypatch.setenv("WA_MESSAGES_PER_MINUTE", "3")
    for _ in range(5):
        post(client, text_msg(ALICE, "help"))
        wait()
    assert len(meta.sent) == 3  # the 4th and 5th were dropped without a word


def test_the_ack_does_not_wait_for_the_scan(client, meta):
    def slow(paths, dish="", on_pass1=None, **kw):
        time.sleep(0.6)
        return good_identify()(paths, dish, on_pass1)

    webhook.set_channel(make_channel(meta, identify=slow, plan_runner=good_planner()))
    meta.add_media("m1", JPEG)
    post(client, image_msg(ALICE, "m1"))
    wait()
    scan = meta.option_ids(-1)[0]
    from tests.wa_fakes import button_msg
    t0 = time.monotonic()
    r = post(client, button_msg(ALICE, scan))
    elapsed = time.monotonic() - t0
    assert r.status_code == 200 and elapsed < 0.4  # the scan takes 0.6 s; the answer to Meta did not wait for it
    wait()
    assert meta.kinds()[-1] == "list"


def test_the_route_is_server_to_server_so_no_web_login_or_origin_is_needed(client, meta):
    raw, headers = signed(text_msg(ALICE, "help"))
    assert set(headers) == {"Content-Type", "X-Hub-Signature-256"}  # no Authorization header, no Origin, no cookie
    assert client.post("/wa/webhook", content=raw, headers=headers).status_code == 200


def test_allowed_users_accepts_digits_with_country_code_a_leading_plus_and_spaces(monkeypatch):
    from fridge_to_fork.wa import config

    monkeypatch.setenv("WA_ALLOWED_USERS", "919876543210, +91 98765 43211 ,+91-98765-43212,US.abc123")
    assert config.allowed_users() == {"919876543210", "919876543211", "919876543212", "US.abc123"}
    monkeypatch.setenv("WA_ALLOWED_USERS", "")
    assert config.allowed_users() == frozenset()
