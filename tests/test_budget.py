"""Mirrors frontend/lib/budget.test.ts case for case, so the chat and the web app apply the same budget rules."""
from fridge_to_fork.budget import budget_status, cheaper_options, parse_rupees


def option(spin, price, **extra):
    return {"spinId": spin, "skuId": f"sku-{spin}", "name": spin, "size": "200 g", "price": price, "available": True, "maxQuantity": None, **extra}


PANEER = {"ingredient": "paneer", "options": [option("dear", 120), option("mid", 95), option("cheap", 80), option("gone", 20, available=False), option("unpriced", None)]}
CHOSEN = {"paneer": {"spinId": "dear", "quantity": 2}}


def in_cart(spin, quantity=1):
    return {"spinId": spin, "quantity": quantity}


def test_reads_swiggy_money_strings():
    assert parse_rupees("₹1,250.50") == 1250.5 and parse_rupees("Rs. 300") == 300 and parse_rupees("312") == 312
    assert parse_rupees("") is None and parse_rupees(None) is None and parse_rupees("free") is None


def test_says_nothing_without_a_budget_or_a_readable_total():
    assert budget_status("₹312", "") is None and budget_status("₹312", "0") is None and budget_status(None, "300") is None


def test_reports_under_budget_including_exactly_on_it():
    assert budget_status("₹260", "300") == {"over": False, "difference": 40, "budget": 300}
    assert budget_status("₹300", "300") == {"over": False, "difference": 0, "budget": 300}


def test_reports_over_budget():
    assert budget_status("₹312.50", "300") == {"over": True, "difference": 12.5, "budget": 300}


def test_suggests_the_cheapest_in_stock_priced_option_for_each_cart_item():
    swaps = cheaper_options([in_cart("dear", 2)], [PANEER], CHOSEN)
    assert len(swaps) == 1 and swaps[0]["ingredient"] == "paneer" and swaps[0]["to"]["spinId"] == "cheap"
    assert swaps[0]["saving"] == 80 and swaps[0]["quantity"] == 2


def test_suggests_nothing_when_the_cheapest_is_already_chosen_or_the_item_is_not_in_the_cart():
    assert cheaper_options([in_cart("cheap")], [PANEER], {"paneer": {"spinId": "cheap", "quantity": 1}}) == []
    assert cheaper_options([in_cart("other")], [PANEER], CHOSEN) == []


def test_takes_the_quantity_from_the_cart_when_swiggy_capped_the_request():
    assert cheaper_options([in_cart("dear", 2)], [PANEER], {"paneer": {"spinId": "dear", "quantity": 5}})[0]["quantity"] == 2


def test_skips_an_option_that_cannot_supply_the_quantity_in_the_cart():
    limited = {**PANEER, "options": [option("dear", 120), option("cheap", 80, maxQuantity=1)]}
    assert cheaper_options([in_cart("dear", 2)], [limited], CHOSEN) == []
