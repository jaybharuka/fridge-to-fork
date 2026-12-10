"""
2026-12-11: one real scan took 70s. Vision pass 2 timed out on three models in a row (~14s each) before the fourth answered,
and the scan finished 3.5s before the 60s vision hard limit; two top-up calls also got a 503 before a third worked.
Every number asserted here comes from a fake clock: the fake Gemini call advances it by the timeout it was given (a timeout)
or by a fixed time (an answer), so nothing sleeps and nothing touches the network.
"""

import itertools
from unittest.mock import MagicMock, patch

import pytest

from fridge_to_fork import gemini_resilience as res
from fridge_to_fork import step1_fridge_vision as vision
from fridge_to_fork import step2_meal_planner as planner
from fridge_to_fork.models import FridgeContents, Ingredient

CHAIN = vision.VISION_MODEL_FALLBACK_CHAIN
SLOW = RuntimeError("504 DEADLINE_EXCEEDED. The request timed out")
BUSY = RuntimeError("503 UNAVAILABLE. This model is currently experiencing high demand")
LOCATION = RuntimeError("400 FAILED_PRECONDITION. User location is not supported for the API use.")
OK = [{"name": "tomato", "confidence": 90}]
STOCK_ITEM = [{"name": "cucumber", "confidence": 80}]
ANSWER_SECONDS = 3.0


@pytest.fixture(autouse=True)
def clock():
    res.reset_for_tests()
    vision._scan_counter = itertools.count()
    now = [1000.0]
    with patch.object(res, "_now", lambda: now[0]), patch.object(vision, "_preprocess_for_gemini", side_effect=lambda raw: raw):
        yield now
    res.reset_for_tests()


def fake_gemini(clock, script):
    """script: model -> exception (it burns the timeout it was handed) or reply. Returns (calls, fake)."""
    calls = []

    def fake(image_bytes, prompt, client, model):
        timeout = res.current_timeout(res.VISION_TIMEOUT_SECONDS)
        calls.append((model, client, timeout))
        out = script.get(model, RuntimeError("429 RESOURCE_EXHAUSTED"))
        if out is SLOW:
            clock[0] += timeout
            raise out
        clock[0] += 0.5 if isinstance(out, Exception) else ANSWER_SECONDS
        if isinstance(out, Exception):
            raise out
        return out

    return calls, fake


def one_pass(clock, script, clients=(("key1", "A"),)):
    calls, fake = fake_gemini(clock, script)
    start = clock[0]
    with patch.object(vision, "_call_gemini_vision", side_effect=fake):
        result = vision._call_gemini_vision_with_fallback(list(clients), b"i", "p")
    return result, calls, clock[0] - start


def old_rules(monkeypatch):
    """The timing rules before 2026-12: every attempt gets the full timeout and nothing caps the pass."""
    monkeypatch.setattr(res, "RETRY_TIMEOUT_SECONDS", res.VISION_TIMEOUT_SECONDS)
    monkeypatch.setattr(res, "VISION_PASS_BUDGET_SECONDS", 10_000.0)


def test_three_timeouts_then_an_answer_stays_inside_the_pass_budget(clock):
    script = {CHAIN[0]: SLOW, CHAIN[1]: SLOW, CHAIN[2]: SLOW, CHAIN[3]: OK}
    result, calls, elapsed = one_pass(clock, script)
    assert result == OK
    assert [c[0] for c in calls] == CHAIN[:4]
    assert [c[2] for c in calls] == [15.0, 7.0, 7.0, 7.0]  # full timeout once, then the short retry timeout
    assert elapsed == 15 + 7 + 7 + ANSWER_SECONDS == 32.0
    assert elapsed <= res.VISION_PASS_BUDGET_SECONDS


def test_the_same_incident_under_the_old_rules_took_longer(clock, monkeypatch):
    old_rules(monkeypatch)
    script = {CHAIN[0]: SLOW, CHAIN[1]: SLOW, CHAIN[2]: SLOW, CHAIN[3]: OK}
    _, calls, elapsed = one_pass(clock, script)
    assert len(calls) == 4 and elapsed == 15 * 3 + ANSWER_SECONDS == 48.0


def test_every_model_slow_stops_at_the_pass_budget_not_after_five_full_timeouts(clock, monkeypatch):
    script = {m: SLOW for m in CHAIN}
    with pytest.raises(res.GeminiCallFailed) as err:
        one_pass(clock, script)
    assert err.value.kind == res.TIMEOUT
    # the pass ended without reading the clock past its budget: remaining time was below the minimum attempt
    clock_after = clock[0] - 1000.0
    assert clock_after <= res.VISION_PASS_BUDGET_SECONDS
    old_rules(monkeypatch)
    clock[0] = 1000.0
    res.reset_for_tests()
    with pytest.raises(res.GeminiCallFailed):
        one_pass(clock, script)
    assert clock[0] - 1000.0 == 15 * len(CHAIN) == 75.0  # what a fully slow pass used to cost: past the 60s hard limit


