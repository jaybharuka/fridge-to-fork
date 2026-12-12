"""Editing the picked items with buttons instead of typed commands. A mixin of Bot (bot.py).

[Edit items] lists the items (and, once the cart is built, offers and cheaper options); tapping an item gives [Quantity] [Swap] [Remove].
Everything ends in the same rebuild the typed shortcuts (change 2, remove 2, qty 2 3) use, so there is one way the cart changes.
"""

from __future__ import annotations

from .. import budget as budget_rules
from . import copy
from .state import Session, Step

MAX_EDIT_ITEMS = 7     # the list holds 10 rows: seven items plus offers, cheaper options and back
MAX_QTY_ROWS = 8


class EditMixin:
    def _line_total(self, line: dict) -> str:
        return copy.rupees(round((self._pick(line).get("price") or 0) * line["qty"], 2))

    async def _edit_menu(self, s: Session) -> None:
        o = s.order
        if not o.get("lines"):
            return await self.say(s, copy.EDIT_GONE)
        s.step = Step.ORDER_EDIT
        o.pop("editing", None)
        rows = [(f"item:{i}", f"{i + 1}. {copy.clean(self._pick(l)['name'])}", f"x{l['qty']}: {self._line_total(l)}") for i, l in enumerate(o["lines"][:MAX_EDIT_ITEMS])]
        cart = o.get("cart")
        if cart:
            offers = cart["coupons"]
            if offers.get("available") and any(c.get("applicable") for c in offers.get("items") or []):
                rows.append(("offers", copy.CART_ROW_OFFERS, ""))
            status = budget_rules.budget_status(cart.get("total"), str(s.prefs.get("budget") or ""))
            if status and status["over"] and self._swaps(s):
                rows.append(("swaps", copy.CART_ROW_SWAPS, ""))
        rows.append(("edit_back", copy.EDIT_ROW_BACK, ""))
        await self.rows(s, copy.EDIT_BODY, copy.EDIT_BUTTON, rows)

    async def _open_item(self, s: Session, i: int) -> None:
        lines = s.order.get("lines") or []
        if not 0 <= i < len(lines):
            return await self.say(s, copy.EDIT_GONE)
        s.order["editing"] = i
        s.step = Step.ORDER_ITEM
        line = lines[i]
        o = self._pick(line)
        name = copy.clean(o["name"] + (f" ({o['size']})" if o.get("size") else ""))
        await self.buttons(s, copy.ITEM_BODY.format(name=name, qty=line["qty"], price=self._line_total(line)),
                           [("item_qty", copy.BTN_QTY), ("item_swap", copy.BTN_SWAP), ("item_remove", copy.BTN_REMOVE)])

    async def _ask_qty(self, s: Session) -> None:
        i = s.order.get("editing")
        lines = s.order.get("lines") or []
        if i is None or not 0 <= i < len(lines):
            return await self.say(s, copy.EDIT_GONE)
        line = lines[i]
        unit = self._pick(line).get("price") or 0
        cap = min(self._pick(line).get("maxQuantity") or 20, 20)
        s.step = Step.ORDER_QTY
        body = copy.QTY_BODY.format(name=copy.clean(self._pick(line)["name"])) + (" " + copy.QTY_MORE.format(n=i + 1) if cap > MAX_QTY_ROWS else "")
        await self.rows(s, body, copy.QTY_BUTTON, [(f"qty:{n}", str(n), copy.rupees(round(unit * n, 2))) for n in range(1, min(cap, MAX_QTY_ROWS) + 1)])

    async def _set_qty(self, s: Session, n: int) -> None:
        i = s.order.get("editing")
        lines = s.order.get("lines") or []
        if i is None or not 0 <= i < len(lines):
            return await self.say(s, copy.EDIT_GONE)
        s.order.pop("editing", None)
        lines[i]["qty"] = n
        s.step = Step.ORDER_CART if s.order.get("cart") else Step.ORDER_ITEMS
        await self._after_edit(s)

    async def _edit_back(self, s: Session) -> None:
        s.order.pop("editing", None)
        if s.order.get("cart"):
            return await self._show_cart(s)
        await self._show_items(s)

    async def _on_edit_option(self, s: Session, action: str) -> bool:
        step = s.step
        if action == "edit" and step in (Step.ORDER_ITEMS, Step.ORDER_CART):
            await self._edit_menu(s)
        elif action.startswith("item:") and step is Step.ORDER_EDIT and action[5:].isdigit():
            await self._open_item(s, int(action[5:]))
        elif action == "edit_back" and step is Step.ORDER_EDIT:
            await self._edit_back(s)
        elif action == "item_qty" and step is Step.ORDER_ITEM:
            await self._ask_qty(s)
        elif action == "item_swap" and step is Step.ORDER_ITEM and s.order.get("editing") is not None:
            await self._edit_change(s, str(s.order["editing"] + 1))
        elif action == "item_remove" and step is Step.ORDER_ITEM and s.order.get("editing") is not None:
            i = s.order.pop("editing")
            s.step = Step.ORDER_CART if s.order.get("cart") else Step.ORDER_ITEMS
            await self._edit_remove(s, str(i + 1))
        elif action.startswith("qty:") and step is Step.ORDER_QTY and action[4:].isdigit():
            await self._set_qty(s, int(action[4:]))
        else:
            return False
        return True

    async def _reshow_edit(self, s: Session) -> bool:
        if s.step is Step.ORDER_EDIT:
            await self._edit_menu(s)
        elif s.step is Step.ORDER_ITEM and s.order.get("editing") is not None:
            await self._open_item(s, s.order["editing"])
        elif s.step is Step.ORDER_QTY:
            await self._ask_qty(s)
        else:
            return False
        return True
