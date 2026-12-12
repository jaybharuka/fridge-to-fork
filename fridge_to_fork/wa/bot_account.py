"""The account side of the chat: menu, preferences, saved recipes, Swiggy login and the delete-my-data commands. A mixin of Bot (bot.py)."""

from __future__ import annotations

import secrets

from . import config, copy, vault
from .state import Session, Step

DIETS = ("veg", "jain", "eggless", "none")
SPICES = ("mild", "medium", "hot", "none")


def _clean_prefs(prefs: dict) -> dict:
    return {k: v for k, v in prefs.items() if v not in (None, "", "none")}


class AccountMixin:
    # ---- menu and help ------------------------------------------------------------------------------------------------------

    async def _menu(self, s: Session, _arg: str = "") -> None:
        s.step = Step.MENU
        await self.buttons(s, copy.WELCOME, [("menu:scan", copy.WELCOME_SCAN), ("menu:dish", copy.WELCOME_DISH), ("menu:popular", copy.WELCOME_POPULAR)])

    async def _stop(self, s: Session) -> None:
        """Stop: forget the conversation and the Swiggy token, then say nothing more until they write again."""
        had_token = await self.db.get_token(s.kh) is not None
        await self.db.delete_token(s.kh)
        await self.db.cancel_links(s.kh)
        await self.db.drop_session(s.kh)
        s.dropped = True
        self.store.drop(s.key)
        await self.say(s, copy.STOPPED_DISCONNECTED if had_token else copy.STOPPED)

    # ---- preferences --------------------------------------------------------------------------------------------------------

    def _prefs_text(self, s: Session) -> str:
        p = s.prefs
        budget = f"₹{p['budget']}" if p.get("budget") else copy.PREF_NONE
        body = copy.PREFS_BODY.format(
            diet=copy.DIET_LABELS.get(p.get("diet") or "none", copy.PREF_NONE), spice=copy.SPICE_LABELS.get(p.get("spice") or "none", copy.PREF_NONE),
            servings=self.servings(s), budget=budget,
            pictures="off" if p.get("pictures") == "off" else "on", other="on" if p.get("pictures") == "off" else "off")
        return body + ("" if self.db.persistent else copy.PREFS_NOT_SAVED_HERE)

    async def _prefs_menu(self, s: Session, _arg: str = "") -> None:
        s.step = Step.PREFS
        await self.buttons(s, self._prefs_text(s), [("pref:diet", copy.PREF_BTN_DIET), ("pref:spice", copy.PREF_BTN_SPICE), ("pref:servings", copy.PREF_BTN_SERVINGS)])

    async def _save_prefs(self, s: Session, what: str, value: str) -> None:
        s.prefs = _clean_prefs(s.prefs)
        await self.db.set_prefs(s.kh, s.prefs)
        await self.say(s, copy.PREF_SET.format(what=what, value=value))
        await self._prefs_menu(s)

    async def _set_diet(self, s: Session, arg: str) -> None:
        value = arg.strip().lower()
        if value not in DIETS:
            return await self.say(s, copy.PREF_BAD_CHOICE)
        s.prefs = {**s.prefs, "diet": value}
        await self._save_prefs(s, "Diet", copy.DIET_LABELS[value])

    async def _set_spice(self, s: Session, arg: str) -> None:
        value = arg.strip().lower()
        if value not in SPICES:
            return await self.say(s, copy.PREF_BAD_CHOICE)
        s.prefs = {**s.prefs, "spice": value}
        await self._save_prefs(s, "Spice", copy.SPICE_LABELS[value])

    async def _set_servings(self, s: Session, arg: str) -> None:
        value = arg.strip()
        if not value.isdigit() or not 1 <= int(value) <= 8:
            return await self.say(s, copy.PREF_BAD_SERVINGS)
        s.prefs = {**s.prefs, "servings": int(value)}
        await self._save_prefs(s, "Servings", value)

    async def _budget(self, s: Session, arg: str) -> None:
        text = arg.strip().lower()
        if text in ("none", "off", "clear", "remove", "0"):
            s.prefs = {k: v for k, v in s.prefs.items() if k != "budget"}
            await self.db.set_prefs(s.kh, s.prefs)
            return await self.say(s, copy.BUDGET_CLEARED)
        digits = text.replace(",", "").replace("₹", "").replace("rs", "").strip()
        if not digits.isdigit() or not 1 <= int(digits) <= 100000:
            return await self.say(s, copy.BUDGET_BAD)
        s.prefs = {**s.prefs, "budget": int(digits)}
        await self.db.set_prefs(s.kh, s.prefs)
        await self.say(s, copy.BUDGET_SET.format(amount=int(digits)))

    # ---- saved recipes ------------------------------------------------------------------------------------------------------

    def _recipe_to_save(self, s: Session) -> dict | None:
        if s.chosen is None or s.chosen >= len(s.suggestions):
            return None
        sug = s.suggestions[s.chosen]
        ingredients = [{"name": copy.clean(r.get("name", "")), "quantity": copy.clean(r.get("quantity") or ""), "in_fridge": bool(r.get("found_in_fridge")),
                        "staple": bool(r.get("is_staple"))} for r in sug.get("recipe_ingredients") or []]
        steps = [copy.clean(t) for t in sug.get("cooking_steps") or [] if copy.clean(t)]
        return {"title": copy.clean(sug.get("name", "")), "servings": self.servings(s), "ingredients": ingredients, "steps": steps}

    async def _save_recipe(self, s: Session) -> None:
        recipe = self._recipe_to_save(s)
        if recipe is None:
            return await self.say(s, copy.EXPIRED)
        result = await self.db.add_saved(s.kh, recipe)
        text = {"ok": copy.SAVED_OK, "dup": copy.SAVED_DUP.format(name=recipe["title"]), "full": copy.SAVED_FULL}[result]
        await self.say(s, text)
        await self._send_next(s, copy.NEXT_BODY)

    async def _saved_list(self, s: Session, _arg: str = "") -> None:
        saved = await self.db.list_saved(s.kh)
        if not saved:
            s.step, s.offered = Step.IDLE, set()
            return await self.say(s, copy.SAVED_EMPTY)
        s.step, s.saved_view = Step.SAVED, [r["id"] for r in saved[:10]]
        options = [(f"saved:{i}", r["recipe"].get("title", "Recipe"), copy.SAVED_ROW_DESC.format(
            n=len(r["recipe"].get("ingredients") or []), servings=r["recipe"].get("servings", 2), people=copy.people(r["recipe"].get("servings", 2))))
            for i, r in enumerate(saved[:10])]
        await self.rows(s, copy.SAVED_LIST_BODY, copy.SAVED_LIST_BUTTON, options)

    async def _open_saved(self, s: Session, index: int) -> None:
        saved = {r["id"]: r for r in await self.db.list_saved(s.kh)}
        row = saved.get(s.saved_view[index]) if index < len(s.saved_view) else None
        if row is None:
            await self.say(s, copy.SAVED_GONE)
            return await self._saved_list(s)
        r = row["recipe"]
        s.step, s.order = Step.SAVED_RECIPE, {"saved_index": index, "saved_id": row["id"]}
        lines = [copy.SAVED_HEAD.format(name=r.get("title", ""), servings=r.get("servings", 2), people=copy.people(r.get("servings", 2))), ""]
        lines.append(copy.SAVED_INGREDIENTS.format(items=copy.join_names([f"{i['name']} ({i['quantity']})" if i.get("quantity") else i["name"]
                                                                          for i in r.get("ingredients") or [] if not i.get("staple")])))
        steps = r.get("steps") or []
        if steps:
            lines += ["", copy.STEPS_HEAD, *(f"{n}. {t}" for n, t in enumerate(steps, 1))]
        await self.say(s, "\n".join(lines))
        await self.buttons(s, copy.NEXT_BODY, [("saved_order", copy.SAVED_BTN_ORDER), ("saved_delete", copy.SAVED_BTN_DELETE), ("saved_back", copy.SAVED_BTN_BACK)])

    # ---- delete my data, logout ---------------------------------------------------------------------------------------------

    async def _ask_delete_data(self, s: Session, _arg: str = "") -> None:
        s.step = Step.CONFIRM_DELETE_DATA
        await self.buttons(s, copy.DELETE_DATA_ASK, [("wipe_yes", copy.DELETE_DATA_YES), ("wipe_no", copy.DELETE_DATA_NO)])

    async def _logout(self, s: Session, _arg: str = "") -> None:
        if await self.db.get_token(s.kh) is None:
            return await self.say(s, copy.NOT_CONNECTED)
        await self.db.delete_token(s.kh)
        await self.say(s, copy.LOGGED_OUT)

    # ---- Swiggy login -------------------------------------------------------------------------------------------------------

    def swiggy_ready(self) -> bool:
        """Swiggy features need somewhere durable to keep the token and a key to seal it with."""
        return bool(self.db.persistent and vault.configured())

    async def token(self, s: Session) -> str | None:
        """The user's Swiggy access token if one is stored and still valid, else None (an expired one is deleted)."""
        blob = await self.db.get_token(s.kh)
        opened = vault.unseal_token(blob) if blob else None
        if blob and opened is None:
            await self.db.delete_token(s.kh)
        return opened[0] if opened else None

    async def forget_token(self, s: Session) -> None:
        await self.db.delete_token(s.kh)
        s.prefs = {**s.prefs, "swiggy": "expired"}
        await self.db.set_prefs(s.kh, s.prefs)

    async def send_login_link(self, s: Session, resume: str) -> None:
        base = config.app_base_url()
        if not base.startswith("https://") and not base.startswith("http://localhost"):
            return await self.say(s, copy.LOGIN_NO_LINK)
        token = secrets.token_urlsafe(24)
        await self.db.create_link(vault.digest(token), s.kh, "swiggy_login")
        s.step, s.resume, s.offered = Step.LINK, resume, set()
        body = copy.LOGIN_EXPIRED_BODY if s.prefs.get("swiggy") == "expired" else copy.LOGIN_BODY
        await self._try(s, self.graph.send_link_button(self._to(s), body, copy.LOGIN_BUTTON, f"{base}/auth/wa/start?t={token}"))

    async def _login_command(self, s: Session, _arg: str = "") -> None:
        if not self.swiggy_ready():
            return await self.say(s, copy.NEEDS_PERSISTENCE)
        if await self.token(s):
            return await self.say(s, copy.CODE_OK.split(".")[0] + ".")
        await self.send_login_link(s, "")

    async def _code(self, s: Session, arg: str) -> None:
        if not self.swiggy_ready() or not await self.db.has_pending_code(s.kh):
            if s.step is Step.LINK:
                return await self.say(s, copy.CODE_WAITING)
            return await self._on_text(s, "")  # a six-digit message that is not a code: treated like any other text
        status, payload = await self.db.check_code(s.kh, vault.code_digest(s.kh, arg.strip()))
        if status == "wrong":
            return await self.say(s, copy.CODE_WRONG.format(left=payload, tries="try" if payload == 1 else "tries"))
        if status == "locked":
            s.step, s.resume = Step.IDLE, ""
            return await self.say(s, copy.CODE_LOCKED)
        if status != "ok":
            return await self.say(s, copy.CODE_NONE)
        sealed, expires_at = payload
        await self.db.put_token(s.kh, sealed, expires_at)
        s.prefs = {k: v for k, v in s.prefs.items() if k != "swiggy"}
        await self.db.set_prefs(s.kh, s.prefs)
        resume, s.resume = s.resume, ""
        s.step = Step.IDLE
        await self.say(s, copy.CODE_OK)
        if resume == "order" and s.chosen is not None:
            await self.start_order(s)
        elif resume == "orders":
            await self._my_orders(s)

    # ---- the options this mixin owns ----------------------------------------------------------------------------------------

    async def _on_account_option(self, s: Session, action: str) -> bool:
        if action == "save" and s.step is Step.RECIPE:
            await self._save_recipe(s)
        elif action.startswith("pop:") and s.step is Step.MENU and action[4:].isdigit() and int(action[4:]) < len(copy.POPULAR_DISHES):
            await self._pick_popular(s, int(action[4:]))
        elif action.startswith("menu:") and s.step is Step.MENU:
            await self._on_menu_row(s, action[5:])
        elif action.startswith("pref:") and s.step is Step.PREFS:
            await self._pref_picker(s, action[5:])
        elif action.startswith("diet:") and s.step is Step.PREFS:
            await self._set_diet(s, action[5:])
        elif action.startswith("spice:") and s.step is Step.PREFS:
            await self._set_spice(s, action[6:])
        elif action.startswith("serv:") and s.step is Step.PREFS:
            await self._set_servings(s, action[5:])
        elif action.startswith("saved:") and s.step is Step.SAVED and action[6:].isdigit():
            await self._open_saved(s, int(action[6:]))
        elif action == "saved_back" and s.step is Step.SAVED_RECIPE:
            await self._saved_list(s)
        elif action == "saved_delete" and s.step is Step.SAVED_RECIPE:
            s.step = Step.CONFIRM_DELETE
            await self.buttons(s, copy.SAVED_DELETE_ASK.format(name=await self._open_title(s)), [("delete_yes", copy.SAVED_DELETE_YES), ("delete_no", copy.SAVED_DELETE_NO)])
        elif action == "delete_yes" and s.step is Step.CONFIRM_DELETE:
            await self.db.delete_saved(s.kh, s.order.get("saved_id", ""))
            s.order = {}
            await self.say(s, copy.SAVED_DELETED)
            await self._saved_list(s)
        elif action == "delete_no" and s.step is Step.CONFIRM_DELETE:
            await self._saved_list(s)
        elif action == "wipe_yes" and s.step is Step.CONFIRM_DELETE_DATA:
            await self.db.delete_user(s.kh)
            s.dropped = True
            self.store.drop(s.key)
            await self.say(s, copy.DELETE_DATA_DONE)
        elif action == "wipe_no" and s.step is Step.CONFIRM_DELETE_DATA:
            s.step, s.offered = Step.IDLE, set()
            await self.say(s, copy.DELETE_DATA_KEPT)
        else:
            return False
        return True

    async def _open_title(self, s: Session) -> str:
        saved = {r["id"]: r for r in await self.db.list_saved(s.kh)}
        row = saved.get(s.order.get("saved_id", ""))
        return row["recipe"].get("title", "this recipe") if row else "this recipe"

    async def _on_menu_row(self, s: Session, key: str) -> None:
        s.step, s.offered = Step.IDLE, set()
        if key == "scan":
            return await self.say(s, copy.MENU_SCAN)
        if key == "dish":
            return await self.say(s, copy.MENU_DISH)
        if key == "saved":
            return await self._saved_list(s)
        if key == "prefs":
            return await self._prefs_menu(s)
        if key == "orders":
            return await self._my_orders(s)
        if key == "popular":
            return await self._popular(s)
        await self.say(s, copy.HELP)

    async def _menu_scan(self, s: Session, _arg: str = "") -> None:
        await self._on_menu_row(s, "scan")

    async def _menu_dish(self, s: Session, _arg: str = "") -> None:
        await self._on_menu_row(s, "dish")

    async def _popular_cmd(self, s: Session, _arg: str = "") -> None:
        await self._on_menu_row(s, "popular")

    async def _popular(self, s: Session) -> None:
        s.step = Step.MENU
        await self.rows(s, copy.POPULAR_BODY, copy.POPULAR_BUTTON, [(f"pop:{i}", name, tag) for i, (name, tag) in enumerate(copy.POPULAR_DISHES)])

    async def _pick_popular(self, s: Session, index: int) -> None:
        name = copy.POPULAR_DISHES[index][0]
        s.clear_work()
        s.dish = name
        await self._start_scan(s, "dish")

    async def _pref_picker(self, s: Session, which: str) -> None:
        if which == "diet":
            return await self.rows(s, copy.DIET_BODY, "Diet", [(f"diet:{k}", copy.DIET_LABELS[k], "") for k in DIETS])
        if which == "spice":
            return await self.rows(s, copy.SPICE_BODY, "Spice", [(f"spice:{k}", copy.SPICE_LABELS[k], "") for k in SPICES])
        await self.rows(s, copy.SERVINGS_BODY, "Servings", [(f"serv:{n}", f"{n} {copy.people(n)}", "") for n in range(1, 9)])

    async def _reshow_account(self, s: Session) -> bool:
        if s.step is Step.MENU:
            await self._menu(s)
        elif s.step is Step.PREFS:
            await self._prefs_menu(s)
        elif s.step is Step.SAVED:
            await self._saved_list(s)
        elif s.step is Step.SAVED_RECIPE and s.saved_view:
            await self._open_saved(s, s.order.get("saved_index", 0))
        elif s.step is Step.CONFIRM_DELETE_DATA:
            await self._ask_delete_data(s)
        elif s.step is Step.CONFIRM_DELETE:
            await self.buttons(s, copy.SAVED_DELETE_ASK.format(name=await self._open_title(s)), [("delete_yes", copy.SAVED_DELETE_YES), ("delete_no", copy.SAVED_DELETE_NO)])
        elif s.step is Step.LINK:
            await self.say(s, copy.CODE_WAITING)
        else:
            return False
        return True
