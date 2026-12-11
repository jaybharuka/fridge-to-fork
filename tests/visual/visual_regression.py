"""Visual regression for the key screens, on the mock backend only. Not part of `npm test` or `pytest`.

    python tests/visual/visual_regression.py            compare against the baselines
    python tests/visual/visual_regression.py --update   write (or refresh) the baselines
    python tests/visual/visual_regression.py --only landing,cart   a subset (names are prefixes)

Screens are shot at 390 and 320 wide, dark and light, at 1x, with reduced motion, so a run is deterministic. Baselines live in
tests/visual/baseline/ (gitignored: they are cheap to regenerate and differ a little between machines and Chromium builds).
Failures leave the new image and a red diff in tests/visual/out/. Needs: pip install playwright pillow; playwright install chromium.
The app must be built against the mock backend and served: see tests/visual/README.md. Nothing here calls Gemini or Swiggy.
"""
import argparse, json, os, sys, urllib.request
from pathlib import Path
from playwright.sync_api import sync_playwright
from PIL import Image, ImageChops

HERE = Path(__file__).parent
BASE = HERE / "baseline"
OUT = HERE / "out"
SIZES = {390: 844, 320: 693}
SCHEMES = ("dark", "light")
PIXEL_TOLERANCE = 24      # per-channel difference that counts as a changed pixel (antialiasing noise stays below it)
MAX_CHANGED_RATIO = 0.002 # up to 0.2% of pixels may change before a screen fails

ADDR = {"id": "addr1", "label": "Home", "addressLine": "12 Mock Street, Indiranagar, Bengaluru", "category": "HOME"}
REST = lambda i, n, eta: {"id": i, "name": n, "area": "Indiranagar", "etaMinutes": eta, "etaRange": f"{eta}-{eta+5} mins", "distanceKm": 2.4, "rating": 4.3, "costForTwo": "₹400 for two", "offer": "₹125 OFF above ₹449" if i == "r1" else None, "open": True}
CUST = {"format": None, "variantGroups": [], "addonGroups": [], "supported": True, "optionsOnDemand": False, "addonsUnavailable": False}
ADDON = {**CUST, "addonGroups": [{"groupId": "g1", "name": "Extras", "min": 0, "max": 2, "choices": [{"id": "c1", "name": "Butter naan", "price": 55, "available": True}, {"id": "c2", "name": "Jeera rice", "price": 90, "available": True}]}]}
RESULTS = [{"menuItemId": f"m{i}", "name": n, "price": p, "isVeg": True, "imageUrl": None, "rating": "4.4", "ratingCount": "320", "bestseller": i == 1, "available": True, "restaurant": r, "customization": c}
           for i, n, p, r, c in [(1, "Paneer Butter Masala", 289, REST("r1", "Punjabi Tadka Kitchen", 28), ADDON), (2, "Paneer Butter Masala (Half)", 199, REST("r1", "Punjabi Tadka Kitchen", 28), CUST), (3, "Paneer Butter Masala", 320, REST("r2", "Spice Route", 41), CUST)]]
FREVIEW = {"address": {"id": "addr1", "text": ADDR["addressLine"], "label": "Home"}, "restaurant": {"id": "r1", "name": "Punjabi Tadka Kitchen", "area": "Indiranagar", "deliverySubtitle": "28-33 mins"},
           "items": [{"menuItemId": "m2", "name": "Paneer Butter Masala (Half)", "quantity": 1, "lineTotal": 199, "imageUrl": None, "isVeg": True, "available": True, "variants": [], "addons": []}],
           "lineItems": [{"label": "Item total", "value": 199}, {"label": "Delivery fee", "value": 35, "strikeoff": 49}, {"label": "GST and charges", "value": 21}], "total": 255, "warning": None, "blockers": [], "canCheckout": True,
           "payment": {"options": [{"key": "cod", "type": "cod", "label": "Cash on delivery"}, {"key": "upi", "type": "upi_qr", "label": "UPI QR"}], "amount": None}, "coupon": None}
FCOUPONS = {"available": True, "items": [{"code": "TASTY125", "title": "₹125 OFF", "description": "On orders above ₹449", "applicable": False, "message": "Add ₹194 more to use this", "terms": ["Minimum cart value ₹449"], "ribbon": "₹125 OFF"}]}
IORDERS = [{"orderId": "ord-1001", "status": "Out for delivery", "createdAt": "2026-12-09T01:10:00+05:30", "estimatedDeliveryTime": "12 mins", "itemCount": 3, "totalAmount": 305, "paymentMethod": "Cash on delivery",
            "items": [{"name": "Malai Paneer", "quantity": 1}, {"name": "Fresh Cream", "quantity": 1}, {"name": "Kasuri Methi", "quantity": 1}], "deliveryAddress": ADDR["addressLine"], "addressId": "addr1"},
           {"orderId": "ord-0900", "status": "Delivered", "createdAt": "2026-12-05T19:40:00+05:30", "estimatedDeliveryTime": None, "itemCount": 2, "totalAmount": 182, "paymentMethod": "UPI",
            "items": [{"name": "Classic Paneer", "quantity": 1}, {"name": "Cooking Cream", "quantity": 1}], "deliveryAddress": ADDR["addressLine"], "addressId": "addr1"}]
