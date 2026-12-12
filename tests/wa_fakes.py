"""A fake Meta for the WhatsApp tests: a Graph API that records every outbound message and serves media, webhook payload builders, the
signature, and fake Gemini steps. Nothing here touches the network (httpx.MockTransport), real Gemini, Swiggy or YouTube."""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import time

import httpx

from fridge_to_fork.models import Decision, FridgeContents, Ingredient, MealPlan, MealSuggestion, RecipeIngredient
from fridge_to_fork.wa.graph import GraphClient
from fridge_to_fork.wa.store import MemoryStore
from fridge_to_fork.wa.webhook import Channel

APP_SECRET = "test-app-secret"
VERIFY_TOKEN = "test-verify-token"
GRAPH_BASE = "https://graph.fake.test"
ALICE = "919876500001"
BOB = "919876500002"
BSUID = "US.13491208655302741918"
JPEG = bytes([0xFF, 0xD8, 0xFF, 0xE0]) + bytes(40)
PNG = b"\x89PNG\r\n\x1a\n" + bytes(40)


def env(monkeypatch, **extra) -> None:
    values = {
        "WA_ENABLED": "1", "WA_ALLOWED_USERS": f"{ALICE},+91 98765 00002,{BSUID}", "WHATSAPP_APP_SECRET": APP_SECRET,
        "WHATSAPP_VERIFY_TOKEN": VERIFY_TOKEN, "WHATSAPP_ACCESS_TOKEN": "fake-token", "WHATSAPP_PHONE_NUMBER_ID": "111",
        "WHATSAPP_GRAPH_VERSION": "v99.0", "WHATSAPP_GRAPH_BASE": GRAPH_BASE, "APP_BASE_URL": "https://app.example.test",
        **extra,
    }
    for k, v in values.items():
        monkeypatch.setenv(k, v)


class FakeMeta:
    """Records what the bot sends (`sent`, the JSON bodies posted to /messages) and serves media registered with add_media()."""

    def __init__(self) -> None:
        self.sent: list[dict] = []
        self.media: dict[str, tuple[bytes, str, int | None]] = {}
        self.media_requests: list[str] = []
        self.fail_message = "nope"
        self.fail_sends: list[int] = []          # status codes to answer the next sends with, one each
        self.reject_images = False               # answer every image message with Meta's "media could not be fetched" error
        self.auth_headers: list[str] = []
        self.transport = httpx.MockTransport(self._handle)

    def add_media(self, media_id: str, data: bytes, mime: str = "image/jpeg", announced: int | None = None) -> None:
        self.media[media_id] = (data, mime, len(data) if announced is None else announced)

    def _handle(self, request: httpx.Request) -> httpx.Response:
        self.auth_headers.append(request.headers.get("authorization", ""))
        path = request.url.path
        if request.method == "POST" and path.endswith("/messages"):
            if self.fail_sends:
                return httpx.Response(self.fail_sends.pop(0), json={"error": {"code": 131000, "message": self.fail_message}})
            body = json.loads(request.content)
            if self.reject_images and body.get("type") == "image":
                return httpx.Response(400, json={"error": {"code": 131053, "message": "media upload error"}})
            self.sent.append(body)
            return httpx.Response(200, json={"messages": [{"id": f"wamid.out{len(self.sent)}"}]})
        if request.method == "GET" and path.startswith("/v99.0/"):
            media_id = path.rsplit("/", 1)[1]
            self.media_requests.append(media_id)
            if media_id not in self.media:
                return httpx.Response(404, json={"error": {"code": 100}})
            data, mime, announced = self.media[media_id]
            return httpx.Response(200, json={"url": f"https://lookaside.fake.test/file/{media_id}", "mime_type": mime, "file_size": announced})
        if request.method == "GET" and path.startswith("/file/"):
            return httpx.Response(200, content=self.media[path.rsplit("/", 1)[1]][0])
        return httpx.Response(404)

    # ---- reading what was sent ---------------------------------------------------------------------------------------------

    def kinds(self) -> list[str]:
        out = []
        for m in self.sent:
            out.append(m.get("type") or "status") if "interactive" not in m else out.append(m["interactive"]["type"])
        return out

    def texts(self) -> list[str]:
        """The visible text of every message, in order: a text body, or an interactive message's body."""
        return [m["text"]["body"] if m.get("type") == "text" else m["interactive"]["body"]["text"] for m in self.sent if m.get("type") in ("text", "interactive")]

    def images(self) -> list[dict]:
        return [m["image"] for m in self.sent if m.get("type") == "image"]

    def last(self) -> dict:
        return self.sent[-1]

    def option_ids(self, index: int = -1) -> list[str]:
        """The button ids or list row ids of one interactive message."""
        i = self.sent[index]["interactive"]
        if i["type"] == "button":
            return [b["reply"]["id"] for b in i["action"]["buttons"]]
        return [r["id"] for sec in i["action"]["sections"] for r in sec["rows"]]


