"""
A reply that arrives but says nothing usable is a failed attempt, not "your fridge is empty" and not a recipe with
"Nothing. You have everything." Found by the code review. Gemini is mocked: zero network/quota cost.
"""

import json
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from fridge_to_fork import step1_fridge_vision as vision
from fridge_to_fork import step2_meal_planner as planner


def vision_reply(text: str):
    client = MagicMock()
    client.models.generate_content.return_value = SimpleNamespace(text=text)
    return vision._call_gemini_vision(b"img", "prompt", client, "gemini-2.5-flash")


@pytest.mark.parametrize("reply", [
    '{"items": [{"name": "milk", "confidence": 90}]}', '{"error": "x"}', '"I cannot see the image"', "null",
    '[{"item": "milk", "confidence": 90}]', '[{"name": "milk", "confidence": 0.95}]', '["milk"]',
    '[{"name": null, "confidence": 90}]', '[{"name": "milk", "confidence": "90"}]',
])
def test_a_vision_reply_with_nothing_usable_is_a_failed_attempt(reply):
    with pytest.raises(ValueError):
        vision_reply(reply)


def test_an_empty_list_is_still_an_empty_fridge_and_bad_rows_are_dropped():
    assert vision_reply("[]") == []
    good = {"name": "milk", "confidence": 90}
    assert vision_reply(json.dumps([good, "junk", {"confidence": 50}])) == [good]


RECIPE = {"name": "Poha", "recipe_ingredients": [{"name": "poha", "quantity": "200g"}]}


@pytest.mark.parametrize("payload", [
    {}, {"suggestions": []}, {"suggestions": [{"name": "Poha"}]}, {"suggestions": [{"name": "Poha", "recipe_ingredients": []}]},
    {"suggestions": [{"name": "Poha", "recipe_ingredients": [{"quantity": "1"}]}]},
])
def test_a_plan_with_no_recipe_in_it_is_a_failed_attempt(payload):
    with pytest.raises(ValueError):
        planner._parse_meal_plan_payload(json.dumps(payload))


def test_suggestions_without_a_recipe_are_left_out_of_a_good_plan():
    plan = planner._parse_meal_plan_payload(json.dumps({"recommended_meal": "Empty", "suggestions": [{"name": "Empty"}, RECIPE]}))
    assert [s.name for s in plan.suggestions] == ["Poha"]
    assert plan.recommended_meal.name == "Poha"