DELIVERY = {"statusText": "Out for delivery", "etaText": "12 mins", "minutesLeft": 12, "delivered": False, "cancelled": False, "terminal": False, "pollIntervalSec": 60}
IDETAILS = {"available": True, "orderId": "ord-1001", "status": "Out for delivery", "totalBill": 305, "hasRefunds": False, "items": [{"name": "Malai Paneer", "quantity": 1, "finalPrice": 150, "removed": False}, {"name": "Fresh Cream", "quantity": 1, "finalPrice": 80, "removed": False}], "bill": {"lineItems": [{"name": "Item total", "amount": "₹275"}, {"name": "Delivery", "amount": "₹30"}], "grandTotal": "₹305"}}
FORDERS = [{"orderId": "f-501", "restaurant": "Punjabi Tadka Kitchen", "area": "Indiranagar", "status": "Food is being prepared", "deliveryStatus": None, "total": "₹255", "items": "1 x Paneer Butter Masala (Half)", "orderedTime": "9 Dec, 1:20 am", "active": True}]
OUTCOMES = {"placed": {"status": "placed", "orderIds": ["ord-1001"], "message": "Your order is placed.", "verified": True, "total": "₹305", "payment": None},
            "unknown": {"status": "unknown", "orderIds": [], "message": "We couldn't confirm this order. Check your orders before trying again.", "verified": False, "total": "₹305", "payment": None},
            "failed": {"status": "failed", "orderIds": [], "message": "Swiggy did not place the order. Nothing was charged.", "verified": True, "total": "₹305", "payment": None}}
OUTCOME = {"v": "placed"}
PROBLEMS = []

def ok(data): return lambda route: route.fulfill(status=200, content_type="application/json", body=json.dumps({"ok": True, **data}))

def mocks(page):
    page.route("**/api/food/search", ok({"address": ADDR, "dish": "Paneer Butter Masala", "results": RESULTS, "hasMore": False}))
    page.route("**/api/food/cart", ok({"review": FREVIEW, "adjustments": [], "coupons": FCOUPONS}))
    page.route("**/api/food/orders", ok({"address": ADDR, "orders": FORDERS}))
    page.route("**/api/food/order-status", ok({"delivery": {**DELIVERY, "statusText": "Food is being prepared", "etaText": "28 mins"}, "tracking": None, "notes": []}))
    page.route("**/api/instamart/orders", ok({"orders": IORDERS, "hasMore": False}))
    page.route("**/api/instamart/order-status", ok({"delivery": DELIVERY, "tracking": None, "notes": []}))
    page.route("**/api/instamart/order-details", ok({"details": IDETAILS}))
    page.route("**/api/instamart/addresses", ok({"addresses": [ADDR], "selectedId": "addr1"}))
    page.route("**/api/instamart/checkout", lambda route: route.fulfill(status=200, content_type="application/json", body=json.dumps({"ok": True, "order": OUTCOMES[OUTCOME["v"]]})))
    page.route("**/api/food/checkout", lambda route: route.abort())


def j(data, status=200): return lambda r: r.fulfill(status=status, content_type="application/json", body=json.dumps(data))
def err(): return lambda r: r.fulfill(status=502, content_type="application/json", body=json.dumps({"ok": False, "error": {"code": "upstream_unavailable", "message": "Couldn't reach Swiggy right now. Please try again."}}))
def hang(r): pass
IM_BASE = IORDERS[0]
IM = {
  "progress": dict(orders=IORDERS, delivery=DELIVERY, tracking=None),
  "delivered": dict(orders=[{**IM_BASE, "status": "Delivered"}, IORDERS[1]], delivery={**DELIVERY, "statusText": "Delivered", "etaText": None, "minutesLeft": None, "delivered": True, "terminal": True}, tracking=None),
  "cancelled": dict(orders=[{**IM_BASE, "status": "Cancelled"}, IORDERS[1]], delivery={**DELIVERY, "statusText": "Cancelled", "etaText": None, "minutesLeft": None, "cancelled": True, "terminal": True}, tracking=None),
  "empty": dict(orders=[]), "loading": dict(hang=True), "failed": dict(fail=True),
}
F0 = FORDERS[0]
F_TRACK = {"title": "Preparing your order", "subtitle": "Punjabi Tadka Kitchen is making it", "etaText": "28 mins", "status": "preparing", "progress": 40}
FD = {"progress": dict(orders=[F0, {**F0, "orderId": "f-420", "restaurant": "Biryani Blues", "items": "1 x Chicken Biryani (Full)", "total": "₹340", "orderedTime": "6 Dec, 8:05 pm", "status": "Delivered", "active": False}], delivery={**DELIVERY, "statusText": "Food is being prepared", "etaText": "28 mins", "minutesLeft": 28}, tracking=F_TRACK),
  "delivered": dict(orders=[{**F0, "status": "Delivered", "active": False}], delivery={**DELIVERY, "statusText": "Delivered", "etaText": None, "minutesLeft": None, "delivered": True, "terminal": True}, tracking=None),
  "cancelled": dict(orders=[{**F0, "status": "Cancelled", "active": False}], delivery={**DELIVERY, "statusText": "Cancelled", "etaText": None, "minutesLeft": None, "cancelled": True, "terminal": True}, tracking=None),
  "empty": dict(orders=[]), "loading": dict(hang=True), "failed": dict(fail=True)}
