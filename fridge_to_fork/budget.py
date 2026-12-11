"""Budget helpers for the Instamart cart review, a port of frontend/lib/budget.ts with the same rules (tests/test_budget.py mirrors
frontend/lib/budget.test.ts case for case). They only read: nothing here changes a cart or takes part in checkout."""

from __future__ import annotations

import re
from typing import Any

_NUMBER = re.compile(r"\d+(\.\d+)?")


def parse_rupees(value: str | None) -> float | None:
    """'₹1,250.50' -> 1250.5; None when there is no number to compare."""
    match = _NUMBER.search((value or "").replace(",", ""))
    return float(match.group(0)) if match else None


def budget_status(total: str | None, budget_input: str) -> dict | None:
    budget, amount = parse_rupees(budget_input), parse_rupees(total)
    if not budget or amount is None:
        return None
    return {"over": amount > budget, "difference": round(abs(amount - budget) * 100) / 100, "budget": budget}


def cheaper_options(cart_items: list[dict], results: list[dict], choices: dict[str, dict]) -> list[dict]:
    """For each item in the cart, the cheapest in-stock option its own search returned, if cheaper than the chosen one.

    cart_items: [{spinId, quantity}]; results: [{ingredient, options: [...]}]; choices: {ingredient: {spinId, quantity}}."""
    in_cart = {i["spinId"]: i["quantity"] for i in cart_items}
    swaps = []
    for result in results:
        chosen = (choices.get(result["ingredient"]) or {}).get("spinId")
        current = next((o for o in result["options"] if o["spinId"] == chosen), None)
        quantity = in_cart.get(current["spinId"]) if current else None
        if current is None or current.get("price") is None or not quantity:
            continue
        best: dict[str, Any] | None = None
        for o in result["options"]:
            usable = o.get("available") and o.get("price") is not None and o["spinId"] not in in_cart \
                and (o.get("maxQuantity") if o.get("maxQuantity") is not None else quantity) >= quantity
            if usable and o["price"] < (best["price"] if best else current["price"]):
                best = o
        if best:
            swaps.append({"ingredient": result["ingredient"], "from": current, "to": best, "quantity": quantity,
                          "saving": round((current["price"] - best["price"]) * quantity * 100) / 100})
    return swaps
