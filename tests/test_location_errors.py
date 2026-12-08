"""
"User location is not supported" is Google refusing the place the SERVER calls from, so no key or model fixes it.
2026-12-08: one failing scan sent about 114 requests, because the error was treated like a bad reply and retried.
Pure unit tests: Gemini is mocked, zero network/quota cost.
"""

import itertools
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from fridge_to_fork import gemini_resilience as res
from fridge_to_fork import step1_fridge_vision as vision
from fridge_to_fork import step2_meal_planner as planner
from fridge_to_fork.models import Decision, FridgeContents, Ingredient, MealSuggestion

LOCATION_ERR = RuntimeError(
    "400 FAILED_PRECONDITION. {'error': {'code': 400, 'message': 'User location is not supported for the API use.', "
    "'status': 'FAILED_PRECONDITION'}}"
)
FRIDGE = FridgeContents(ingredients=[Ingredient(name="tomato", confidence=0.9)])
M1 = vision.VISION_MODEL_FALLBACK_CHAIN[0]
OK = [{"name": "tomato", "confidence": 90}]


@pytest.fixture(autouse=True)
def clean_state():
    res.reset_for_tests()
    vision._scan_counter = itertools.count()
    yield
    res.reset_for_tests()


def fake_clients(n=5, error=LOCATION_ERR):
    clients = []
    for i in range(1, n + 1):
        client = MagicMock()
        client.models.generate_content.side_effect = error
        client.models.generate_content_stream.side_effect = error
        clients.append((f"key{i}", client))
    return clients


def requests_made(clients):
    return sum(c.models.generate_content.call_count + c.models.generate_content_stream.call_count for _, c in clients)


def test_location_error_is_its_own_kind_and_is_not_retried_in_place():
    assert res.failure_kind(LOCATION_ERR) == res.LOCATION
    assert not res.is_retryable_in_place(LOCATION_ERR)


def test_vision_stops_after_two_keys():
    clients = fake_clients()
    with patch.object(vision, "_call_gemini_vision", side_effect=LOCATION_ERR) as call:
        with pytest.raises(res.GeminiCallFailed) as failed:
            vision._call_gemini_vision_with_fallback(clients, b"i", "p")
    assert failed.value.kind == res.LOCATION
    assert call.call_count == 2
    assert call.call_args_list[0].args[2] is not call.call_args_list[1].args[2]  # two different keys


def test_planner_stream_stops_after_two_keys():
    clients = fake_clients()
    with patch.object(planner, "_build_text_clients", return_value=clients):
        with pytest.raises(res.GeminiCallFailed):
            list(planner.plan_meals_stream(FRIDGE))
    assert requests_made(clients) == 2


def test_top_up_stops_after_two_keys():
    clients = fake_clients()
    with patch.object(planner, "_build_text_clients", return_value=clients):
        planner.generate_top_up_suggestions(FRIDGE, MealSuggestion(name="Soup", description="", can_cook_now=True), Decision.COOK)
    assert requests_made(clients) == 2


def test_one_key_succeeding_after_one_location_error_still_works():
    outcomes = iter([LOCATION_ERR, OK])

    def fake(*_):
        out = next(outcomes)
        if isinstance(out, Exception):
            raise out
        return out

    with patch.object(vision, "_call_gemini_vision", side_effect=fake):
        assert vision._call_gemini_vision_with_fallback(fake_clients(), b"i", "p") == OK


def test_other_kinds_still_walk_every_key():
    with patch.object(vision, "_call_gemini_vision", side_effect=RuntimeError("429 RESOURCE_EXHAUSTED")) as call:
        with pytest.raises(res.GeminiCallFailed):
            vision._call_gemini_vision_with_fallback(fake_clients(), b"i", "p")
    assert call.call_count == 5 * len(vision.VISION_MODEL_FALLBACK_CHAIN)


def test_the_count_is_per_call_not_remembered_across_calls():
    with patch.object(vision, "_call_gemini_vision", side_effect=LOCATION_ERR) as call:
        for prompt in ("pass1", "pass2"):
            with pytest.raises(res.GeminiCallFailed):
                vision._call_gemini_vision_with_fallback(fake_clients(), b"i", prompt)
    assert call.call_count == 4
