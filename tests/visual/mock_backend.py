"""Real app.py with Gemini and Swiggy faked, for tests/visual and for hand testing the UI. Any non-local hostname lookup is refused,
so nothing leaves the machine. Run from the repo root: MOCK_MODE=ok python tests/visual/mock_backend.py   (listens on 127.0.0.1:8765).
MOCK_MODE: ok (everything works), slow (the planner answers after 50s), plan (the dish planner fails), location (every Gemini call is refused).
Control URLs: /auth/mock-login, /auth/mock-mode?m=, /auth/mock-set?checkout=&search=&upi=&orders=."""
import asyncio
import json, os, socket, sys
_real = socket.getaddrinfo
def _local_only(host, *a, **k):
    if host not in (None, "localhost", "127.0.0.1", "::1", "0.0.0.0"):
        print("BLOCKED outbound lookup:", host, flush=True)
        raise OSError("mock backend: outbound blocked")
    return _real(host, *a, **k)
socket.getaddrinfo = _local_only
for i in ["", *(f"_{n}" for n in range(2, 10))]:
    os.environ[f"GOOGLE_API_KEY{i}"] = "dummy"
for k in ("YOUTUBE_API_KEY", "UNSPLASH_ACCESS_KEY", "GEMINI_SUGGESTIONS_API_KEY"):
    os.environ[k] = ""
sys.path.insert(0, os.getcwd())

import uvicorn
from starlette.requests import Request
import app as a
from fridge_to_fork import instamart, instamart_addresses, step2_meal_planner as planner
from fridge_to_fork.models import Decision, MealPlan, MealSuggestion, RecipeIngredient

def ri(n, q, c="specialty"): return RecipeIngredient(name=n, quantity=q, estimated_price_inr=60, category=c)

def fake_plan(fridge, target_dish, servings, q, preferences=None):
    print("PLAN preferences:", preferences, flush=True)
    meal = MealSuggestion(name=target_dish or "Paneer Butter Masala", description="d", can_cook_now=True, prep_time_minutes=30,
        cuisine="Indian", cooking_steps=["Heat the butter.", "Add the paneer."],
        recipe_ingredients=[ri("paneer", "200g"), ri("fresh cream", "100ml"), ri("kasuri methi", "1 tsp"), ri("salt", "1 tsp", "staple"), ri("butter", "2 tbsp", "staple")])
    plan = MealPlan(suggestions=[meal], decision=Decision.COOK, recommended_meal=meal, reasoning="A rich, quick gravy.")
    q.put(("result", planner._enrich_recipe_ingredients(plan, fridge))); q.put(("done", None))

from fridge_to_fork.models import FridgeContents, Ingredient
def fake_vision(paths, target_dish="", on_pass1=None, **kw):
    import time
    early = [{"name": n, "quantity": "1", "confidence": 90} for n in ("paneer", "tomato", "milk")]
    time.sleep(1.5)
    if on_pass1: on_pass1(early, 1, 1)
    time.sleep(9)
    return FridgeContents(ingredients=[Ingredient(name=n, confidence=0.9) for n in ("paneer", "tomato", "milk", "butter")])


# The REAL vision, planner and top-up code over fake Gemini clients. MODE=location: every request is refused for the
# server's location. MODE=ok: every request answers. Each request is counted.
import json as _json, time as _time
from types import SimpleNamespace
from fridge_to_fork import step1_fridge_vision as vision
MODE = os.environ.get("MOCK_MODE", "ok")
COUNT = {"n": 0}
ITEMS = [{"name": n, "confidence": 92, "category": "produce", "state": "fresh"} for n in ("paneer", "tomato", "milk", "butter")]
PLAN = {"decision": "cook", "recommended_meal": "Paneer Butter Masala", "reasoning": "A rich, quick gravy.", "suggestions": [{"name": "Paneer Butter Masala", "cuisine": "Indian", "prep_time_minutes": 30, "cooking_steps": ["Heat the butter.", "Add the paneer."], "recipe_ingredients": [{"name": "paneer", "quantity": "200g", "estimated_price_inr": 90, "category": "specialty"}, {"name": "fresh cream", "quantity": "100ml", "estimated_price_inr": 60, "category": "specialty"}]}]}
def _answer(step, key):
    def call(**kw):
        COUNT["n"] += 1
        print(f"GEMINI request {COUNT['n']}: {step} key{key} {kw.get('model')}", flush=True)
        _time.sleep(50 if MODE == "slow" and step == "plan" else 0.4 if MODE == "location" else 0.1 if MODE == "plan" and step == "plan" else 1.5)
        if MODE == "location":
            raise RuntimeError("400 FAILED_PRECONDITION. User location is not supported for the API use.")
        if MODE == "plan" and step == "plan": raise RuntimeError("429 RESOURCE_EXHAUSTED")
        if step == "vision": return SimpleNamespace(text=_json.dumps(ITEMS))
        if step == "plan": return iter([SimpleNamespace(text=_json.dumps(PLAN))])
        return SimpleNamespace(text="[]")
    return call