def setup(p, kind, st):
    d = (IM if kind == "im" else FD)[st]; base = "instamart" if kind == "im" else "food"
    if d.get("hang"): p.route(f"**/api/{base}/orders", hang); return
    if d.get("fail"): p.route(f"**/api/{base}/orders", err()); return
    p.route(f"**/api/{base}/orders", j({"ok": True, **({"orders": d["orders"], "hasMore": False} if kind == "im" else {"address": ADDR, "orders": d["orders"]})}))
    if kind == "food": p.route("**/api/food/order-details", j({"ok": True, "details": {"available": True, "orderId": "f-501", "status": "x", "restaurant": {"name": "Punjabi Tadka Kitchen", "area": "Indiranagar"}, "items": [{"name": "Paneer Butter Masala (Half)", "quantity": 1, "price": 220, "options": []}], "charges": [{"label": "Delivery fee", "value": "₹25"}, {"label": "Taxes", "value": "₹10"}], "itemTotal": 220, "delivery": 25, "tax": 10, "discount": None, "coupon": None, "total": 255, "paymentMethod": "Cash on delivery", "orderTime": None, "cancellable": False, "cancelHelp": None}}))
    p.route(f"**/api/{base}/order-status", j({"ok": True, "delivery": d["delivery"], "tracking": d["tracking"], "notes": []}) if "delivery" in d else hang)


# ---- the screens -------------------------------------------------------------------------------------------------------------
def new_page(br, w, scheme, signed=True):
    ctx = br.new_context(viewport={"width": w, "height": SIZES[w]}, color_scheme=scheme, reduced_motion="reduce", service_workers="block")
    page = ctx.new_page(); mocks(page); page.set_default_timeout(15000)
    page.on("pageerror", lambda e: PROBLEMS.append(f"pageerror {e}"))
    if signed: page.goto(URL + "/auth/mock-login")
    return page

def button(page, text): return page.get_by_role("button", name=text, exact=False).first

def recipe_results(page):
    page.goto(URL + "/"); page.get_by_role("textbox").first.fill("Paneer Butter Masala"); page.keyboard.press("Escape")
    button(page, "Get recipe").click(); button(page, "Order missing items").wait_for(timeout=40000)

def to_review(page):
    recipe_results(page); button(page, "Order missing items").click(); button(page, "Review cart").wait_for(); page.wait_for_timeout(600)
    button(page, "Review cart").click(); page.get_by_text("To pay").first.wait_for()

def outcome(kind):
    def run(page, snap):
        OUTCOME["v"] = kind; to_review(page); button(page, "Place").click(); page.wait_for_timeout(1500); snap("")
    return run

def history(kind, st, detail=False):
    def run(page, snap):
        setup(page, kind, st); page.goto(URL + "/"); button(page, "Account and settings").click()
        page.get_by_text("Instamart orders" if kind == "im" else "Food orders").first.click(); page.wait_for_timeout(1200 if st != "loading" else 600)
        if detail: page.get_by_role("dialog").locator("[class*=orderRow]").first.click(); page.wait_for_timeout(1000)
        snap("")
    return run

def static(path, full=True):
    def run(page, snap): page.goto(URL + path); page.wait_for_timeout(700); snap("", full)
    return run

