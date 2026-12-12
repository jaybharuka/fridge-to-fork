"""Adding any grocery item to the cart draft, from a typed phrase or the pantry list. A mixin of Bot (bot.py).

"add ginger garlic paste", "also add 2 milk", "I also need salt" and "add eggs x6" search Instamart with the same search the web app
uses (instamart.search_ingredients, through the facade) and show up to five in-stock results as a list; a tap adds the chosen pack with the
chosen count to the SAME draft the review already uses (a duplicate pack adds to its quantity). Nothing is built in Swiggy until the
existing build step, and nothing here touches ordering or checkout.
"""

from __future__ import annotations

from . import commands, config, copy
from .state import Session, Step

MAX_RESULTS = 5          # rows shown per search (one more row, Never mind, makes six of the list's ten)
SEARCH_DEPTH = 20        # how many variations to ask Swiggy for, so five in-stock ones are found
MAX_LINES = 40           # the web app's cart cap: POST /api/instamart/cart takes at most 40 selections (instamart_routes.Selection list)
MAX_QTY = 20             # and at most 20 of one pack
PANTRY_ROWS = 10


def _slim(o: dict) -> dict:
    return {k: o.get(k) for k in ("spinId", "skuId", "name", "size", "price", "maxQuantity", "available")}


def _describe(o: dict) -> str:
    base = ", ".join(x for x in (copy.clean(o.get("size") or ""), copy.rupees(o.get('price') or 0)) if x)
    brand = copy.clean(o.get("brand") or "")
    both = f"{base}, {brand}" if brand else base
    return both if len(both) <= 72 else base[:72]


