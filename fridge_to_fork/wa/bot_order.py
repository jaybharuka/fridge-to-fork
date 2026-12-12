"""Ordering in the chat, as far as a reviewed Swiggy cart and no further: address, Instamart search, item review, the real cart, offers,
a budget check, and read-only order status. A mixin of Bot (bot.py).

THE BOT NEVER PLACES AN ORDER. The only write it can make is swiggy_api.build_cart, which replaces the user's Swiggy cart (clear_cart then
update_cart then get_cart), so it is only called after the user taps Build cart on a message that says so. Everything the user sees about
the cart comes from Swiggy's own answer; nothing is invented. Addresses are shown by label only, never a line or a phone number.
"""

from __future__ import annotations

import asyncio

from .. import budget as budget_rules
from ..swiggy_common import SwiggyError
from . import config, copy
from .bot_pictures import MAX_PICTURES
from .state import Session, Step

MAX_ALTERNATIVES = 3
MAX_QTY = 20
MAX_ORDER_ROWS = 5


def _money(value) -> str:
    """An amount without the rupee sign: whole rupees as '103', paise as '35.70'."""
    if not isinstance(value, (int, float)):
        return str(value)
    return f"{value:.0f}" if float(value).is_integer() else f"{value:.2f}"


def _size(option: dict) -> str:
    return option.get("size") or "its pack"


def _slim_option(o: dict) -> dict:
    return {k: o.get(k) for k in ("spinId", "skuId", "name", "size", "price", "maxQuantity", "available")}