# ---- webhook payloads ------------------------------------------------------------------------------------------------------

def _wrap(messages=None, statuses=None, contacts=None) -> dict:
    value = {"messaging_product": "whatsapp", "metadata": {"phone_number_id": "111"}}
    if messages is not None:
        value["messages"] = messages
        value["contacts"] = contacts if contacts is not None else [{"wa_id": messages[0].get("from", ""), "profile": {"name": "x"}}] if messages else []
    if statuses is not None:
        value["statuses"] = statuses
    return {"object": "whatsapp_business_account", "entry": [{"id": "1", "changes": [{"field": "messages", "value": value}]}]}


_counter = [0]


def wamid() -> str:
    _counter[0] += 1
    return f"wamid.{_counter[0]:06d}"


def text_msg(sender: str, body: str, id: str | None = None) -> dict:
    return _wrap([{"from": sender, "id": id or wamid(), "timestamp": "1", "type": "text", "text": {"body": body}}])


def image_msg(sender: str, media_id: str, id: str | None = None) -> dict:
    return _wrap([{"from": sender, "id": id or wamid(), "timestamp": "1", "type": "image", "image": {"id": media_id, "mime_type": "image/jpeg"}}])


def button_msg(sender: str, option_id: str, title: str = "x", id: str | None = None) -> dict:
    reply = {"id": option_id, "title": title}
    return _wrap([{"from": sender, "id": id or wamid(), "timestamp": "1", "type": "interactive", "interactive": {"type": "button_reply", "button_reply": reply}}])


def list_msg(sender: str, option_id: str, title: str = "x", id: str | None = None) -> dict:
    reply = {"id": option_id, "title": title}
    return _wrap([{"from": sender, "id": id or wamid(), "timestamp": "1", "type": "interactive", "interactive": {"type": "list_reply", "list_reply": reply}}])


def status_msg() -> dict:
    return _wrap(statuses=[{"id": "wamid.out1", "status": "delivered", "recipient_id": ALICE}])


def sticker_msg(sender: str) -> dict:
    return _wrap([{"from": sender, "id": wamid(), "timestamp": "1", "type": "sticker", "sticker": {"id": "s1"}}])


def bsuid_text_msg(bsuid: str, body: str) -> dict:
    """A sender Meta identifies only by its business-scoped user id: no phone number anywhere in the payload."""
    return _wrap([{"from_user_id": bsuid, "id": wamid(), "timestamp": "1", "type": "text", "text": {"body": body}}], contacts=[{"user_id": bsuid, "profile": {"name": "x"}}])


def both_ids_text_msg(phone: str, bsuid: str, body: str = "hi") -> dict:
    """Meta sending both identifiers for one sender: the phone in from and wa_id, the business-scoped id in user ids."""
    return _wrap([{"from": phone, "from_user_id": bsuid, "id": wamid(), "timestamp": "1", "type": "text", "text": {"body": body}}],
                 contacts=[{"wa_id": phone, "user_id": bsuid, "profile": {"name": "x"}}])


def sign(raw: bytes, secret: str = APP_SECRET) -> str:
    return "sha256=" + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()


def signed(payload: dict) -> tuple[bytes, dict]:
    raw = json.dumps(payload).encode()
    return raw, {"Content-Type": "application/json", "X-Hub-Signature-256": sign(raw)}


# ---- fake Gemini -----------------------------------------------------------------------------------------------------------

def fridge_of(*names: str) -> FridgeContents:
    return FridgeContents(ingredients=[Ingredient(name=n, confidence=0.9) for n in names], raw_description="x")