vision._build_vision_clients = lambda: [(f"key{i}", SimpleNamespace(models=SimpleNamespace(generate_content=_answer("vision", i)))) for i in range(1, 6)]
planner._build_text_clients = lambda: [(f"key{i}", SimpleNamespace(models=SimpleNamespace(
    generate_content_stream=_answer("plan", i), generate_content=_answer("top_up", i)))) for i in range(1, 6)]

@a.app.get("/auth/mock-count")
async def mock_count():
    return COUNT

ADDRESS = {"id": "addr1", "label": "Home", "addressLine": "12 Mock Street, Bengaluru", "category": "HOME"}
def opt(sid, name, size, price): return {"spinId": sid, "skuId": "k" + sid, "name": name, "brand": "Mock Dairy", "size": size, "price": price, "mrp": price + 15, "imageUrl": None, "available": True, "maxQuantity": 5}
CATALOGUE = {
    "paneer": [opt("p1", "Malai Paneer", "200 g", 150), opt("p2", "Classic Paneer", "200 g", 95)],
    "fresh cream": [opt("c1", "Fresh Cream", "250 ml", 80), opt("c2", "Cooking Cream", "200 ml", 62)],
    "kasuri methi": [opt("m1", "Kasuri Methi", "50 g", 45)],
}
BY_ID = {o["spinId"]: o for v in CATALOGUE.values() for o in v}
STATE = {"cart": [], "off": 0, "coupons": True, "checkout": "placed", "search": "ok", "upi": False}

async def search(token, items, address_id=None, max_options=None):
    print("SEARCH", items, flush=True)
    if STATE["search"] == "fail": raise instamart.InstamartError("upstream_unavailable", "Couldn't reach Instamart right now. Please try again.")
    return {"address": ADDRESS, "results": [{"ingredient": n, "options": CATALOGUE.get(n.lower(), []), "note": None} for n in items]}

def review():
    items = [{"spinId": s["spin_id"], "skuId": s["sku_id"], "name": BY_ID[s["spin_id"]]["name"], "variant": BY_ID[s["spin_id"]]["size"],
              "quantity": s["quantity"], "price": BY_ID[s["spin_id"]]["price"], "mrp": None, "imageUrl": None, "available": True} for s in STATE["cart"]]
    sub = sum(i["price"] * i["quantity"] for i in items)
    lines = [{"label": "Item total", "value": f"₹{sub}"}, {"label": "Delivery and handling", "value": "₹30"}]
    if STATE["off"]: lines.append({"label": "Coupon discount", "value": f"-₹{STATE['off']}"})
    return {"address": {"id": "addr1", "text": "12 Mock Street, Bengaluru", "label": "Home"}, "items": items, "lineItems": lines,
            "total": f"₹{sub + 30 - STATE['off']}", "totalLabel": "To pay", "itemTotal": sub, "minimumOrder": 99, "warning": None, "blockers": [],
            "canCheckout": True, "payment": {"options": [{"key": "cod", "type": "cod", "label": "Cash on delivery"}] + ([{"key": "upi", "type": "upi_qr", "label": "UPI (scan or tap)"}] if STATE["upi"] else []), "amount": None}}

def coupons():
    if not STATE["coupons"]: return {"available": False, "items": []}
    c = lambda code, title, d, ok, msg: {"code": code, "title": title, "description": d, "applicable": ok, "message": msg, "terms": [] if ok else ["Minimum cart value ₹999"]}
    return {"available": True, "items": [c("SAVE50", "Flat ₹50 off", "On this order", True, None), c("BIG100", "Flat ₹100 off", "Orders above ₹999", False, "Add more items to use this")]}

async def build_cart(token, address_id, selections):
    print("CART", [(s["spin_id"], s["quantity"]) for s in selections], flush=True)
    STATE.update(cart=selections, off=0)
    return {"review": review(), "adjustments": [], "coupons": coupons()}

async def apply_coupon(token, address_id, code):
    STATE["off"] = 50
    return {"review": review(), "coupon": {"code": code, "title": "Flat ₹50 off", "savings": 50}, "coupons": coupons()}