class OrderMixin:
    # ---- the swiggy call wrapper --------------------------------------------------------------------------------------------

    async def _wait_for(self, s: Session, coro, text: str):
        """Awaits `coro`; if it takes longer than a few seconds, says `text` once (a typing indicator covers the short waits)."""
        task = asyncio.ensure_future(coro)
        await self._typing(s)
        done, _ = await asyncio.wait({task}, timeout=self.notice_delay)
        if not done:
            await self.say(s, text)
        return await task

    async def _call(self, s: Session, coro, wait_text: str = "", fail_text: str = ""):
        """One Swiggy call with honest failures. Returns the answer, or None after telling the user what happened."""
        try:
            return await (self._wait_for(s, coro, wait_text) if wait_text else coro)
        except SwiggyError as e:
            if e.code == "auth_required":
                await self.forget_token(s)
                s.resume = "order" if s.order.get("ingredients") else s.resume
                await self.send_login_link(s, s.resume)
                return None
            self._log(s, f"swiggy refused code={e.code}")
            await self.say(s, fail_text or copy.SWIGGY_FAILED.format(message=e.message))
        except asyncio.CancelledError:
            raise
        except Exception as e:  # an outage, a timeout, a protocol error: never a stack trace in the chat
            self._log(s, f"swiggy call failed {type(e).__name__}")
            await self.say(s, fail_text or copy.SWIGGY_OUTAGE)
        return None

    # ---- starting an order --------------------------------------------------------------------------------------------------

    async def _order_from_recipe(self, s: Session) -> None:
        sug = s.suggestions[s.chosen] if s.chosen is not None and s.chosen < len(s.suggestions) else {}
        missing = [copy.clean(m) for m in sug.get("missing_ingredients") or [] if copy.clean(m)]
        if not missing:
            return await self.say(s, copy.ORDER_NOTHING_MISSING)
        s.order = {"title": copy.clean(sug.get("name", "")), "ingredients": missing}
        await self._order_entry(s)

    async def _order_from_saved(self, s: Session) -> None:
        saved = {r["id"]: r for r in await self.db.list_saved(s.kh)}
        row = saved.get(s.order.get("saved_id", ""))
        if row is None:
            return await self.say(s, copy.SAVED_GONE)
        names = [i["name"] for i in row["recipe"].get("ingredients") or [] if not i.get("staple") and i.get("name")]
        s.order = {"title": row["recipe"].get("title", ""), "ingredients": names}
        await self._order_entry(s)

    async def _order_entry(self, s: Session) -> None:
        if not self.swiggy_ready():
            return await self._open_app(s, copy.NEEDS_PERSISTENCE)
        if not await self.token(s):
            return await self.send_login_link(s, "order")
        await self.start_order(s)

    async def start_order(self, s: Session) -> None:
        token = await self.token(s)
        if not token or not (s.order.get("ingredients") or s.order.get("pending_add")):
            return await self.say(s, copy.ORDER_EXPIRED_FLOW)
        listing = await self._call(s, self.swiggy.addresses(token))
        if listing is None:
            return
        addresses = [{"id": a["id"], "label": a.get("label") or "Saved address"} for a in listing.get("addresses") or []]
        if not addresses:
            s.step = Step.RECIPE if s.chosen is not None else Step.IDLE
            return await self.say(s, copy.ORDER_NO_ADDRESS)
        labelled = _numbered_labels(addresses)
        remembered = next((a for a in labelled if a["id"] == s.prefs.get("address_id")), None)
        if len(addresses) == 1:
            return await self._use_address(s, labelled[0])
        s.order["addresses"] = labelled
        s.step = Step.ORDER_ADDRESS
        if remembered:  # asked once, remembered: one tap to carry on, one to pick another
            s.order["remembered"] = remembered["id"]
            return await self.buttons(s, copy.DELIVERING_TO.format(label=copy.clean(remembered["label"])),
                                      [("addr_here", copy.BTN_ORDER_HERE), ("addr_change", copy.BTN_CHANGE_ADDRESS)])
        await self._ask_address(s)

    async def _ask_address(self, s: Session) -> None:
        s.step = Step.ORDER_ADDRESS
        await self.rows(s, copy.ORDER_PICK_ADDRESS, copy.ORDER_ADDRESS_BUTTON, [(f"addr:{i}", a["label"], "") for i, a in enumerate(s.order["addresses"])])

    async def _use_address(self, s: Session, address: dict) -> None:
        if s.prefs.get("address_id") != address["id"]:
            s.prefs = {**s.prefs, "address_id": address["id"]}
            await self.db.set_prefs(s.kh, s.prefs)
        s.order["address"] = {"id": address["id"], "label": address["label"]}
        s.order.pop("addresses", None)
        token = await self.token(s)
        names = s.order.get("ingredients") or []
        found = {"results": []} if not names else await self._call(s, self.swiggy.search(token, names, address["id"]), copy.ORDER_SEARCHING.format(n=len(names)))
        if found is None:
            s.step = Step.RECIPE if s.chosen is not None else Step.IDLE
            return
        lines, missing = [], []
        for result in found.get("results") or []:
            options = [_slim_option(o) for o in (result.get("options") or [])]
            pick = next((i for i, o in enumerate(options) if o["available"]), None)
            if pick is None:
                missing.append(result["ingredient"])
            else:
                hint = (s.order.get("qty_hint") or {}).get(result["ingredient"], 1)
                lines.append({"ingredient": result["ingredient"], "options": options, "pick": pick,
                              "qty": max(1, min(hint, options[pick].get("maxQuantity") or MAX_QTY, MAX_QTY))})
        s.order.update(lines=lines, not_found=missing, cart=None)
        pending = s.order.pop("pending_add", None)
        if pending:  # the pantry list was the way in: show the Instamart choices for that item now
            s.step = Step.ORDER_ITEMS
            return await self._add_search(s, pending["name"], pending["qty"], counted=bool(pending.get("counted")))
        if not lines:
            s.step = Step.RECIPE if s.chosen is not None else Step.IDLE
            return await self.say(s, copy.ORDER_NOTHING_FOUND)
        await self._show_items(s)

    # ---- the picked items, before anything touches the Swiggy cart ---------------------------------------------------------------

    def _pick(self, line: dict) -> dict:
        return line["options"][line["pick"]]

    def _item_text(self, n: int, line: dict) -> str:
        o = self._pick(line)
        fmt = copy.ORDER_ITEM_LINE if o.get("size") else copy.ORDER_ITEM_LINE_NOSIZE
        return fmt.format(n=n, name=copy.clean(o["name"]), size=copy.clean(o.get("size") or ""), qty=line["qty"], price=_money(round((o.get("price") or 0) * line["qty"], 2)))

    async def _show_items(self, s: Session) -> None:
        o = s.order
        s.step = Step.ORDER_ITEMS
        text = [o.pop("lead"), ""] if o.get("lead") else []
        text += [copy.ORDER_ITEMS_HEAD.format(name=o.get("title", ""), label=o["address"]["label"])]
        text += [self._item_text(n, line) for n, line in enumerate(o["lines"], 1)]
        if o.get("not_found"):
            text.append(copy.ORDER_NOT_FOUND.format(items=copy.join_names(o["not_found"])))
        total = sum((self._pick(l).get("price") or 0) * l["qty"] for l in o["lines"])
        text += [copy.ORDER_SUBTOTAL.format(total=_money(round(total, 2))), copy.PIC_POWERED, "", copy.ORDER_BUILD_ASK]
        await self._send_screen(s, text, [("build", copy.ORDER_BTN_BUILD), ("edit", copy.ORDER_BTN_EDIT), ("order_cancel", copy.ORDER_BTN_CANCEL)])

    async def _send_screen(self, s: Session, lines: list[str], options: list[tuple[str, str]]) -> None:
        """One message when it fits on reply buttons (1,024 characters), else the text first and the buttons under a short question."""
        text = "\n".join(lines)
        if len(text) <= 1000:
            return await self.buttons(s, text, options)
        question = lines[-1] if lines and len(lines[-1]) <= 300 and lines[-1] else copy.CART_NEXT_BODY
        await self.say(s, "\n".join(lines[:-1]) if question == lines[-1] else text)
        await self.buttons(s, question, options)

    # ---- the real Swiggy cart ----------------------------------------------------------------------------------------------

    async def _build(self, s: Session, updating: bool = False) -> None:
        o = s.order
        token = await self.token(s)
        if not token:
            return await self.send_login_link(s, "order")
        selection = [{"spin_id": self._pick(l)["spinId"], "sku_id": self._pick(l)["skuId"], "quantity": l["qty"]} for l in o["lines"]]
        result = await self._call(s, self.swiggy.build_cart(token, o["address"]["id"], selection), copy.ORDER_UPDATING if updating else copy.ORDER_BUILDING)
        if result is None:
            o.pop("lead", None)
            s.step = Step.ORDER_ITEMS if not updating else Step.ORDER_CART
            return
        self._store_cart(o, result.get("review") or {}, list(result.get("adjustments") or []), result.get("coupons"))
        await self._show_cart(s, pictures=not updating)

    @staticmethod
    def _store_cart(o: dict, review: dict, adjustments: list, coupons: dict | None) -> None:
        """What is kept of Swiggy's cart review: what is shown, plus its payment choices (kinds and keys only, never method ids)."""
        o["cart"] = {
            "items": [{k: i.get(k) for k in ("spinId", "name", "variant", "quantity", "price", "imageUrl")} for i in review.get("items") or []],
            "bill": [{"label": li.get("label"), "value": li.get("value")} for li in review.get("lineItems") or []],
            "total": review.get("total"), "total_label": review.get("totalLabel") or "To pay", "blockers": list(review.get("blockers") or []),
            "can_checkout": bool(review.get("canCheckout")), "warning": review.get("warning"),
            "adjustments": adjustments, "coupons": coupons or {"available": False, "items": []},
            "payment": [{"key": p.get("key"), "type": p.get("type")} for p in (review.get("payment") or {}).get("options") or [] if p.get("key")],
        }

    async def _show_cart(self, s: Session, pictures: bool = False) -> None:
        """The cart as Swiggy holds it, then what can be done with it: one message with buttons."""
        o, cart = s.order, s.order["cart"]
        s.step = Step.ORDER_CART
        shown = 0
        if pictures and self._wants_pictures(s):
            shown = await self._send_pictures(s, cart["items"])  # strictly before the review, which always goes last
        status = budget_rules.budget_status(cart.get("total"), str(s.prefs.get("budget") or ""))
        gate = await self._order_gate(s, cart)
        text = [o.pop("lead")] + [""] if o.get("lead") else []
        text.append(copy.CART_HEAD.format(label=copy.clean(o["address"]["label"])))
        text += [copy.CART_ITEM_LINE.format(n=n, name=copy.clean(i["name"] + (f" ({i['variant']})" if i.get("variant") else "")), qty=i["quantity"],
                                            price=copy.rupees(round((i.get("price") or 0) * i["quantity"], 2))) for n, i in enumerate(cart["items"], 1)]
        text += [copy.CART_ADJUST.format(text=copy.clean(a)) for a in cart["adjustments"]]
        total_label = copy.bill_label(cart.get("total_label") or "To pay")
        text += [copy.CART_BILL_LINE.format(label=copy.bill_label(b["label"]), value=copy.rupees(b["value"])) for b in cart["bill"]
                 if b.get("label") and b.get("value") is not None and copy.bill_label(b["label"]).lower() != total_label.lower()]
        if cart.get("total") is not None:
            text.append(copy.CART_TOTAL.format(label=total_label, total=copy.rupees(cart["total"])))
        if status:
            text.append(copy.BUDGET_OVER.format(diff=_money(status["difference"]), budget=_money(status["budget"])) if status["over"]
                        else copy.BUDGET_UNDER.format(budget=_money(status["budget"])))
        text += [copy.CART_BLOCKED.format(text=copy.clean(b)) for b in cart["blockers"]]
        if cart.get("warning"):
            text.append(copy.CART_BLOCKED.format(text=copy.clean(cart["warning"])))
        if shown and len(cart["items"]) > MAX_PICTURES:
            text.append(copy.PIC_MORE.format(shown=MAX_PICTURES, n=len(cart["items"]) - MAX_PICTURES))
        text += [copy.PIC_POWERED, "", self._footer(gate, cart)]
        options = ([("place", copy.BTN_PLACE)] if not gate else []) + [("pay_swiggy", copy.BTN_PAY_SWIGGY), ("edit", copy.BTN_EDIT_ITEMS)]
        await self._send_screen(s, text, options)
        if gate == "over_cap":  # the over-limit message names Swiggy as the place to pay: give it the button that goes there
            await self._send_open_swiggy(s, copy.OPEN_INSTAMART_BODY_CAP)

    # ---- editing: change, remove, quantity ---------------------------------------------------------------------------------

    def _editing(self, s: Session) -> bool:
        return s.step in (Step.ORDER_ITEMS, Step.ORDER_CART, Step.ORDER_EDIT, Step.ORDER_ITEM, Step.ORDER_QTY) and bool(s.order.get("lines"))

    async def _line_for(self, s: Session, arg: str) -> int | None:
        word = arg.split()[0] if arg.split() else ""
        n = int(word) if word.isdigit() else 0
        if not 1 <= n <= len(s.order["lines"]):
            await self.say(s, copy.EDIT_BAD_NUMBER.format(n=word or "?"))
            return None
        return n - 1

    async def _after_edit(self, s: Session) -> None:
        if s.order.get("cart"):
            await self._build(s, updating=True)
        else:
            await self._show_items(s)

    async def _edit_change(self, s: Session, arg: str) -> None:
        if not self._editing(s):
            return await self.say(s, copy.ASK_PHOTO_FIRST)
        i = await self._line_for(s, arg)
        if i is None:
            return
        line = s.order["lines"][i]
        others = [(j, o) for j, o in enumerate(line["options"]) if j != line["pick"] and o["available"]][:MAX_ALTERNATIVES]
        if not others:
            return await self.say(s, copy.CHANGE_NONE)
        s.order["changing"] = i
        rows = [(f"alt:{j}", o["name"], f"{o.get('size') or ''} ₹{_money(o.get('price'))}".strip()) for j, o in others]
        await self.rows(s, copy.CHANGE_BODY.format(name=copy.clean(line["ingredient"])), copy.CHANGE_BUTTON, rows)

    async def _edit_remove(self, s: Session, arg: str) -> None:
        if not self._editing(s):
            return await self.say(s, copy.ASK_PHOTO_FIRST)
        i = await self._line_for(s, arg)
        if i is None:
            return
        del s.order["lines"][i]
        if not s.order["lines"]:
            s.order, s.step = {}, Step.IDLE
            return await self.say(s, copy.EDIT_NOTHING_LEFT)
        await self._after_edit(s)

    async def _edit_qty(self, s: Session, arg: str) -> None:
        if not self._editing(s):
            return await self.say(s, copy.ASK_PHOTO_FIRST)
        parts = arg.split()
        if len(parts) != 2 or not parts[1].isdigit() or not parts[0].isdigit():
            return await self.say(s, copy.EDIT_BAD_QTY)
        i = await self._line_for(s, parts[0])
        if i is None:
            return
        cap = min(self._pick(s.order["lines"][i]).get("maxQuantity") or MAX_QTY, MAX_QTY)
        qty = int(parts[1])
        if not 1 <= qty <= cap:
            return await self.say(s, copy.EDIT_BAD_QTY_RANGE.format(max=cap))
        s.order["lines"][i]["qty"] = qty
        await self._after_edit(s)

    async def _budget_swaps(self, s: Session) -> list[dict]:
        return self._swaps(s)

    def _swaps(self, s: Session) -> list[dict]:
        o = s.order
        cart_items = [{"spinId": i["spinId"], "quantity": i["quantity"]} for i in (o.get("cart") or {}).get("items") or []]
        results = [{"ingredient": l["ingredient"], "options": l["options"]} for l in o.get("lines") or []]
        choices = {l["ingredient"]: {"spinId": self._pick(l)["spinId"], "quantity": l["qty"]} for l in o.get("lines") or []}
        return budget_rules.cheaper_options(cart_items, results, choices)

    # ---- offers and swaps ---------------------------------------------------------------------------------------------------

    async def _show_offers(self, s: Session) -> None:
        offers = s.order["cart"]["coupons"]
        if not offers.get("available"):
            return await self.say(s, copy.OFFERS_UNAVAILABLE)
        usable = [c for c in offers.get("items") or [] if c.get("applicable")][:10]
        if not usable:
            return await self.say(s, copy.OFFERS_NONE_FOR_CART)
        s.order["offer_codes"] = [c["code"] for c in usable]
        s.step = Step.ORDER_OFFERS
        await self.rows(s, copy.OFFERS_BODY, copy.OFFERS_BUTTON, [(f"offer:{i}", c.get("title") or c["code"], c.get("description") or "") for i, c in enumerate(usable)])

    async def _apply_offer(self, s: Session, index: int) -> None:
        codes = s.order.get("offer_codes") or []
        if index >= len(codes):
            return await self._show_cart(s)
        o = s.order
        token = await self.token(s)
        title = next((c.get("title") for c in s.order["cart"]["coupons"]["items"] if c["code"] == codes[index]), codes[index])
        result = await self._call(s, self.swiggy.apply_coupon(token, s.order["address"]["id"], codes[index]), copy.ORDER_UPDATING)
        if result is None:
            s.step = Step.ORDER_CART
            return
        review = result.get("review") or {}
        cart = s.order["cart"]
        cart.update(total=review.get("total"), bill=[{"label": li.get("label"), "value": li.get("value")} for li in review.get("lineItems") or []],
                    coupons=result.get("coupons") or cart["coupons"], blockers=list(review.get("blockers") or []), can_checkout=bool(review.get("canCheckout")))
        savings = (result.get("coupon") or {}).get("savings")
        cart["total"] = review.get("total") if review.get("total") is not None else cart.get("total")
        o["lead"] = copy.OFFER_APPLIED.format(title=copy.clean(title), saving=copy.OFFER_SAVING.format(amount=_money(savings)) if savings else "",
                                              total=copy.rupees(review.get("total"))).replace("  ", " ")
        await self._show_cart(s)

    async def _show_swaps(self, s: Session) -> None:
        swaps = self._swaps(s)[:10]
        if not swaps:
            return await self.say(s, copy.SWAPS_NONE)
        s.order["swap_view"] = [{"ingredient": w["ingredient"], "to": w["to"]["spinId"], "quantity": w["quantity"]} for w in swaps]
        s.step = Step.ORDER_SWAPS
        await self.rows(s, copy.SWAPS_BODY, copy.SWAPS_BUTTON, [(f"swap:{i}", w["to"]["name"], copy.SWAP_ROW.format(to_size=_size(w["to"]), from_size=_size(w["from"]), saving=_money(w["saving"]))) for i, w in enumerate(swaps)])

    async def _apply_swap(self, s: Session, index: int) -> None:
        view = s.order.get("swap_view") or []
        if index >= len(view):
            return await self._show_cart(s)
        line = next((l for l in s.order["lines"] if l["ingredient"] == view[index]["ingredient"]), None)
        j = next((k for k, o in enumerate(line["options"]) if o["spinId"] == view[index]["to"]), None) if line else None
        if line is None or j is None:
            return await self._show_cart(s)
        before = self._pick(line)
        line["pick"] = j
        line["qty"] = view[index]["quantity"]  # as the web app does: ask for exactly what the cart held, not what was first typed (Swiggy may have capped it)
        after = line["options"][j]
        s.order["lead"] = copy.SWAP_DONE.format(from_name=copy.clean(before["name"]), to_name=copy.clean(after["name"]), qty=line["qty"],
                                                from_size=_size(before), to_size=_size(after))
        await self._build(s, updating=True)

    # ---- the order screens' options -----------------------------------------------------------------------------------------

    async def _on_order_option(self, s: Session, action: str) -> bool:
        if action == "order" and s.step is Step.RECIPE:
            await self._order_from_recipe(s)
        elif action == "saved_order" and s.step is Step.SAVED_RECIPE:
            await self._order_from_saved(s)
        elif action.startswith("addr:") and s.step is Step.ORDER_ADDRESS and action[5:].isdigit() and int(action[5:]) < len(s.order.get("addresses") or []):
            await self._use_address(s, s.order["addresses"][int(action[5:])])
        elif action == "addr_here" and s.step is Step.ORDER_ADDRESS and s.order.get("remembered"):
            chosen = next((a for a in s.order.get("addresses") or [] if a["id"] == s.order["remembered"]), None)
            await (self._use_address(s, chosen) if chosen else self._ask_address(s))
        elif action == "addr_change" and s.step is Step.ORDER_ADDRESS and s.order.get("addresses"):
            await self._ask_address(s)
        elif action == "build" and s.step is Step.ORDER_ITEMS and s.order.get("lines"):
            await self._build(s)
        elif action == "order_cancel" and s.step is Step.ORDER_ITEMS:
            s.order, s.step, s.offered = {}, Step.IDLE, set()
            await self.say(s, copy.ORDER_CANCELLED)
        elif action == "offers" and s.step in (Step.ORDER_CART, Step.ORDER_EDIT):
            await self._show_offers(s)
        elif action.startswith("offer:") and s.step is Step.ORDER_OFFERS and action[6:].isdigit():
            await self._apply_offer(s, int(action[6:]))
        elif action == "swaps" and s.step in (Step.ORDER_CART, Step.ORDER_EDIT):
            await self._show_swaps(s)
        elif action.startswith("swap:") and s.step is Step.ORDER_SWAPS and action[5:].isdigit():
            await self._apply_swap(s, int(action[5:]))
        elif action.startswith("alt:") and s.step in (Step.ORDER_ITEMS, Step.ORDER_CART, Step.ORDER_ITEM) and action[4:].isdigit() and "changing" in s.order:
            line = s.order["lines"][s.order.pop("changing")]
            if int(action[4:]) < len(line["options"]):
                line["pick"] = int(action[4:])
            await self._after_edit(s)
        elif action == "order_done" and s.step in (Step.ORDER_CART, Step.ORDER_PLACED):
            s.order, s.step, s.offered = {}, Step.IDLE, set()
            await self.say(s, copy.HELP_LATER)
        else:
            return False
        return True

    async def _reshow_order(self, s: Session) -> bool:
        if s.step is Step.ORDER_ITEMS and s.order.get("lines"):
            await self._show_items(s)
        elif s.step is Step.ORDER_CART and s.order.get("cart"):
            await self._show_cart(s)
        elif s.step is Step.ORDER_ADDRESS and s.order.get("addresses"):
            await self._ask_address(s)
        elif s.step is Step.ORDER_OFFERS and s.order.get("cart"):
            await self._show_offers(s)
        elif s.step is Step.ORDER_SWAPS and s.order.get("cart"):
            await self._show_swaps(s)
        elif s.step is Step.ORDERS:
            await self._my_orders(s)
        else:
            return False
        return True

    async def _open_app(self, s: Session, body: str) -> None:
        url = config.app_base_url()
        if not url:
            return await self.say(s, copy.ORDER_NO_LINK)
        await self._try(s, self.graph.send_link_button(self._to(s), body, copy.ORDER_LINK_BUTTON, url))

    async def _change_address(self, s: Session, _arg: str = "") -> None:
        if not self.swiggy_ready() or not await self.token(s):
            return await self.say(s, copy.NOT_CONNECTED)
        s.prefs = {k: v for k, v in s.prefs.items() if k != "address_id"}
        await self.db.set_prefs(s.kh, s.prefs)
        if s.order.get("ingredients"):
            s.order.pop("cart", None)
            return await self.start_order(s)
        await self.say(s, copy.ADDRESS_FORGOTTEN)

    # ---- my orders (read-only) ----------------------------------------------------------------------------------------------

    async def _my_orders(self, s: Session, _arg: str = "") -> None:
        if not self.swiggy_ready():
            return await self.say(s, copy.NEEDS_PERSISTENCE)
        token = await self.token(s)
        if not token:
            return await self.send_login_link(s, "orders")
        listing = await self._call(s, self.swiggy.orders(token), copy.ORDERS_WAIT)
        if listing is None:
            return
        orders = (listing.get("orders") or [])[:MAX_ORDER_ROWS]
        if not orders:
            s.step = Step.IDLE
            return await self.say(s, copy.ORDERS_NONE)
        statuses = await asyncio.gather(*(self._order_state(token, o) for o in orders))
        lines = [copy.ORDERS_HEAD]
        for n, (o, status) in enumerate(zip(orders, statuses), 1):
            names = [copy.clean(i["name"]) for i in o.get("items") or [] if i.get("name")]
            items = ", ".join(names[:2]) + (f" and {len(names) - 2} more" if len(names) > 2 else "") or "Order"
            lines.append(copy.ORDER_ROW.format(n=n, items=items, status=status))
        lines.append(copy.ORDERS_NOTE)
        s.order = {}
        s.step = Step.ORDERS
        s.order["again_view"] = [{"items": [{"name": copy.clean(i["name"]), "quantity": max(1, min(int(i.get("quantity") or 1), 20))} for i in o.get("items") or [] if copy.clean(i.get("name"))]}
                                 for o in orders if o.get("items")]
        await self.buttons(s, "\n".join(lines), [("again", copy.BTN_ORDER_AGAIN)])

    async def _order_state(self, token: str, order: dict) -> str:
        """Swiggy's own words for where an order is: the delivery status text, minutes left or its estimate, delivered or cancelled. No invented steps."""
        try:
            info = await self.swiggy.order_status(token, order["orderId"], order.get("addressId"))
        except Exception:  # one order's status failing must not hide the list
            info = {}
        d = info.get("delivery") or {}
        if d.get("delivered"):
            return "delivered"
        if d.get("cancelled"):
            return "cancelled"
        text = d.get("statusText") or (order.get("status") or "").replace("_", " ").lower() or "status unknown"
        if d.get("minutesLeft") is not None:
            return f"{text}, about {d['minutesLeft']} min left"
        return f"{text}, {d['etaText']}" if d.get("etaText") else text


def _numbered_labels(addresses: list[dict]) -> list[dict]:
    """Two addresses can share a label ("Home" twice): number the repeats so the list rows are tell-apart-able."""
    seen: dict[str, int] = {}
    counts = {a["label"]: sum(1 for b in addresses if b["label"] == a["label"]) for a in addresses}
    out = []
    for a in addresses:
        seen[a["label"]] = seen.get(a["label"], 0) + 1
        out.append({**a, "label": f"{a['label']} {seen[a['label']]}" if counts[a["label"]] > 1 else a["label"]})
    return out
