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
            self.sent.append(json.loads(request.content))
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


def make_channel(meta: FakeMeta, **scan_kwargs) -> Channel:
    return Channel(GraphClient(transport=meta.transport), scan_kwargs=scan_kwargs or {"identify": good_identify(), "plan_runner": good_planner()})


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