PAY = {"orderId": "MOCK-1", "paasId": "p1", "bridgeUrl": "https://example.invalid/pay", "pollIntervalMs": 1000, "maxPollMs": 600000}
async def checkout(token, address_id, expected_total, key, payment_key):
    # Scratch mock only: canned outcomes, nothing is ever sent anywhere.
    m = STATE["checkout"]; print("CHECKOUT", m, payment_key, flush=True)
    out = lambda st, msg, **kw: {"status": st, "orderIds": kw.get("ids", []), "message": msg, "verified": kw.get("verified", False), "total": kw.get("total"), "payment": kw.get("payment")}
    if m == "slow":
        await asyncio.sleep(8); return out("placed", "ok", ids=["MOCK-1"], verified=True, total=expected_total)
    if m == "unknown": return out("unknown", "We couldn't confirm whether the order went through. Check the Swiggy app before trying again.")
    if m == "failed": return out("failed", "Swiggy could not place this order. Nothing was charged.")
    if payment_key == "upi" or m == "upi": return out("pending_payment", "Complete the payment", payment=PAY)
    return out("placed", "ok", ids=["MOCK-1"], verified=True, total=expected_total)
async def pay_status(token, order_id, paas_id, final=False):
    return {"status": "pending_payment", "orderIds": [order_id], "message": "Waiting", "verified": False, "total": None, "payment": PAY}
instamart.payment_status = pay_status
async def go_to(token, address_id): return {"results": []}
instamart.search_ingredients, instamart.build_cart, instamart.apply_coupon, instamart.checkout = search, build_cart, apply_coupon, checkout
instamart_addresses.go_to_items = go_to


# ---- Order history and tracking (Phase 4 hand test): canned lists, nothing leaves this machine. /auth/mock-set?orders=progress|delivered|cancelled|empty|failed|slow
from fridge_to_fork import instamart_orders, food_orders
from fridge_to_fork.swiggy_common import SwiggyError
STATE["orders"] = "progress"
_ADDR = {"id": "addr1", "label": "Home", "addressLine": "12 Mock Street, Bengaluru", "category": "HOME"}
_DELIV = {"statusText": "Out for delivery", "etaText": "12 mins", "minutesLeft": 12, "delivered": False, "cancelled": False, "terminal": False, "pollIntervalSec": 60}
_IM = [{"orderId": "ord-1001", "status": "Out for delivery", "createdAt": "2026-12-09T01:10:00+05:30", "estimatedDeliveryTime": "12 mins", "itemCount": 3, "totalAmount": 305, "paymentMethod": "Cash on delivery", "items": [{"name": "Malai Paneer", "quantity": 1}, {"name": "Fresh Cream", "quantity": 1}, {"name": "Kasuri Methi", "quantity": 1}], "deliveryAddress": _ADDR["addressLine"], "addressId": "addr1"},
       {"orderId": "ord-0900", "status": "Delivered", "createdAt": "2026-12-05T19:40:00+05:30", "estimatedDeliveryTime": None, "itemCount": 2, "totalAmount": 182, "paymentMethod": "UPI", "items": [{"name": "Classic Paneer", "quantity": 1}, {"name": "Cooking Cream", "quantity": 1}], "deliveryAddress": _ADDR["addressLine"], "addressId": "addr1"}]
_F = [{"orderId": "f-501", "restaurant": "Punjabi Tadka Kitchen", "area": "Indiranagar", "status": "Food is being prepared", "deliveryStatus": None, "total": "₹255", "items": "1 x Paneer Butter Masala (Half)", "orderedTime": "9 Dec, 1:20 am", "active": True},
      {"orderId": "f-420", "restaurant": "Biryani Blues", "area": "Koramangala", "status": "Delivered", "deliveryStatus": None, "total": "₹340", "items": "1 x Chicken Biryani (Full)", "orderedTime": "6 Dec, 8:05 pm", "active": False}]
async def _gate():
    m = STATE["orders"]
    if m == "slow": await asyncio.sleep(12)
    if m == "failed": raise SwiggyError("upstream_unavailable", "Couldn't reach Swiggy right now. Please try again.", 502)
    return m
def _end(m): return {**_DELIV, "statusText": "Delivered" if m == "delivered" else "Cancelled", "etaText": None, "minutesLeft": None, "delivered": m == "delivered", "cancelled": m == "cancelled", "terminal": True}
async def im_list(token, active_only=False):
    m = await _gate()
    if m == "empty": return {"orders": [], "hasMore": False}
    first = {**_IM[0], "status": {"delivered": "Delivered", "cancelled": "Cancelled"}.get(m, _IM[0]["status"])}
    return {"orders": [first, _IM[1]], "hasMore": False}