def meal(name: str, missing=("onion",), cuisine="Indian", steps=("Beat the eggs.", "Cook it.")) -> MealSuggestion:
    ris = [RecipeIngredient(name="egg", quantity="2", estimated_price_inr=0, found_in_fridge=True, is_staple=False, category="dairy")]
    ris += [RecipeIngredient(name=m, quantity="1", estimated_price_inr=10, found_in_fridge=False, is_staple=False, category="produce") for m in missing]
    ris += [RecipeIngredient(name="salt", quantity="", estimated_price_inr=0, found_in_fridge=False, is_staple=True, category="pantry")]
    return MealSuggestion(name=name, description="d", cuisine=cuisine, can_cook_now=not missing, missing_ingredients=list(missing), prep_time_minutes=20,
                          recipe_ingredients=ris, cooking_steps=list(steps), total_order_price_inr=10 * len(missing), matched_fridge_items=["egg"])


def good_identify(calls: list | None = None):
    def identify(paths, dish="", on_pass1=None, **_kw):
        if calls is not None:
            calls.append(list(paths))
        if on_pass1:
            on_pass1([{"name": "egg", "quantity": "", "confidence": 90}, {"name": "tomato", "quantity": "", "confidence": 80}], 1, len(paths))
        time.sleep(0.02)
        return fridge_of("egg", "tomato")
    return identify


def good_planner(suggestions=None, calls: list | None = None):
    suggestions = suggestions or [meal("Egg curry"), meal("Tomato omelette", missing=())]

    def run(fridge, dish, servings, q, preferences=None):
        if calls is not None:
            calls.append(dish)
        pick = [s for s in suggestions if dish and s.name.lower() == dish.lower()]
        chosen = pick or suggestions
        q.put(("partial", "thinking"))
        q.put(("result", MealPlan(suggestions=chosen, decision=Decision.ORDER_GROCERIES, recommended_meal=chosen[0], reasoning="r", matched_fridge_items=["egg"])))
        q.put(("done", None))
    return run


def make_channel(meta: FakeMeta, db=None, swiggy=None, notice_delay: float = 0.0, **scan_kwargs) -> Channel:
    """A channel on a fake Meta, an in-memory database and (optionally) a fake Swiggy. notice_delay 0: the 'working' message goes at once."""
    return Channel(GraphClient(transport=meta.transport), scan_kwargs=scan_kwargs or {"identify": good_identify(), "plan_runner": good_planner()},
                   db=db or MemoryStore(), swiggy=swiggy, notice_delay=notice_delay)


async def settle(channel: Channel, timeout: float = 5.0) -> None:
    """Waits until the channel and the bot have no message or scan task left running."""
    deadline = time.monotonic() + timeout
    while channel.tasks or channel.bot.tasks:
        if time.monotonic() > deadline:
            raise AssertionError("the channel did not settle")
        await asyncio.sleep(0.01)


async def send(channel: Channel, payload: dict) -> None:
    channel.accept(payload)
    await settle(channel)


async def send_while_scanning(channel: Channel, payload: dict) -> None:
    """Like send(), but waits only for the message to be handled, not for a scan task it may have started or that is already running."""
    tasks = channel.accept(payload)
    await asyncio.gather(*tasks)


# ---- fake Swiggy and the login ---------------------------------------------------------------------------------------------

def opt(spin: str, name: str, price: float, size: str = "500 g", available: bool = True, max_qty=None) -> dict:
    return {"spinId": spin, "skuId": f"sku-{spin}", "name": name, "size": size, "price": price, "available": available, "maxQuantity": max_qty,
            "brand": None, "mrp": None, "imageUrl": None}


DEFAULT_CATALOG = {
    "onion": [opt("on1", "Fresh Onion", 40, "1 kg"), opt("on2", "Onion Premium", 30, "500 g"), opt("on3", "Onion Pack", 55, "2 kg"), opt("on4", "Onion Gone", 20, "1 kg", available=False)],
    "tomato": [opt("to1", "Tomato Hybrid", 60, "1 kg"), opt("to2", "Tomato Desi", 45, "500 g")],
}


