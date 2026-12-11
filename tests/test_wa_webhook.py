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


# ---- the allow-list matches any identifier in the payload ------------------------------------------------------------------

PHONE, OTHER_PHONE, MY_BSUID, OTHER_BSUID = "919811100001", "919811100002", "IN.abc123", "IN.zzz999"


def _allowed_after(client, meta, monkeypatch, allow, payload):
    monkeypatch.setenv("WA_ALLOWED_USERS", allow)
    assert post(client, payload).status_code == 200
    wait()
    return len(meta.sent) > 0  # a reply went out: the sender was accepted


from tests.wa_fakes import both_ids_text_msg, bsuid_text_msg  # noqa: E402


def test_phone_only_payload_matches_a_phone_entry(client, meta, monkeypatch):
    assert _allowed_after(client, meta, monkeypatch, "+91 98111 00001", text_msg(PHONE, "help"))


def test_bsuid_only_payload_matches_a_bsuid_entry(client, meta, monkeypatch):
    assert _allowed_after(client, meta, monkeypatch, MY_BSUID, bsuid_text_msg(MY_BSUID, "help"))


def test_payload_with_both_ids_matches_when_the_list_has_the_phone(client, meta, monkeypatch):
    assert _allowed_after(client, meta, monkeypatch, PHONE, both_ids_text_msg(PHONE, MY_BSUID))


def test_payload_with_both_ids_matches_when_the_list_has_the_bsuid(client, meta, monkeypatch):
    assert _allowed_after(client, meta, monkeypatch, MY_BSUID, both_ids_text_msg(PHONE, MY_BSUID))


def test_payload_matching_neither_id_is_ignored(client, meta, monkeypatch):
    assert not _allowed_after(client, meta, monkeypatch, f"{OTHER_PHONE},{OTHER_BSUID}", both_ids_text_msg(PHONE, MY_BSUID))


def test_rejected_sender_log_has_only_a_hash_and_kinds_by_default_and_raw_ids_only_with_the_flag(client, meta, monkeypatch, capsys):
    monkeypatch.setenv("WA_ALLOWED_USERS", OTHER_PHONE)
    post(client, both_ids_text_msg(PHONE, MY_BSUID, "secret words"))
    wait()
    out = capsys.readouterr().out
    assert "ids=bsuid, phone" in out or "ids=phone, bsuid" in out
    assert PHONE not in out and MY_BSUID not in out and "secret words" not in out
    monkeypatch.setenv("WA_LOG_REJECTED_SENDER_IDS", "1")
    post(client, both_ids_text_msg(PHONE, MY_BSUID, "secret words"))
    wait()
    out = capsys.readouterr().out
    assert PHONE in out and MY_BSUID in out and "secret words" not in out


# ---- replies go to the phone when there is one ------------------------------------------------------------------------------

def _first_sent(meta):
    return next(m for m in meta.sent if "status" not in m)


def test_phone_present_means_the_reply_goes_in_to(client, meta):
    post(client, text_msg(ALICE, "help"))
    wait()
    m = _first_sent(meta)
    assert m["to"] == ALICE and "recipient" not in m


def test_bsuid_only_means_the_reply_goes_in_recipient(client, meta):
    from tests.wa_fakes import BSUID
    post(client, bsuid_text_msg(BSUID, "help"))
    wait()
    m = _first_sent(meta)
    assert m["recipient"] == BSUID and "to" not in m


def test_both_ids_present_means_to_wins_and_the_conversation_key_is_still_the_bsuid(client, meta):
    from tests.wa_fakes import BSUID
    post(client, both_ids_text_msg(ALICE, BSUID, "help"))
    wait()
    m = _first_sent(meta)
    assert m["to"] == ALICE and "recipient" not in m
    assert webhook.get_channel().store.peek(BSUID) is not None and webhook.get_channel().store.peek(ALICE) is None


def test_every_graph_send_logs_kind_and_via_and_a_failure_logs_meta_error_without_the_body_numbers_or_token(client, meta, capsys):
    from tests.wa_fakes import BSUID
    post(client, both_ids_text_msg(ALICE, BSUID, "help"))
    wait()
    ok = capsys.readouterr().out
    assert "[WA] graph ok kind=text via=to status=200" in ok
    meta.fail_sends.append(400)
    meta.fail_message = f"(#131030) Recipient phone number {ALICE} not in allowed list"
    post(client, text_msg(ALICE, "help"))
    wait()
    out = capsys.readouterr().out
    assert "[WA] graph send failed kind=text via=to status=400 code=131000 message=(#131030) Recipient phone number <digits> not in allowed list" in out
    assert ALICE not in out and "fake-token" not in out and "I'm Fridge to Fork" not in out