def test_a_503_does_not_rotate_keys(clock):
    script = {CHAIN[0]: BUSY, CHAIN[1]: OK}
    result, calls, _ = one_pass(clock, script, clients=(("key1", "A"), ("key2", "B"), ("key3", "C")))
    assert result == OK
    assert [(m, c) for m, c, _ in calls] == [(CHAIN[0], "A"), (CHAIN[1], "A")]


def test_a_quota_error_still_rotates_keys(clock):
    calls, fake = fake_gemini(clock, {})
    with patch.object(vision, "_call_gemini_vision", side_effect=fake), pytest.raises(res.GeminiCallFailed):
        vision._call_gemini_vision_with_fallback([("key1", "A"), ("key2", "B")], b"i", "p")
    assert [(m, c) for m, c, _ in calls[:2]] == [(CHAIN[0], "A"), (CHAIN[0], "B")]


def test_the_location_error_still_stops_after_two_keys(clock):
    script = {m: LOCATION for m in CHAIN}
    calls, fake = fake_gemini(clock, script)
    with patch.object(vision, "_call_gemini_vision", side_effect=fake), pytest.raises(res.GeminiCallFailed) as err:
        vision._call_gemini_vision_with_fallback([(f"key{i}", str(i)) for i in range(1, 6)], b"i", "p")
    assert err.value.kind == res.LOCATION
    assert len(calls) == 2


def test_the_scan_deadline_keeps_two_slow_passes_under_the_hard_limit(clock):
    """Pass 1 and pass 2 both hit slow models: the whole scan still ends before 55s, well inside the 60s limit."""
    script = {CHAIN[0]: SLOW, CHAIN[1]: SLOW, CHAIN[2]: SLOW, CHAIN[3]: SLOW, CHAIN[4]: SLOW}
    calls, fake = fake_gemini(clock, script)
    with patch.object(vision, "_call_gemini_vision", side_effect=fake), pytest.raises(res.GeminiCallFailed):
        vision.identify_ingredients([b"photo"], client=MagicMock())
    assert clock[0] - 1000.0 <= res.VISION_SCAN_BUDGET_SECONDS < 60.0


def test_a_good_first_pass_keeps_its_items_when_the_second_pass_is_all_timeouts(clock):
    state = {"n": 0}

    def fake(image_bytes, prompt, client, model):
        state["n"] += 1
        if state["n"] == 1:
            clock[0] += ANSWER_SECONDS
            return OK
        timeout = res.current_timeout(res.VISION_TIMEOUT_SECONDS)
        clock[0] += timeout
        raise SLOW

    with patch.object(vision, "_call_gemini_vision", side_effect=fake):
        fridge = vision.identify_ingredients([b"photo"], client=MagicMock())
    assert [i.name for i in fridge.ingredients] == ["tomato"]
    assert clock[0] - 1000.0 <= res.VISION_SCAN_BUDGET_SECONDS


# ---- plan and top-up -------------------------------------------------------------------------------------------------------

FRIDGE = FridgeContents(ingredients=[Ingredient(name="egg", confidence=0.9)])


def test_top_up_two_503s_then_an_answer_uses_one_request_per_model(clock):
    meal = MagicMock(name="meal")
    meal.name = "Omelette"
    meal.missing_ingredients = []
    reply = MagicMock()
    reply.text = '[{"name": "mint chutney", "reason": "fresh", "estimated_price_inr": 40, "source": "instamart"}]'
    used = []

    def make_client():
        c = MagicMock()

        def generate(model, contents, config):
            used.append((model, config.http_options.timeout))
            clock[0] += 0.5
            if len(used) < 3:
                raise BUSY
            return reply

        c.models.generate_content.side_effect = generate
        return c

    clients = [("key1", make_client()), ("key2", make_client())]
    from fridge_to_fork.models import Decision
    with patch.object(planner, "_build_text_clients", return_value=clients):
        out = planner.generate_top_up_suggestions(FRIDGE, meal, Decision.COOK)
    assert [s["name"] for s in out] == ["mint chutney"]
    assert len(used) == 3
    assert len({m for m, _ in used}) == 3  # three different models, never the same one on a second key
    assert clients[1][1].models.generate_content.call_count == 0  # key2 was not touched


def test_budget_math():
    now = [0.0]
    with patch.object(res, "_now", lambda: now[0]):
        b = res.CallBudget(15.0, 36.0)
        assert b.next_timeout() == 15.0
        b.note_failure(SLOW)
        now[0] = 15.0
        assert b.next_timeout() == 7.0
        now[0] = 31.0
        assert b.next_timeout() == 5.0  # clipped to what is left
        now[0] = 34.0
        assert b.next_timeout() is None  # under the 3s minimum