async def im_status(token, order_id, address_id, lat, lng):
    m = STATE["orders"]; return {"delivery": _end(m) if m in ("delivered", "cancelled") else _DELIV, "tracking": None, "notes": []}
async def im_details(token, order_id):
    return {"details": {"available": True, "orderId": order_id, "status": "x", "totalBill": 305, "hasRefunds": False, "items": [{"name": "Malai Paneer", "quantity": 1, "finalPrice": 150, "removed": False}, {"name": "Fresh Cream", "quantity": 1, "finalPrice": 80, "removed": False}], "bill": {"lineItems": [{"name": "Item total", "amount": "₹275"}, {"name": "Delivery", "amount": "₹30"}], "grandTotal": "₹305"}}}
async def f_list(token, address_id, active_only=False):
    m = await _gate()
    if m == "empty": return {"address": _ADDR, "orders": []}
    first = {**_F[0], "status": {"delivered": "Delivered", "cancelled": "Cancelled"}.get(m, _F[0]["status"]), "active": m not in ("delivered", "cancelled")}
    return {"address": _ADDR, "orders": [first, _F[1]]}
async def f_status(token, order_id):
    m = STATE["orders"]
    if m in ("delivered", "cancelled"): return {"delivery": _end(m), "tracking": None, "notes": []}
    return {"delivery": {**_DELIV, "statusText": "Food is being prepared", "etaText": "28 mins", "minutesLeft": 28}, "tracking": {"title": "Preparing your order", "subtitle": "Punjabi Tadka Kitchen is making it", "etaText": "28 mins", "status": "preparing", "progress": 40}, "notes": []}
async def f_details(token, order_id):
    return {"details": {"available": True, "orderId": order_id, "status": "x", "restaurant": {"name": "Punjabi Tadka Kitchen", "area": "Indiranagar"}, "items": [{"name": "Paneer Butter Masala (Half)", "quantity": 1, "price": 220, "options": []}], "charges": [{"label": "Delivery fee", "value": "₹25"}, {"label": "Taxes", "value": "₹10"}], "itemTotal": 220, "delivery": 25, "tax": 10, "discount": None, "coupon": None, "total": 255, "paymentMethod": "Cash on delivery", "orderTime": None, "cancellable": False, "cancelHelp": None}}
instamart_orders.list_orders, instamart_orders.order_status, instamart_orders.order_details = im_list, im_status, im_details
food_orders.list_orders, food_orders.order_status, food_orders.order_details = f_list, f_status, f_details

@a.app.get("/auth/mock-login")
async def mock_login(request: Request, coupons: int = 1):
    STATE.update(cart=[], off=0, coupons=bool(coupons))
    request.session[a.SESSION_TOKEN_KEY] = a._seal_token("mock-token", "2030-01-01T00:00:00+00:00")
    return {"ok": True}

class _LanCookies:
    """Phone check over plain http: browsers drop Secure/SameSite=None cookies there, so relax them. Mock only; app.py is untouched."""
    def __init__(self, inner): self.inner = inner
    async def __call__(self, scope, receive, send):
        async def snd(m):
            if m["type"] == "http.response.start":
                m["headers"] = [(k, v.replace(b"; secure", b"").replace(b"samesite=none", b"samesite=lax")) if k == b"set-cookie" else (k, v) for k, v in m["headers"]]
            await send(m)
        await self.inner(scope, receive, snd)
a.app.add_middleware(_LanCookies)

@a.app.get("/auth/mock-set")
async def mock_set(checkout: str = "", search: str = "", upi: int = -1, orders: str = ""):
    if checkout: STATE["checkout"] = checkout
    if search: STATE["search"] = search
    if upi >= 0: STATE["upi"] = bool(upi)
    if orders: STATE["orders"] = orders
    return {"ok": True, **{k: STATE[k] for k in ("checkout", "search", "upi", "orders")}}

@a.app.get("/auth/mock-mode")
async def mock_mode(m: str = "ok"):
    global MODE
    MODE = m  # slow: the planner answers after 50s (shows the 20s and 45s wait messages). ok: everything works. plan: the dish planner fails (typed-dish failure). location: every Gemini call is refused.
    return {"ok": True, "mode": MODE}

uvicorn.run(a.app, host=os.environ.get("MOCK_HOST", "127.0.0.1"), port=8765, log_level="warning")
