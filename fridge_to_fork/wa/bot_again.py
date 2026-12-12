"""Order again: the recent orders from Swiggy's own list, and a new cart review for the items of the one picked. A mixin of Bot (bot.py).

It only reads the orders list. What it starts is the ordinary flow (address, search, item review, [Build cart]), so nothing is built or
placed until the user says so, and the items are looked up again on Instamart today (a different pack may be picked, shown before building).
"""

from __future__ import annotations

from . import copy
from .state import Session, Step

MAX_AGAIN_ROWS = 5
MAX_AGAIN_ITEMS = 12


class AgainMixin:
    async def _order_again(self, s: Session, _arg: str = "") -> None:
        if not self.swiggy_ready():
            return await self.say(s, copy.NEEDS_PERSISTENCE)
        token = await self.token(s)
        if not token:
            return await self.send_login_link(s, "again")
        listing = await self._call(s, self.swiggy.orders(token), copy.ORDERS_WAIT)
        if listing is None:
            return
        await self._show_again(s, listing.get("orders") or [])

    async def _show_again(self, s: Session, orders: list[dict]) -> None:
        view = []
        for o in orders:
            items = [{"name": copy.clean(i["name"]), "quantity": max(1, min(int(i.get("quantity") or 1), 20))} for i in o.get("items") or [] if copy.clean(i.get("name"))]
            if items:
                view.append({"items": items[:MAX_AGAIN_ITEMS]})
            if len(view) == MAX_AGAIN_ROWS:
                break
        if not view:
            s.step = Step.IDLE
            return await self.say(s, copy.AGAIN_NONE)
        s.order = {"again_view": view}
        s.step = Step.ORDERS
        rows = [(f"again:{i}", self._again_title(v), f"{sum(x['quantity'] for x in v['items'])} items") for i, v in enumerate(view)]
        await self.rows(s, copy.AGAIN_BODY, copy.AGAIN_BUTTON, rows)

    @staticmethod
    def _again_title(view: dict) -> str:
        names = [i["name"] for i in view["items"]]
        return ", ".join(names[:2]) + (f" +{len(names) - 2}" if len(names) > 2 else "")

    async def _start_again(self, s: Session, index: int) -> None:
        view = (s.order.get("again_view") or [])
        if not 0 <= index < len(view):
            return await self.say(s, copy.EXPIRED)
        items = view[index]["items"]
        s.order = {"title": copy.AGAIN_TITLE, "ingredients": [i["name"] for i in items], "qty_hint": {i["name"]: i["quantity"] for i in items}}
        s.chosen = None
        await self._order_entry(s)

    async def _on_again_option(self, s: Session, action: str) -> bool:
        if action == "again" and s.step is Step.ORDERS:
            await self._order_again(s)
        elif action.startswith("again:") and s.step is Step.ORDERS and action[6:].isdigit():
            await self._start_again(s, int(action[6:]))
        else:
            return False
        return True
