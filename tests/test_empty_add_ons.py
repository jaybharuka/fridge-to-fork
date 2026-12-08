"""
A reply with no add-ons is an answer. It was treated like a failure, so every other key and model was asked the same
thing: about 30 extra requests for one scan. Gemini is mocked: zero network/quota cost.
"""

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from fridge_to_fork import gemini_resilience as res
from fridge_to_fork import step2_meal_planner as planner
from fridge_to_fork.models import Decision, FridgeContents, MealSuggestion

MEAL = MealSuggestion(name="Soup", description="", can_cook_now=False, missing_ingredients=["fresh cream"])
CREAM = '[{"name": "Fresh Cream", "source": "instamart", "estimated_price": 60}]'
CORIANDER = '[{"name": "Coriander", "source": "instamart", "estimated_price": 20}]'


@pytest.fixture(autouse=True)
def clean_state():
    res.reset_for_tests()
    yield
    res.reset_for_tests()


def run(replies):
    """generate_top_up_suggestions over 3 keys, answering from `replies` in order; the last one repeats."""
    calls = []

    def generate_content(**_):
        reply = replies[min(len(calls), len(replies) - 1)]
        calls.append(reply)
        if isinstance(reply, Exception):
            raise reply
        return SimpleNamespace(text=reply)

    client = MagicMock()
    client.models.generate_content.side_effect = generate_content
    with patch.object(planner, "_build_text_clients", return_value=[(f"key{i}", client) for i in (1, 2, 3)]):
        result = planner.generate_top_up_suggestions(FridgeContents(ingredients=[]), MEAL, Decision.COOK)
    return [s["name"] for s in result], len(calls)


@pytest.mark.parametrize("reply", ["[]", "```json\n[]\n```", CREAM], ids=["empty", "fenced-empty", "all-already-missing"])
def test_a_successful_reply_with_nothing_to_add_is_final(reply):
    assert run([reply]) == ([], 1)


@pytest.mark.parametrize("failure", [
    RuntimeError("429 RESOURCE_EXHAUSTED"), "not json", "", None, '{"error": "x"}', '[{"title": "wrong shape"}]',
], ids=["quota", "bad-json", "blank", "no-text", "not-a-list", "wrong-shape"])
def test_a_real_failure_still_moves_to_the_next_key(failure):
    assert run([failure, CORIANDER]) == (["Coriander"], 2)
