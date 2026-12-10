"""
An outage must look like an outage. 2026-12-08: every Gemini call failed and the app said "0 items detected", then showed a
canned recipe with "Order Food / Nothing, you have everything". Gemini is mocked throughout: zero network/quota cost.
"""

import io
import itertools
import json
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient
from PIL import Image

import app as a
from fridge_to_fork import gemini_resilience as res
from fridge_to_fork import step1_fridge_vision as vision
from fridge_to_fork import step2_meal_planner as planner
from fridge_to_fork.models import FridgeContents, Ingredient
from tests.login import TINY_JPEG, signed_in

LOCATION_ERR = RuntimeError("400 FAILED_PRECONDITION. User location is not supported for the API use.")
QUOTA_ERR = RuntimeError("429 RESOURCE_EXHAUSTED")
SCAN_FAILED = "The scan didn't complete. This is not your photo. Please try again in a few minutes."
PLAN_FAILED = "We couldn't plan a dish just now. Please try again in a few minutes."
PHOTO = [("fridge_photo_0", ("f.jpg", TINY_JPEG, "image/jpeg"))]
client = signed_in(TestClient(a.app))
UNREADABLE = "We couldn't read that photo, try another"
REAL_PREPROCESS = vision._preprocess_for_gemini


@pytest.fixture(autouse=True)
def clean_state():
    res.reset_for_tests()
    vision._scan_counter = itertools.count()
    with patch.object(vision, "_preprocess_for_gemini", side_effect=lambda raw: raw):
        yield
    res.reset_for_tests()


def fake_clients(error):
    clients = []
    for i in range(1, 6):
        c = MagicMock()
        c.models.generate_content.side_effect = error
        c.models.generate_content_stream.side_effect = error
        clients.append((f"key{i}", c))
    return clients


def requests_made(clients):
    return sum(c.models.generate_content.call_count + c.models.generate_content_stream.call_count for _, c in clients)


def identify(replies, photos=1):
    """identify_ingredients with each Gemini request answered from `replies`: an item list, or an exception to raise."""
    outcomes = iter(replies)

    def fake(*_):
        out = next(outcomes)
        if isinstance(out, Exception):
            raise out
        return out

    with patch.object(vision, "_call_gemini_vision", side_effect=fake):
        return vision.identify_ingredients([b"photo"] * photos, client=MagicMock())


def events(response):
    return [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]


# ---- vision ------------------------------------------------------------------------------------------------------------

def test_vision_signals_failure_when_no_attempt_succeeds():
    with patch.object(vision, "_call_gemini_vision", side_effect=QUOTA_ERR):
        with pytest.raises(res.GeminiCallFailed) as failed:
            vision.identify_ingredients([b"photo"], client=MagicMock())
    assert failed.value.kind == res.QUOTA


def test_a_successful_call_with_no_items_is_an_empty_fridge_not_a_failure():
    assert identify([[], []]).ingredients == []


def test_a_failed_second_pass_keeps_what_the_first_found():
    clients_fail = [QUOTA_ERR] * len(vision.VISION_MODEL_FALLBACK_CHAIN)
    found = identify([[{"name": "paneer", "confidence": 90}], *clients_fail])
    assert [i.name for i in found.ingredients] == ["paneer"]


ALL_MODELS_FAIL = [QUOTA_ERR] * len(vision.VISION_MODEL_FALLBACK_CHAIN)  # one pass, every model refused
PANEER = {"name": "paneer", "confidence": 90}


@pytest.mark.parametrize("replies,photos", [
    ([[], *ALL_MODELS_FAIL], 1),            # second pass failed, first found nothing
    ([*ALL_MODELS_FAIL, []], 1),            # first pass failed, second found nothing
    ([[], [], *ALL_MODELS_FAIL, []], 2),    # one pass of the second photo failed
    ([[{"name": "paneer", "confidence": 10}], *ALL_MODELS_FAIL], 1),  # all that was found gets filtered out
])
def test_a_failed_pass_with_nothing_found_elsewhere_is_a_failed_scan_not_an_empty_fridge(replies, photos):
    with pytest.raises(res.GeminiCallFailed):
        identify(replies, photos)


def test_a_failed_photo_keeps_what_the_other_photo_found():
    found = identify([*ALL_MODELS_FAIL, *ALL_MODELS_FAIL, [PANEER], []], photos=2)
    assert [i.name for i in found.ingredients] == ["paneer"]


def scan_photos(photos, replies):
    """identify_ingredients on real image preparation, so an unopenable photo fails the way it does in production."""
    outcomes = iter(replies)
    with patch.object(vision, "_preprocess_for_gemini", side_effect=REAL_PREPROCESS),          patch.object(vision, "_call_gemini_vision", side_effect=lambda *_: next(outcomes)):
        return vision.identify_ingredients(photos, client=MagicMock())


def a_real_photo():
    buffer = io.BytesIO()
    Image.new("RGB", (8, 8), "white").save(buffer, format="JPEG")
    return buffer.getvalue()