class AddMixin:
    # ---- a typed add phrase ---------------------------------------------------------------------------------------------------

    async def _add_typed(self, s: Session, text: str) -> None:
        parsed = commands.parse_add(text)
        if parsed is None or s.step not in (Step.ORDER_ITEMS, Step.ORDER_CART, Step.ORDER_ADD) or not s.order.get("lines"):
            return await self._on_text(s, text)  # not in an order: it is a dish name, exactly as before
        await self._add_search(s, *parsed)

    async def _add_search(self, s: Session, name: str, qty: int, counted: bool = False) -> None:
        """`counted`: the caller already took this search's place in the per-minute limit (the pantry path does, before its address call)."""
        await self._add_search_inner(s, name, qty, counted)
        if s.step is not Step.ORDER_ADD and not s.order.get("lines"):  # the pantry-first path ended with nothing to show: back to the recipe
            s.order, s.step = {}, (Step.RECIPE if s.chosen is not None else Step.IDLE)
            if s.chosen is not None:
                await self._send_next(s, copy.NEXT_BODY)

    async def _add_search_inner(self, s: Session, name: str, qty: int, counted: bool = False) -> None:
        o = s.order
        lines = o.get("lines") or []
        if len(lines) >= MAX_LINES:
            return await self.say(s, copy.ADD_CAP.format(cap=MAX_LINES))
        if not counted and not self._search_allowed(s):
            return await self.say(s, copy.ADD_RATE)
        token = await self.token(s)
        if not token:
            return await self.send_login_link(s, "order")
        found = await self._call(s, self.swiggy.search(token, [name], o["address"]["id"], SEARCH_DEPTH), copy.ADD_SEARCHING.format(name=copy.clean(name)), copy.ADD_FAILED)
        if found is None:
            return None  # _call already said why; the cart is untouched
        options = []
        for result in found.get("results") or []:
            options += [{**_slim(x), "brand": x.get("brand")} for x in result.get("options") or []]
        shown = [i for i, x in enumerate(options) if x["available"]][:MAX_RESULTS]
        self._log(s, f"add search results={len(options)} in_stock={len(shown)}")
        if not options:
            return await self.say(s, copy.ADD_NONE.format(name=copy.clean(name)))
        if not shown:
            return await self.say(s, copy.ADD_ALL_OUT.format(name=copy.clean(name)))
        back = Step.ORDER_CART if o.get("cart") else Step.ORDER_ITEMS
        o["adding"] = {"name": name, "qty": qty, "options": options, "shown": shown, "back": back.value}
        s.step = Step.ORDER_ADD
        await self._send_add_list(s)

    async def _send_add_list(self, s: Session) -> None:
        a = s.order["adding"]
        rows = [(f"addpick:{k}", a["options"][i]["name"], _describe(a["options"][i])) for k, i in enumerate(a["shown"])]
        rows.append(("add_back", copy.ADD_ROW_BACK, ""))
        qty = copy.ADD_PICK_QTY.format(n=a["qty"]) if a["qty"] > 1 else ""
        await self.rows(s, copy.ADD_PICK_BODY.format(name=copy.clean(a["name"]), qty=qty), copy.ADD_BUTTON, rows)

    def _search_allowed(self, s: Session) -> bool:
        """The one per-person limit on Instamart searches started from the chat (typed adds and pantry picks alike)."""
        if self.limiter.check(f"search:{s.key}", config.searches_per_minute(), 60.0):
            return True
        self._log(s, "add search rate limited")
        return False

    # ---- the pick ----------------------------------------------------------------------------------------------------------------

    async def _pick_added(self, s: Session, k: int) -> None:
        o = s.order
        a = o.get("adding")
        if not a or not 0 <= k < len(a["shown"]):
            return await self._reshow(s)
        idx = a["shown"][k]
        option = {x: a["options"][idx].get(x) for x in ("spinId", "skuId", "name", "size", "price", "maxQuantity", "available")}
        cap = min(option.get("maxQuantity") or MAX_QTY, MAX_QTY)
        lines = o["lines"]
        back = Step(a["back"])
        existing = next((l for l in lines if self._pick(l)["spinId"] == option["spinId"]), None)
        if existing is not None:
            existing["qty"] = min(existing["qty"] + a["qty"], cap)
            lead = copy.ADD_BUMPED.format(name=copy.clean(option["name"]), qty=existing["qty"])
        else:
            if len(lines) >= MAX_LINES:
                o.pop("adding", None)
                s.step = back
                await self.say(s, copy.ADD_CAP.format(cap=MAX_LINES))
                return await self._after_edit(s)
            used = {l["ingredient"] for l in lines}
            ingredient, n = a["name"], 2
            while ingredient in used:  # the swap and budget code keys lines by this name
                ingredient, n = f"{a['name']} {n}", n + 1
            lines.append({"ingredient": ingredient, "options": [{x: y.get(x) for x in option} for y in a["options"]], "pick": idx, "qty": min(a["qty"], cap)})
            lead = copy.ADD_ADDED.format(name=copy.clean(option["name"]))
        o.pop("adding", None)
        o["lead"] = lead
        s.step = back
        await self._after_edit(s)

    async def _add_back(self, s: Session) -> None:
        s.order.pop("adding", None)
        s.step = Step.ORDER_CART if s.order.get("cart") else Step.ORDER_ITEMS
        if not s.order.get("lines"):  # the pantry-first path: nothing is in the draft yet
            s.order, s.step = {}, (Step.RECIPE if s.chosen is not None else Step.IDLE)
            await self.say(s, copy.ADD_NEVERMIND)
            return await (self._send_next(s, copy.NEXT_BODY) if s.chosen is not None else self._menu(s))
        await self.say(s, copy.ADD_NEVERMIND)
        await (self._show_cart(s) if s.order.get("cart") else self._show_items(s))

    # ---- the pantry list ---------------------------------------------------------------------------------------------------------

    def _staples(self, s: Session) -> list[str]:
        sug = s.suggestions[s.chosen] if s.chosen is not None and s.chosen < len(s.suggestions) else {}
        seen, out = set(), []
        for r in sug.get("recipe_ingredients") or []:
            name = copy.clean(r.get("name") or "")
            if r.get("is_staple") and name and name.lower() not in seen:
                seen.add(name.lower())
                out.append(name)
        return out

    async def _pantry_menu(self, s: Session, page: int = 0) -> None:
        names = self._staples(s)
        if not names:
            return await self._send_next(s, copy.NEXT_BODY)
        per = PANTRY_ROWS if len(names) <= PANTRY_ROWS else PANTRY_ROWS - 1
        pages = max(1, -(-len(names) // per))
        page %= pages
        chunk = names[page * per:(page + 1) * per]
        s.order = {"pantry": {"names": names, "page": page}}
        s.step = Step.PANTRY
        rows = [(f"pantry:{page * per + i}", n, "") for i, n in enumerate(chunk)]
        if pages > 1:
            rows.append(("pantry_more", copy.PANTRY_MORE, ""))
        await self.rows(s, copy.PANTRY_BODY, copy.PANTRY_BUTTON, rows)

    async def _pantry_pick(self, s: Session, i: int) -> None:
        names = (s.order.get("pantry") or {}).get("names") or []
        if not 0 <= i < len(names):
            return await self._reshow(s)
        if not self._search_allowed(s):  # before the address call and the search of the missing items it would start
            return await self.say(s, copy.ADD_RATE)
        sug = s.suggestions[s.chosen] if s.chosen is not None and s.chosen < len(s.suggestions) else {}
        missing = [copy.clean(m) for m in sug.get("missing_ingredients") or [] if copy.clean(m)]
        s.order = {"title": copy.clean(sug.get("name", "")), "ingredients": missing, "pending_add": {"name": names[i], "qty": 1, "counted": True}}
        s.step = Step.RECIPE
        await self._order_entry(s)

    # ---- pictures on and off -------------------------------------------------------------------------------------------------

    async def _pictures_on(self, s: Session, _arg: str = "") -> None:
        await self._set_pictures(s, True)

    async def _pictures_off(self, s: Session, _arg: str = "") -> None:
        await self._set_pictures(s, False)

    async def _set_pictures(self, s: Session, on: bool) -> None:
        prefs = {k: v for k, v in s.prefs.items() if k != "pictures"}
        s.prefs = prefs if on else {**prefs, "pictures": "off"}
        s.pictures_blocked = False
        await self.db.set_prefs(s.kh, s.prefs)
        await self.say(s, copy.PICS_ON if on else copy.PICS_OFF)

    # ---- option routing ------------------------------------------------------------------------------------------------------------

    async def _on_add_option(self, s: Session, action: str) -> bool:
        if action.startswith("addpick:") and s.step is Step.ORDER_ADD and action[8:].isdigit():
            await self._pick_added(s, int(action[8:]))
        elif action == "add_back" and s.step is Step.ORDER_ADD:
            await self._add_back(s)
        elif action == "pantry" and s.step is Step.RECIPE:
            await self._pantry_menu(s)
        elif action.startswith("pantry:") and s.step is Step.PANTRY and action[7:].isdigit():
            await self._pantry_pick(s, int(action[7:]))
        elif action == "pantry_more" and s.step is Step.PANTRY:
            await self._pantry_menu(s, (s.order.get("pantry") or {}).get("page", 0) + 1)
        else:
            return False
        return True

    async def _reshow_add(self, s: Session) -> bool:
        if s.step is Step.ORDER_ADD and s.order.get("adding"):
            await self._send_add_list(s)
        elif s.step is Step.PANTRY and s.order.get("pantry"):
            await self._pantry_menu(s, s.order["pantry"].get("page", 0))
        else:
            return False
        return True