class FakeSwiggy:
    """Stands in for wa.swiggy_api.SwiggyApi: no network. Records every call (name, token seen, args). Set `.raise_on[name]` to make one fail."""

    def __init__(self, catalog=None) -> None:
        self.calls: list[tuple] = []
        self.addresses_data = [{"id": "addr-home", "label": "Home", "addressLine": "12 MG Road, Bengaluru", "category": "HOME"}]
        self.catalog = DEFAULT_CATALOG if catalog is None else catalog
        self.raise_on: dict[str, Exception] = {}
        self.coupons = {"available": True, "items": [
            {"code": "SAVE20", "title": "Save 20 rupees", "description": "On orders above 99", "applicable": True, "message": None, "terms": []},
            {"code": "NOPE", "title": "Not for this cart", "description": "", "applicable": False, "message": "Add more", "terms": []}]}
        self.delivery_fee = 15.0
        self.discount = 0.0
        self.last_selection: list[dict] = []
        self.orders_data: list[dict] = []
        self.status_data: dict[str, dict] = {}
        self.min_order = 0.0
        self.cod = True           # does Swiggy's payment view list pay on delivery?
        self.image_for: dict[str, str | None] = {}   # spinId -> image link in the cart review (default: https://img.example/<spin>.jpg; None: no link)

    def _enter(self, name, token, *args):
        self.calls.append((name, token, *args))
        if name in self.raise_on:
            raise self.raise_on[name]

    async def addresses(self, token):
        self._enter("addresses", token)
        return {"addresses": self.addresses_data, "defaultId": self.addresses_data[0]["id"] if self.addresses_data else None}

    async def search(self, token, ingredients, address_id, max_options=None):
        self._enter("search", token, list(ingredients), address_id)
        return {"address": {"id": address_id}, "results": [
            {"ingredient": n, "options": [dict(o) for o in self.catalog.get(n.lower(), [])], "note": None if self.catalog.get(n.lower()) else "No match on Instamart"}
            for n in ingredients]}

    def _review(self, address_id):
        by_spin = {o["spinId"]: o for opts in self.catalog.values() for o in opts}
        items = [{"spinId": s["spin_id"], "skuId": s["sku_id"], "name": by_spin[s["spin_id"]]["name"], "variant": by_spin[s["spin_id"]]["size"],
                  "quantity": s["quantity"], "price": by_spin[s["spin_id"]]["price"],
                  "imageUrl": self.image_for.get(s["spin_id"], f"https://img.example/{s['spin_id']}.jpg")} for s in self.last_selection]
        item_total = sum(i["price"] * i["quantity"] for i in items)
        total = item_total + self.delivery_fee - self.discount
        blockers = [f"Instamart's minimum order is ₹{self.min_order:g}."] if item_total < self.min_order else []
        payment = ([{"key": "cod", "type": "cod", "label": "Cash on delivery", "methodId": "Cash"}] if self.cod else []) + [
            {"key": "upi_qr", "type": "upi_qr", "label": "Pay with UPI (scan QR)", "methodId": "UPI_QR"}]
        return {"address": {"id": address_id, "text": "", "label": "Home"}, "payment": {"options": payment}, "items": items, "lineItems": [{"label": "Item total", "value": f"₹{item_total:g}"}, {"label": "Delivery fee", "value": f"₹{self.delivery_fee:g}"}]
                + ([{"label": "Coupon discount", "value": f"-₹{self.discount:g}"}] if self.discount else []),
                "total": f"₹{total:g}", "totalLabel": "To pay", "blockers": blockers, "canCheckout": not blockers, "warning": None}

    async def build_cart(self, token, address_id, selections):
        self._enter("build_cart", token, address_id, [dict(s) for s in selections])
        self.last_selection, self.discount = [dict(s) for s in selections], 0.0
        return {"review": self._review(address_id), "adjustments": [], "coupons": self.coupons}

    async def cart_review(self, token, address_id):
        self._enter("cart_review", token, address_id)
        return self._review(address_id)

    async def active_order_ids(self, token):
        self._enter("active_order_ids", token)
        return [o["orderId"] for o in self.orders_data]

    async def apply_coupon(self, token, address_id, code):
        self._enter("apply_coupon", token, address_id, code)
        self.discount = 20.0
        return {"review": self._review(address_id), "coupon": {"code": code, "title": "Save 20 rupees", "savings": 20.0}, "coupons": self.coupons}

    async def orders(self, token):
        self._enter("orders", token)
        return {"orders": self.orders_data, "hasMore": False}

    async def order_status(self, token, order_id, address_id):
        self._enter("order_status", token, order_id)
        return {"delivery": self.status_data.get(order_id), "tracking": None, "notes": []}

    def names(self) -> list[str]:
        return [c[0] for c in self.calls]


