"""Placing a pay-on-delivery order from the chat. A mixin of Bot (bot.py).

[Place order] opens a confirm step, never an order. The confirm step is a staged attempt row (ordering.py, store.py): its review id is in
the button id, it works once, it expires in 10 minutes, and it belongs to one person. [Confirm and order] (or the text CONFIRM <total>
while that step is on screen) is the only thing that runs a checkout, and only _confirmed_order below calls Ordering.execute. A bare
"yes" or "ok" never does. Prepaid payment is not done here: [Pay in Swiggy] hands the user to the Swiggy app, where the cart already is.
"""

from __future__ import annotations

import asyncio
import secrets
from datetime import timedelta

from .. import budget as budget_rules
from . import config, copy
from .state import Session, Step
from .store import CONFIRM_TTL

ETA_TIMEOUT = 6.0


def _cod_option(payment: list[dict]) -> dict | None:
    """Pay on delivery, found the same way the web order sheet finds it: the option whose type is cod in Swiggy's own payment view."""
    return next((o for o in payment or [] if o.get("type") == "cod"), None)


def _amount(total) -> float | None:
    return budget_rules.parse_rupees(str(total)) if total is not None else None


class PlaceMixin:
    # ---- is ordering on offer for this cart? ------------------------------------------------------------------------------------

    async def _order_gate(self, s: Session, cart: dict) -> str:
        """'' when [Place order] may be offered for this cart, else the reason: off, blocked, no_cod, over_cap, daily."""
        if not cart.get("can_checkout"):
            return "blocked"
        if not config.ordering_enabled():
            return "off"
        if _cod_option(cart.get("payment")) is None:
            return "no_cod"
        amount = _amount(cart.get("total"))
        if amount is None or amount > config.max_order_value():
            return "over_cap"
        since = self.db.clock() - timedelta(hours=24)
        if await self.db.count_orders_since(s.kh, since) >= config.max_orders_per_day():
            return "daily"
        return ""

    def _footer(self, gate: str, cart: dict) -> str:
        return {
            "": copy.CART_FOOT_COD, "off": copy.CART_FOOT_READY, "blocked": copy.CART_FOOT_NOT_READY, "no_cod": copy.CART_FOOT_NO_COD,
            "over_cap": copy.CART_FOOT_OVER_CAP.format(cap=config.max_order_value()), "daily": copy.CART_FOOT_DAILY,
        }[gate]

    # ---- [Pay in Swiggy] -------------------------------------------------------------------------------------------------------

    async def _pay_in_swiggy(self, s: Session) -> None:
        # Swiggy offers no link to a cart (checked: the tools have none), so there is nothing to link to, and none is invented.
        s.order, s.step, s.offered = {}, Step.IDLE, set()
        await self.say(s, copy.PAY_IN_SWIGGY)

    # ---- [Place order]: a review and a confirm step, no order ---------------------------------------------------------------

    async def _place_order(self, s: Session) -> None:
        o = s.order
        if not config.ordering_enabled():
            await self.say(s, copy.ORDERING_OFF)
            return await self._show_cart(s)
        token = await self.token(s)
        if not token:
            return await self.send_login_link(s, "order")
        if await self._still_blocked(s, token):
            return await self._show_cart(s)
        review = await self._call(s, self.swiggy.cart_review(token, o["address"]["id"]), copy.ORDER_CHECKING)
        if review is None:
            return
        self._store_cart(o, review, o["cart"].get("adjustments") or [], o["cart"].get("coupons"))  # what Swiggy holds right now
        gate = await self._order_gate(s, o["cart"])
        if gate:
            await self.say(s, {"off": copy.ORDERING_OFF, "blocked": copy.ORDER_BLOCKED_CART.format(reason=copy.clean((o["cart"]["blockers"] or [""])[0])),
                               "no_cod": copy.ORDER_NO_COD, "over_cap": copy.ORDER_OVER_CAP.format(cap=config.max_order_value()),
                               "daily": copy.ORDER_DAILY_CAP}[gate])
            return await self._show_cart(s)
        cod = _cod_option(o["cart"]["payment"])
        review_id = secrets.token_urlsafe(12)
        total = o["cart"]["total"]
        await self.db.stage_attempt(s.kh, review_id, {"total": total, "address_id": o["address"]["id"], "payment_key": cod["key"]},
                                    self.db.clock() + CONFIRM_TTL)
        o["confirm"] = {"review_id": review_id, "total": total}
        await self._send_confirm(s)

    async def _send_confirm(self, s: Session) -> None:
        o = s.order
        cart, c = o["cart"], o["confirm"]
        s.step = Step.ORDER_CONFIRM
        lines = [copy.CONFIRM_HEAD]
        lines += [copy.CART_ITEM_LINE.format(n=n, name=copy.clean(i["name"] + (f" ({i['variant']})" if i.get("variant") else "")), qty=i["quantity"],
                                             price=copy.rupees(round((i.get("price") or 0) * i["quantity"], 2))) for n, i in enumerate(cart["items"], 1)]
        lines += ["", copy.CONFIRM_LINE_DELIVER.format(label=copy.clean(o["address"]["label"])), copy.CONFIRM_LINE_PAY,
                  copy.CART_TOTAL.format(label=cart.get("total_label") or "To pay", total=copy.rupees(c["total"])), "", copy.CONFIRM_ASK]
        text = "\n".join(lines)
        options = [(f"confirm:{c['review_id']}", copy.BTN_CONFIRM), ("confirm_cancel", copy.BTN_CONFIRM_CANCEL)]
        if len(text) > 1000:  # a long cart: the details as text, the question on the buttons
            await self.say(s, "\n".join(lines[:-2]))
            text = copy.CONFIRM_ASK
        await self.buttons(s, text, options)

    async def _cancel_confirm(self, s: Session) -> None:
        review_id = (s.order.get("confirm") or {}).get("review_id")
        if review_id:
            await self.db.cancel_attempt(s.kh, review_id)
        s.order.pop("confirm", None)
        await self.say(s, copy.CONFIRM_CANCELLED)
        await self._show_cart(s)

    async def _drop_confirm(self, s: Session) -> None:
        """Whatever the user does instead of confirming (cancel, start over, a new request): the staged review is dead."""
        review_id = (s.order.get("confirm") or {}).get("review_id")
        if review_id:
            await self.db.cancel_attempt(s.kh, review_id)

    async def _confirm_total_text(self, s: Session, arg: str) -> None:
        """The text fallback, CONFIRM <total>: only while this exact confirm step is on screen, and only with its total."""
        c = s.order.get("confirm") if s.step is Step.ORDER_CONFIRM else None
        if not c:
            return await self.say(s, copy.CONFIRM_NOT_ACTIVE)
        wanted = _amount(c["total"])
        if wanted is None or abs((_amount(arg) or -1) - wanted) > 0.001:
            return await self.say(s, copy.CONFIRM_WRONG_AMOUNT.format(amount=f"{wanted:g}" if wanted is not None else ""))
        await self._confirmed_order(s, c["review_id"])

    async def _say_tap_to_confirm(self, s: Session) -> None:
        """A bare yes, ok or confirm while the confirm step is on screen: never an order."""
        c = s.order.get("confirm") or {}
        await self.say(s, copy.CONFIRM_NEED_TAP.format(amount=f"{_amount(c.get('total')) or 0:g}"))

    # ---- the confirm handler: the only caller of Ordering.execute -----------------------------------------------------------------

    async def _confirmed_order(self, s: Session, review_id: str) -> None:
        c = s.order.get("confirm") or {}
        if s.step is not Step.ORDER_CONFIRM or c.get("review_id") != review_id:
            return await self.say(s, copy.CONFIRM_NOT_ACTIVE)
        token = await self.token(s)
        if not token:
            return await self.send_login_link(s, "order")
        row = await self.db.get_attempt(s.kh, review_id)
        if row is None or row["state"] != "staged":
            s.order.pop("confirm", None)
            return await self._after_refusal(s, "used")
        info = row["info"]
        amount = _amount(info["total"])
        if not config.ordering_enabled() or amount is None or amount > config.max_order_value():  # the switches apply at the moment of ordering too
            await self.db.cancel_attempt(s.kh, review_id)
            s.order.pop("confirm", None)
            await self.say(s, copy.ORDERING_OFF if not config.ordering_enabled() else copy.ORDER_OVER_CAP.format(cap=config.max_order_value()))
            return await self._show_cart(s)
        if await self.db.count_orders_since(s.kh, self.db.clock() - timedelta(hours=24)) >= config.max_orders_per_day():
            await self.db.cancel_attempt(s.kh, review_id)
            s.order.pop("confirm", None)
            await self.say(s, copy.ORDER_DAILY_CAP)
            return await self._show_cart(s)
        s.offered = set()
        placing = self.ordering.execute(self.db, s.kh, token, review_id, info["address_id"], info["total"], info["payment_key"])
        try:
            result = await self._wait_for(s, placing, copy.ORDER_PLACING)
        except asyncio.CancelledError:
            raise
        except Exception as e:  # noqa: BLE001 - after this point a failure cannot say whether Swiggy acted: it is unknown, never "not placed"
            self._log(s, f"ordering failed {type(e).__name__}")
            after = await self.db.get_attempt(s.kh, review_id)
            if after is not None and after["state"] in ("staged", "not_sent"):  # it never reached the send: nothing was ordered
                result = {"kind": "not_sent", "code": None, "message": ""}
            else:
                result = {"kind": "outcome", "outcome": {"status": "unknown", "orderIds": [], "message": copy.UNKNOWN_ORDER}}
        s.order.pop("confirm", None)
        await self._show_result(s, result, info)

    # ---- what happened ---------------------------------------------------------------------------------------------------------

    async def _after_refusal(self, s: Session, why: str) -> None:
        if why == "blocked":
            await self.say(s, copy.CONFIRM_BLOCKED)
            return await self._show_cart(s)
        if why == "expired":
            await self.say(s, copy.CONFIRM_EXPIRED)
            return await self._show_cart(s)
        if why == "used":
            return await self.say(s, copy.CONFIRM_USED)
        await self.say(s, copy.CONFIRM_NOT_ACTIVE)

    async def _show_result(self, s: Session, result: dict, info: dict) -> None:
        kind = result["kind"]
        if kind == "refused":
            return await self._after_refusal(s, result["why"])
        if kind == "not_sent":
            return await self._show_not_sent(s, result)
        outcome = result["outcome"]
        status = outcome["status"]
        if status == "placed":
            return await self._show_placed(s, outcome, info)
        s.step = Step.ORDER_PLACED
        if status == "failed":
            s.order["retryable"] = True  # Swiggy said it did not place the order: a fresh review may be offered
            reason = copy.clean(outcome.get("message") or "")
            return await self.buttons(s, copy.FAILED_ORDER.format(reason=reason).replace("  ", " "), [("pay_swiggy", copy.BTN_PAY_SWIGGY), ("try_again", copy.BTN_TRY_AGAIN)])
        text = copy.PENDING_ORDER if status == "pending_payment" else copy.UNKNOWN_ORDER
        await self.buttons(s, text, [("check_orders", copy.BTN_CHECK_ORDERS)])  # no retry button: the order may exist

    async def _show_not_sent(self, s: Session, result: dict) -> None:
        code = result.get("code")
        if code == "auth_required":
            await self.forget_token(s)
            return await self.send_login_link(s, "order")
        if code == "cart_changed":
            await self.say(s, copy.ORDER_CART_CHANGED)
            return await self._place_order(s)  # the new review, with a new confirm step
        if code == "cart_blocked":
            await self.say(s, copy.ORDER_BLOCKED_CART.format(reason=copy.clean(result.get("message") or "")))
            return await self._show_cart(s)
        if code == "payment_unavailable":
            await self.say(s, copy.ORDER_NO_COD)
            return await self._show_cart(s)
        if code == "checkout_in_progress":
            return await self.say(s, copy.CHECKOUT_BUSY)
        s.step = Step.ORDER_PLACED
        s.order["retryable"] = True
        await self.buttons(s, copy.NOT_SENT_ORDER, [("try_again", copy.BTN_TRY_AGAIN), ("pay_swiggy", copy.BTN_PAY_SWIGGY)])

    async def _show_placed(self, s: Session, outcome: dict, info: dict) -> None:
        ids = list(outcome.get("orderIds") or [])
        token = await self.token(s)
        eta = await self._eta(token, ids, info["address_id"]) if token and ids else ""
        label = copy.PLACED_IDS_MANY if len(ids) > 1 else copy.PLACED_IDS_ONE
        text = copy.PLACED.format(ids=label.format(ids=", ".join(ids)) if ids else "", total=copy.rupees(info["total"]),
                                  eta=copy.PLACED_ETA.format(eta=eta) if eta else "").replace("\n\n", "\n")
        s.step, s.order = Step.ORDER_PLACED, {"placed": {"ids": ids, "address_id": info["address_id"]}}
        await self.buttons(s, text, [("track", copy.BTN_TRACK), ("order_done", copy.BTN_DONE)])
        await self._start_tracking(s, ids, info["address_id"])

    async def _eta(self, token: str, ids: list[str], address_id: str) -> str:
        """Swiggy's own delivery estimate for the order, if it has one yet: minutes left, else its own text. Empty when there is none."""
        try:
            info = await asyncio.wait_for(self.swiggy.order_status(token, ids[0], address_id), ETA_TIMEOUT)
        except Exception:  # noqa: BLE001 - the estimate is a nicety; the order is placed either way
            return ""
        d = info.get("delivery") or {}
        if d.get("minutesLeft") is not None:
            return f"about {d['minutesLeft']} min"
        return str(d.get("etaText") or "")

    async def _start_tracking(self, s: Session, ids: list[str], address_id: str) -> None:
        return None  # order updates in the chat (see bot_track.py when enabled)

    async def _track(self, s: Session) -> None:
        placed = s.order.get("placed") or {}
        token = await self.token(s)
        if not placed.get("ids") or not token:
            return await self.say(s, copy.TRACK_NONE)
        lines = []
        for order_id in placed["ids"][:3]:
            lines.append(copy.TRACK_LINE.format(ids=order_id, status=await self._order_state(token, {"orderId": order_id, "addressId": placed.get("address_id")})))
        await self.buttons(s, "\n".join(lines) + "\n" + copy.ORDERS_NOTE, [("track", copy.BTN_TRACK), ("order_done", copy.BTN_DONE)])

    # ---- an attempt that may or may not have gone through ---------------------------------------------------------------------

    async def _still_blocked(self, s: Session, token: str) -> bool:
        """True (after saying why) while an earlier attempt is in flight or unknown; first tries to settle it from Swiggy's own orders list."""
        verdict = await self.ordering.reconcile(self.db, s.kh, token, self.db.clock())
        if verdict is None:
            return False
        if verdict["state"] == "placed":
            await self.say(s, copy.RECON_PLACED.format(ids=", ".join(verdict["order_ids"])))
            return True  # it was real: no second order on top of it
        if verdict["state"] == "cleared":
            await self.say(s, copy.RECON_CLEARED)
            return False
        await self.say(s, copy.CONFIRM_BLOCKED)
        return True

    # ---- option routing --------------------------------------------------------------------------------------------------------

    async def _on_place_option(self, s: Session, action: str) -> bool:
        if action == "place" and s.step is Step.ORDER_CART:
            await self._place_order(s)
        elif action == "pay_swiggy" and (s.step is Step.ORDER_CART or (s.step is Step.ORDER_PLACED and s.order.get("retryable"))):
            await self._pay_in_swiggy(s)
        elif action.startswith("confirm:") and s.step is Step.ORDER_CONFIRM:
            await self._confirmed_order(s, action[8:])
        elif action == "confirm_cancel" and s.step is Step.ORDER_CONFIRM:
            await self._cancel_confirm(s)
        elif action == "track" and s.step is Step.ORDER_PLACED:
            await self._track(s)
        elif action == "check_orders" and s.step is Step.ORDER_PLACED:
            await self._my_orders(s)
        elif action == "try_again" and s.step is Step.ORDER_PLACED and s.order.get("retryable"):
            await self._try_again(s)
        else:
            return False
        return True

    async def _try_again(self, s: Session) -> None:
        """After a definite non-order: look at the cart again and offer a fresh confirm step. Never reuses the old review."""
        if not s.order.get("lines") and not s.order.get("cart"):
            s.order, s.step = {}, Step.IDLE
            return await self.say(s, copy.ORDER_EXPIRED_FLOW)
        s.order.pop("retryable", None)
        s.step = Step.ORDER_CART
        await self._place_order(s)

    async def _reshow_place(self, s: Session) -> bool:
        """After a restart or a stale tap: show the confirm step again if its review is still live (same review id), else the cart."""
        if s.step is Step.ORDER_CONFIRM:
            c = s.order.get("confirm") or {}
            row = await self.db.get_attempt(s.kh, c.get("review_id", "")) if c else None
            if row and row["state"] == "staged" and row["expires_at"] > self.db.clock():
                await self._send_confirm(s)
            else:
                s.order.pop("confirm", None)
                await self.say(s, copy.CONFIRM_EXPIRED)
                if s.order.get("cart"):
                    await self._show_cart(s)
                else:
                    s.step = Step.IDLE
            return True
        if s.step is Step.ORDER_PLACED:
            await self.say(s, copy.HELP_LATER)
            s.step = Step.IDLE
            return True
        return False
