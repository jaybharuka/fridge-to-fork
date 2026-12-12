"""The WhatsApp ordering path (wa.ordering.Ordering.execute) must classify a checkout exactly as the web path (instamart.checkout) does.
The same fake Swiggy responses (tests.test_instamart.FakeSession) go through both; the outcome class must match. No real call is made."""
import unittest
from datetime import timedelta
from unittest.mock import patch

from fridge_to_fork import instamart, instamart_orders, swiggy_common
from fridge_to_fork.instamart import InstamartError
from fridge_to_fork.wa.ordering import Ordering
from fridge_to_fork.wa.store import MemoryStore
from tests.test_instamart import ORDER_PLACED, checkout_session, envelope, using

EMPTY = [envelope({"orders": [], "hasMore": False}), envelope({"orders": [], "hasMore": False})]
PENDING = {"orderId": "IM-2002", "paasId": "paas-9", "status": "PENDING_PAYMENT", "bridgeUrl": "https://pay.swiggy.com/bridge/abc", "cartTotal": "₹136"}

# name: (session overrides, expected total)
SCENARIOS = {
    "success": ({}, "₹136"),
    "network drop after send": ({"checkout": ConnectionError("reset by peer"), "get_orders": EMPTY}, "₹136"),
    "swiggy rejection": ({"checkout": envelope(success=False, error="Payment method not available"), "get_orders": EMPTY}, "₹136"),
    "total mismatch": ({}, "₹999"),
    "pending payment": ({"checkout": envelope(PENDING), "get_orders": EMPTY}, "₹136"),
}


async def web_class(overrides, total) -> str:
    swiggy_common._attempts.clear()
    swiggy_common._inflight.clear()
    with using(checkout_session(**overrides)):
        try:
            return (await instamart.checkout("tok", "addr-home", total, "web-key-0001", "cod"))["status"]
        except InstamartError as e:
            return f"refused:{e.code}"


async def wa_class(overrides, total) -> str:
    swiggy_common._attempts.clear()
    swiggy_common._inflight.clear()
    db = MemoryStore(persistent=True)
    await db.stage_attempt("kh", "wa-review-1", {"total": total}, db.clock() + timedelta(minutes=10))

    async def no_orders(token, active_only=False):  # Ordering's own baseline read, faked: never a real session
        return {"orders": [], "hasMore": False}

    with using(checkout_session(**overrides)), patch.object(instamart_orders, "list_orders", no_orders):
        result = await Ordering().execute(db, "kh", "tok", "wa-review-1", "addr-home", total, "cod")
    if result["kind"] == "outcome":
        return result["outcome"]["status"]
    return f"refused:{result.get('code') or result.get('why')}"


class ParityTests(unittest.IsolatedAsyncioTestCase):
    async def test_the_chat_path_and_the_web_path_classify_every_scenario_alike(self):
        seen = {}
        for name, (overrides, total) in SCENARIOS.items():
            seen[name] = (await web_class(overrides, total), await wa_class(overrides, total))
        for name, (web, wa) in seen.items():
            self.assertEqual(web, wa, name)
        # and the classes are the ones the scenarios are meant to produce (so "both wrong in the same way" cannot pass)
        self.assertEqual({k: v[0] for k, v in seen.items()}, {
            "success": "placed", "network drop after send": "unknown", "swiggy rejection": "failed",
            "total mismatch": "refused:cart_changed", "pending payment": "pending_payment",
        })