@pytest.mark.parametrize("photos,replies", [([b"not a photo"], []), ([b"not a photo", a_real_photo()], [[], []])])
def test_an_unreadable_photo_with_nothing_found_says_so_instead_of_zero_items(photos, replies):
    with pytest.raises(vision.UnreadablePhoto):
        scan_photos(photos, replies)


def test_an_unreadable_photo_beside_a_good_one_keeps_the_good_ones_items():
    found = scan_photos([b"not a photo", a_real_photo()], [[PANEER], []])
    assert [i.name for i in found.ingredients] == ["paneer"]


def test_the_endpoints_say_the_photo_could_not_be_read():
    with patch.object(vision, "_preprocess_for_gemini", side_effect=REAL_PREPROCESS),          patch.object(vision, "_build_vision_clients", return_value=fake_clients(QUOTA_ERR)):
        sent = events(client.post("/api/scan", files=PHOTO, data={"servings": "2"}))
        response = client.post("/api/scan/vision-only", files={"file": ("f.jpg", TINY_JPEG, "image/jpeg")})
    assert [e["type"] for e in sent] == ["progress", "error"]
    assert (sent[-1]["kind"], sent[-1]["message"]) == ("photo_unreadable", UNREADABLE)
    assert (response.status_code, response.json()["detail"]) == (422, UNREADABLE)


def test_no_configured_key_is_a_failure_not_a_made_up_fridge():
    with patch.object(vision, "_build_vision_clients", return_value=[]):
        with pytest.raises(res.GeminiCallFailed):
            vision.identify_ingredients([b"photo"])


# ---- planner and add-ons -----------------------------------------------------------------------------------------------

def test_planner_signals_failure_instead_of_a_canned_plan():
    with patch.object(planner, "_build_text_clients", return_value=fake_clients(LOCATION_ERR)):
        with pytest.raises(res.GeminiCallFailed) as failed:
            planner.plan_meals(FridgeContents(ingredients=[Ingredient(name="bread", confidence=0.9)]))
    assert failed.value.kind == res.LOCATION


# ---- the endpoints -----------------------------------------------------------------------------------------------------

def test_scan_during_a_location_outage_ends_with_scan_failed_after_two_requests():
    clients = fake_clients(LOCATION_ERR)
    with patch.object(vision, "_build_vision_clients", return_value=clients), \
         patch.object(planner, "_build_text_clients", return_value=clients):
        sent = events(client.post("/api/scan", files=PHOTO, data={"servings": "2"}))
    assert [e["type"] for e in sent] == ["progress", "error"]  # no step1, so no "0 items" and no ticked "Fridge scanned"
    assert (sent[-1]["kind"], sent[-1]["message"]) == ("scan_failed", SCAN_FAILED)
    assert requests_made(clients) == 2


@pytest.mark.parametrize("files,data", [(PHOTO, {}), (None, {"mode": "recipe", "target_dish": "Poha"})])
def test_a_failed_plan_ends_with_an_error_and_no_recipe(files, data):
    seen = FridgeContents(ingredients=[Ingredient(name="bread", confidence=0.9)])
    with patch.object(a, "identify_ingredients", lambda *_, **__: seen), \
         patch.object(planner, "_build_text_clients", return_value=fake_clients(QUOTA_ERR)):
        sent = events(client.post("/api/scan", files=files, data=data))
    types = [e["type"] for e in sent]
    assert "step1" in types
    assert not {"step2", "awaiting_user_choice", "top_up", "complete"} & set(types)
    assert (sent[-1]["type"], sent[-1]["kind"], sent[-1]["message"]) == ("error", "plan_failed", PLAN_FAILED)


def test_replan_of_a_typed_dish_during_an_outage_is_503():
    with patch.object(planner, "_build_text_clients", return_value=fake_clients(QUOTA_ERR)):
        response = client.post("/api/replan", json={"dish_name": "Poha"})
    assert (response.status_code, response.json()["detail"]) == (503, PLAN_FAILED)


def test_vision_only_during_an_outage_is_503_not_an_empty_fridge():
    with patch.object(vision, "_build_vision_clients", return_value=fake_clients(QUOTA_ERR)):
        response = client.post("/api/scan/vision-only", files={"file": ("f.jpg", TINY_JPEG, "image/jpeg")})
    assert (response.status_code, response.json()["detail"]) == (503, SCAN_FAILED)


def test_failing_add_ons_never_block_a_real_plan():
    plan_text = json.dumps({"decision": "cook", "recommended_meal": "Omelette", "reasoning": "r",
                            "suggestions": [{"name": "Omelette", "recipe_ingredients": [{"name": "egg"}], "cooking_steps": []}]})
    text_client = MagicMock()
    text_client.models.generate_content_stream.side_effect = lambda **_: iter([SimpleNamespace(text=plan_text)])
    text_client.models.generate_content.side_effect = QUOTA_ERR
    with patch.object(planner, "_build_text_clients", return_value=[("key1", text_client)]):
        sent = events(client.post("/api/scan", data={"mode": "recipe", "target_dish": "Omelette"}))
    types = [e["type"] for e in sent]
    assert "step2" in types and types[-1] == "complete" and "top_up" not in types