def vault_env(monkeypatch) -> None:
    from cryptography.fernet import Fernet
    monkeypatch.setenv("WA_VAULT_KEYS", Fernet.generate_key().decode())
    monkeypatch.setenv("SECRET_KEY", "test-secret-key")


def make_swiggy_channel(meta: FakeMeta, swiggy: FakeSwiggy | None = None, db: MemoryStore | None = None, **kw) -> Channel:
    """A channel whose database counts as durable (so Swiggy features are on) and whose Swiggy is the fake."""
    return make_channel(meta, db=db or MemoryStore(persistent=True), swiggy=swiggy or FakeSwiggy(), **kw)


def link_of(meta: FakeMeta, to: str = ALICE) -> str:
    """The login link the bot last sent to `to` (a call-to-action message)."""
    for m in reversed(meta.sent):
        if m.get("to") == to and m.get("interactive", {}).get("type") == "cta_url":
            url = m["interactive"]["action"]["parameters"]["url"]
            if "/auth/wa/start" in url:
                return url
    raise AssertionError("no login link was sent")


class _FakeTokenResponse:
    status_code = 200

    def raise_for_status(self):
        return None

    def json(self):
        return {"access_token": "swiggy-access-token-1", "expires_in": 432000}


class FakeSwiggyAuthClient:
    """Replaces httpx.AsyncClient inside wa.auth: the token endpoint answers with a token, nothing leaves the machine."""
    posts: list[dict] = []

    def __init__(self, *a, **kw): ...
    async def __aenter__(self): return self
    async def __aexit__(self, *a): return False

    async def post(self, url, data=None, **kw):
        FakeSwiggyAuthClient.posts.append({"url": url, **(data or {})})
        return _FakeTokenResponse()


# ---- the checkout, faked at the level of instamart's own functions so the REAL guard, hook and compare-and-set run ----------------

class FakeCheckout:
    """Stands in for instamart._checkout_locked / _verify and the active-orders read. No Swiggy session is ever opened.
    `mode`: placed | failed | unknown | partial | pending. `raise_before`: an exception raised before anything is sent (cart_changed, ...).
    `hang`: an event the call waits on after the send (to test a restart or a cancel in flight)."""

    def __init__(self):
        self.calls: list[tuple] = []
        self.mode = "placed"
        self.raise_before = None
        self.order_ids = ["ord-100"]
        self.active: list[str] = []      # what Swiggy lists as active orders
        self.hang = None

    async def locked(self, token, address_id, expected_total, payment_key, run):
        from fridge_to_fork.swiggy_common import _outcome
        self.calls.append((token, address_id, expected_total, payment_key))
        if self.raise_before:
            raise self.raise_before
        run.sent = True
        run.before = set(self.active)
        if self.hang is not None:
            await self.hang.wait()
        o = {"placed": _outcome("placed", "Order placed.", list(self.order_ids), verified=True, total=expected_total),
             "failed": _outcome("failed", "Swiggy couldn't place the order."),
             "unknown": _outcome("unknown", "We couldn't confirm whether the order went through. Check the Swiggy app before trying again."),
             "partial": _outcome("partial", "Only some orders went through (1 of 2). Check the Swiggy app.", list(self.order_ids)),
             "pending": _outcome("pending_payment", "Complete the payment to place your order.", list(self.order_ids))}[self.mode]
        run.outcome = o
        return o

    async def verify(self, token, outcome, before):
        return outcome

    async def list_orders(self, token, active_only=False):
        return {"orders": [{"orderId": i} for i in self.active], "hasMore": False}

    def install(self, monkeypatch):
        from fridge_to_fork import instamart, instamart_orders, swiggy_common

        def no_session(_token):
            raise AssertionError("a test tried to open a real Swiggy session")
        monkeypatch.setattr(instamart, "_session", no_session)
        monkeypatch.setattr(instamart, "_checkout_locked", self.locked)
        monkeypatch.setattr(instamart, "_verify", self.verify)
        monkeypatch.setattr(instamart_orders, "list_orders", self.list_orders)
        swiggy_common._attempts.clear()
        swiggy_common._inflight.clear()
        return self
