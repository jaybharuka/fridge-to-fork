"""
Style rules appended to every prompt sent to Gemini (vision, meal planning, top-up suggestions).

The app's voice does not use em dashes, and generated copy that has them reads as machine-written. The prompts used to
contain em dashes themselves (which the model imitates) and said nothing against them. Now the prompt text is free of
them and ends with an explicit instruction.
"""

from __future__ import annotations

import functools
import re
from dataclasses import dataclass
from typing import Callable, Iterable

EM_DASH = chr(0x2014)  # built here so this source file itself contains no em dash character

NO_EM_DASH_RULE = (
    f"STYLE RULE: Never use em dashes ({EM_DASH}) anywhere in your response. "
    "Use commas, periods, or a plain hyphen with spaces instead."
)


def append_rule(prompt: str) -> str:
    """The prompt with the style rule on its own final paragraph. Idempotent."""
    if NO_EM_DASH_RULE in prompt:
        return prompt
    return f"{prompt.rstrip()}\n\n{NO_EM_DASH_RULE}\n"


def styled(build_prompt: Callable[..., str]) -> Callable[..., str]:
    """Decorator for the prompt-building functions: whatever they return gets the rule appended."""

    @functools.wraps(build_prompt)
    def wrapper(*args, **kwargs) -> str:
        return append_rule(build_prompt(*args, **kwargs))

    return wrapper


# ---- dietary preferences (optional, chosen on the landing page) ---------------------------------------------------
# Only these values ever reach a prompt: whatever else a client sends is dropped, so the fields cannot carry text.

DIET_RULES = {
    "veg": "all suggested dishes and top-up items must be vegetarian (no meat, poultry, fish, seafood or eggs).",
    "jain": "all suggested dishes and top-up items must be Jain: vegetarian, no eggs, and no onion or garlic in any form (including pastes and powders).",
    "eggless": "No eggs in any dish or top-up item, including products that contain egg such as mayonnaise.",
}
SPICE_LEVELS = ("mild", "medium", "hot")

_MEAT = r"chicken|mutton|lamb|pork|beef|meat|fish|prawns?|seafood"
_EGG = r"eggs?|omelettes?|mayonnaise"
_BANNED = {"veg": rf"{_MEAT}|{_EGG}", "jain": rf"{_MEAT}|{_EGG}|onions?|garlic", "eggless": _EGG}


@dataclass(frozen=True)
class Preferences:
    diet: tuple[str, ...] = ()
    spice: str | None = None

    def __bool__(self) -> bool:
        return bool(self.diet or self.spice)

    @property
    def rule(self) -> str:
        """The paragraph added to a prompt, or "" when nothing was chosen."""
        lines = [DIET_RULES[d] for d in self.diet]
        if self.spice:
            lines.append(f"Spice level: {self.spice}. Adjust chillies and spices, and say so in the cooking steps.")
        if not lines:
            return ""
        head = "DIETARY PREFERENCES (these override anything above, including the requested dish: if it normally breaks a rule, give a version that follows it and name it accordingly):"
        return "\n".join([head, *(f"- {line}" for line in lines)])


def preferences_from(diet: str | Iterable[str] | None, spice: str | None) -> Preferences:
    """Read client input (a comma-separated form string or a list), keeping only allowlisted values."""
    values = diet.split(",") if isinstance(diet, str) else (diet or [])
    chosen = {str(v).strip().lower() for v in values}
    level = (spice or "").strip().lower()
    return Preferences(tuple(d for d in DIET_RULES if d in chosen), level if level in SPICE_LEVELS else None)


def breaks(preferences: Preferences | None, text: str) -> bool:
    """True if `text` names something the diet excludes. Used for the hardcoded offline fallback, which no prompt reaches."""
    if not preferences or not preferences.diet:
        return False
    pattern = "|".join(_BANNED[d] for d in preferences.diet)
    return re.search(rf"\b(?:{pattern})\b", text, re.I) is not None
