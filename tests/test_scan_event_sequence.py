"""The /api/scan event sequence, recorded against fake Gemini clients BEFORE the pipeline moved into fridge_to_fork/scan_service.py.

Each scenario's full list of SSE events is compared with tests/golden/scan_events.json, so the extraction cannot change what the web
app receives. To re-record on purpose: RECORD_GOLDEN=1 pytest tests/test_scan_event_sequence.py. No network, no Gemini.
"""
import json
import os
import time
from pathlib import Path
from unittest.mock import MagicMock, patch

import httpx
import pytest
from fastapi.testclient import TestClient

import app as a
from fridge_to_fork import gemini_resilience as resilience
from fridge_to_fork.models import Decision, FridgeContents, Ingredient, MealPlan, MealSuggestion, RecipeIngredient
from fridge_to_fork.step1_fridge_vision import UnreadablePhoto
from tests.login import TINY_JPEG, signed_in

GOLDEN = Path(__file__).parent / "golden" / "scan_events.json"
client = signed_in(TestClient(a.app))
PHOTO = {"fridge_photo_0": ("fridge.jpg", TINY_JPEG, "image/jpeg")}
TWO = {"fridge_photo_0": ("a.jpg", TINY_JPEG, "image/jpeg"), "fridge_photo_1": ("b.jpg", TINY_JPEG, "image/jpeg")}
EARLY = [{"name": "tomato", "quantity": "", "confidence": 90}]


def events(response):
    return [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]


def fridge():
    return FridgeContents(ingredients=[Ingredient(name="tomato", confidence=0.9, quantity="3"), Ingredient(name="egg", confidence=0.8)], raw_description="2 ingredient(s) detected in your fridge.")


def vision_ok(_paths, _dish="", on_pass1=None, **_kw):
    if on_pass1:
        on_pass1(EARLY, 1, 1)
    time.sleep(0.05)
    return fridge()


def meal(name="Omelette", **kw):
    return MealSuggestion(name=name, description="Eggs and tomato", cuisine="Indian", can_cook_now=False, missing_ingredients=["onion"], prep_time_minutes=15,
                          recipe_ingredients=[RecipeIngredient(name="egg", quantity="2", estimated_price_inr=0, found_in_fridge=True, is_staple=False, category="dairy"),
                                              RecipeIngredient(name="onion", quantity="1", estimated_price_inr=10, found_in_fridge=False, is_staple=False, category="produce")],
                          cooking_steps=["Beat the eggs.", "Cook."], total_order_price_inr=10, matched_fridge_items=["egg"], **kw)


def planner_ok(_fridge, _dish, _servings, q, preferences=None):
    m, m2 = meal(), meal("Tomato rice")
    q.put(("partial", "Thinking about "))
    q.put(("partial", "eggs"))
    q.put(("result", MealPlan(suggestions=[m, m2], decision=Decision.ORDER_GROCERIES, recommended_meal=m, reasoning="You have eggs.", matched_fridge_items=["egg"])))
    q.put(("done", None))


def planner_error(_f, _d, _s, q, preferences=None):
    q.put(("error", RuntimeError("boom")))
    q.put(("done", None))


def planner_gemini_failed(_f, _d, _s, q, preferences=None):
    q.put(("error", resilience.GeminiCallFailed("rate_limited")))
    q.put(("done", None))


TOP_UPS = [{"name": "Butter", "estimated_price": 55, "category": "dairy"}]


def run(vision=vision_ok, planner=planner_ok, top_up=None, files=PHOTO, data=None, timeout=None):
    top_up = top_up or MagicMock(return_value=TOP_UPS)
    with patch.object(a, "identify_ingredients", vision), patch.object(a, "_run_plan_meals_stream", MagicMock(side_effect=planner)), \
         patch.object(a, "generate_top_up_suggestions", top_up), patch.object(a, "STEP1_TIMEOUT_SECONDS", timeout or a.STEP1_TIMEOUT_SECONDS):
        return events(client.post("/api/scan", files=files, data={"servings": "2", **(data or {})}))


def slow_vision(_paths, _dish="", **_kw):
    time.sleep(0.5)
    return fridge()


def raises(exc):
    def fn(*_a, **_kw):
        raise exc
    return fn


def http_401(*_a, **_kw):
    raise httpx.HTTPStatusError("x", request=httpx.Request("GET", "http://x"), response=httpx.Response(401))


SCENARIOS = {
    "photo_happy_with_first_look": lambda: run(),
    "two_photos_with_dish": lambda: run(files=TWO, data={"target_dish": "Omelette", "diet": "veg", "spice": "mild"}),
    "recipe_mode": lambda: run(data={"mode": "recipe", "target_dish": "Poha"}, files=None),
    "vision_timeout": lambda: run(vision=slow_vision, timeout=0.05),
    "vision_gemini_failed": lambda: run(vision=raises(resilience.GeminiCallFailed("timeout"))),
    "unreadable_photo": lambda: run(vision=raises(UnreadablePhoto("bad"))),
    "vision_unexpected_error": lambda: run(vision=raises(RuntimeError("boom"))),
    "planner_error": lambda: run(planner=planner_error),
    "planner_gemini_failed": lambda: run(planner=planner_gemini_failed),
    "no_top_ups": lambda: run(top_up=MagicMock(return_value=[])),
    "top_up_crash_after_plan": lambda: run(top_up=MagicMock(side_effect=RuntimeError("x"))),
    "top_up_auth_expired": lambda: run(top_up=MagicMock(side_effect=http_401)),
}


@pytest.mark.parametrize("name", list(SCENARIOS))
def test_the_event_sequence_is_unchanged(name):
    got = SCENARIOS[name]()
    if os.environ.get("RECORD_GOLDEN"):
        golden = json.loads(GOLDEN.read_text(encoding="utf-8")) if GOLDEN.exists() else {}
        golden[name] = got
        GOLDEN.write_text(json.dumps(golden, indent=1, sort_keys=True), encoding="utf-8")
        return
    assert got == json.loads(GOLDEN.read_text(encoding="utf-8"))[name]