def landing(page, snap): page.goto(URL + "/"); page.wait_for_timeout(1500); snap("", True)
def preferences(page, snap): page.goto(URL + "/"); page.wait_for_timeout(1000); page.locator("summary").first.click(); page.wait_for_timeout(300); snap("", True)
def menu(page, snap): page.goto(URL + "/"); page.wait_for_timeout(1000); button(page, "Account and settings").click(); page.wait_for_timeout(300); snap("")
def results(page, snap): recipe_results(page); page.wait_for_timeout(1200); snap("", True)
def recipe_tab(page, snap): recipe_results(page); button(page, "Recipe").click(); page.wait_for_timeout(1000); snap("")
def picker(page, snap): recipe_results(page); button(page, "Order missing items").click(); button(page, "Review cart").wait_for(); page.wait_for_timeout(1000); snap("")
def review(page, snap): to_review(page); page.wait_for_timeout(600); snap("")
def food(page, snap):
    recipe_results(page); button(page, "Order the dish").click(); page.get_by_text("Punjabi Tadka").first.wait_for(); page.wait_for_timeout(900); snap("")

SCREENS = [
    ("connect-gate", False, static("/")), ("landing", True, landing), ("landing-preferences", True, preferences), ("account-menu", True, menu),
    ("results-order", True, results), ("results-recipe", True, recipe_tab), ("picker", True, picker), ("cart-review", True, review),
    ("outcome-placed", True, outcome("placed")), ("outcome-unknown", True, outcome("unknown")), ("outcome-failed", True, outcome("failed")),
    ("food-picker", True, food),
    ("history-im-progress", True, history("im", "progress")), ("history-im-empty", True, history("im", "empty")), ("history-im-failed", True, history("im", "failed")),
    ("tracking-im-delivered", True, history("im", "delivered", True)), ("tracking-food-progress", True, history("food", "progress", True)),
    ("about", False, static("/about")), ("faq", False, static("/faq")), ("privacy", False, static("/privacy")), ("terms", False, static("/terms")), ("not-found", False, static("/nope")), ("offline", False, static("/offline")),
]

def compare(name, shot, update):
    base = BASE / f"{name}.png"
    if update or not base.exists():
        if not update: return "missing", "no baseline: run with --update"
        base.parent.mkdir(parents=True, exist_ok=True); shot.save(base, optimize=True); return "updated", ""
    old = Image.open(base).convert("RGB")
    if old.size != shot.size: return "FAIL", f"size {old.size} -> {shot.size}"
    diff = ImageChops.difference(old, shot).convert("L").point(lambda v: 255 if v > PIXEL_TOLERANCE else 0)
    changed = sum(1 for v in diff.getdata() if v) / (shot.width * shot.height)
    if changed <= MAX_CHANGED_RATIO: return "ok", ""
    OUT.mkdir(parents=True, exist_ok=True); shot.save(OUT / f"{name}.png")
    red = Image.merge("RGB", (diff, Image.new("L", diff.size, 0), Image.new("L", diff.size, 0))); Image.blend(shot, red, 0.5).save(OUT / f"{name}-diff.png")
    return "FAIL", f"{changed:.2%} of pixels changed (limit {MAX_CHANGED_RATIO:.1%}); see tests/visual/out/{name}-diff.png"

def main():
    global URL
    ap = argparse.ArgumentParser(); ap.add_argument("--update", action="store_true"); ap.add_argument("--only", default=""); ap.add_argument("--url", default="http://localhost:3100")
    args = ap.parse_args(); URL = args.url.rstrip("/")
    try: urllib.request.urlopen(URL + "/auth/mock-login", timeout=5)
    except Exception as e: sys.exit(f"The app is not answering at {URL} ({e}). See tests/visual/README.md for how to start it on the mock backend.")
    only = [s for s in args.only.split(",") if s]
    results_ = []
    with sync_playwright() as pw:
        br = pw.chromium.launch()
        for w in SIZES:
            for scheme in SCHEMES:
                for name, signed, run in SCREENS:
                    if only and not any(name.startswith(o) for o in only): continue
                    label = f"{name}-{w}-{scheme}"; OUTCOME["v"] = "placed"
                    page = new_page(br, w, scheme, signed)
                    def snap(_, full=False):
                        page.wait_for_timeout(300)
                        raw = page.screenshot(full_page=full); from io import BytesIO
                        snap.img = Image.open(BytesIO(raw)).convert("RGB")
                    try:
                        run(page, snap); status, note = compare(label, snap.img, args.update)
                    except Exception as e:
                        status, note = "FAIL", str(e).splitlines()[0][:160]
                    page.context.close(); results_.append((label, status, note)); print(f"{status:8} {label} {note}", flush=True)
        br.close()
    bad = [r for r in results_ if r[1] in ("FAIL", "missing")]
    print(f"\n{len(results_)} screens: {len(results_) - len(bad)} ok, {len(bad)} need attention" + (f", {len(PROBLEMS)} page errors" if PROBLEMS else ""))
    sys.exit(1 if bad or (PROBLEMS and not args.update) else 0)

if __name__ == "__main__":
    main()
