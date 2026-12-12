"""The WhatsApp conversation: what to say to one sender's message, given where that sender is (state.Step).

It reads photos and dish names and answers with dishes and recipes, keeps preferences and saved recipes, signs the user in to Swiggy, and
takes an order as far as a reviewed Swiggy cart. It never places an order: nothing in this package names a checkout function (a test
checks), and the only Swiggy access is the facade in swiggy_api.py.

handle() is called once per message, under that sender's lock (see Bot.lock), so a sender's messages are processed in order. A scan runs
as a separate task that takes the same lock for each message it sends, so "cancel" still gets through while a scan is running. The
conversation is saved after every message (persist.py) so a restart does not lose where the user was.
"""

from __future__ import annotations

import asyncio
import hashlib
import re
import time
from collections.abc import Callable
from contextlib import aclosing
from typing import Any

from .. import prompt_rules, scan_guard, scan_service
from . import commands, config, copy, persist
from .bot_account import AccountMixin
from .bot_add import AddMixin
from .bot_pictures import PicturesMixin
from .bot_pay import PayMixin
from .bot_confirm import PlaceMixin
from .bot_again import AgainMixin
from .bot_edit import EditMixin
from .bot_order import OrderMixin
from .ordering import Ordering
from .graph import GraphClient, GraphError, MediaBadType, MediaTooLarge
from .limits import SlidingLimiter
from .messages import Incoming
from .state import Session, SessionStore, Step
from .store import SESSION_TTL, MemoryStore
from .swiggy_api import SwiggyApi

MAX_PHOTOS = 3
STUCK_SECONDS = 150.0
HARD_TIMEOUT_SECONDS = 180.0
RETRY_WINDOW_SECONDS = 15 * 60.0
MAX_DISH_CHARS = 80
MAX_TEXT_CHARS = 500
DEFAULT_SERVINGS = 2
WORKING_NOTICE_AFTER = 4.0
_HARMLESS = {"order_done", "order_cancel", "confirm_cancel", "edit_back", "delete_no", "wipe_no", "saved_back", "start_over", "done"}
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")


def _skip_top_up(*_args: Any, **_kwargs: Any) -> list:
    """The web app shows 'add to your order' suggestions; this chat does not pay for that Gemini call."""
    return []


class Bot(AccountMixin, OrderMixin, PayMixin, PlaceMixin, EditMixin, AgainMixin, AddMixin, PicturesMixin):
    def __init__(
        self,
        graph: GraphClient,
        store: SessionStore,
        *,
        limiter: SlidingLimiter,
        slots: scan_guard.Slots,
        persist_store: MemoryStore | None = None,
        swiggy: SwiggyApi | None = None,
        ordering: Ordering | None = None,
        clock: Callable[[], float] = time.monotonic,
        scan_kwargs: dict | None = None,
        notice_delay: float = WORKING_NOTICE_AFTER,
    ) -> None:
        self.graph, self.store, self.limiter, self.slots, self.clock = graph, store, limiter, slots, clock
        self.db = persist_store or MemoryStore()
        self.swiggy = swiggy or SwiggyApi()
        self.ordering = ordering or Ordering()
        self.scan_kwargs = scan_kwargs or {}     # tests pass fake Gemini steps here (identify=, plan_runner=)
        self.notice_delay = notice_delay
        self._locks: dict[str, asyncio.Lock] = {}
        self.tasks: set[asyncio.Task] = set()

    # ---- plumbing -----------------------------------------------------------------------------------------------------------

    def lock(self, sender: str) -> asyncio.Lock:
        return self._locks.setdefault(sender, asyncio.Lock())

    @staticmethod
    def _log(s: Session, event: str) -> None:
        print(f"[WA] sender={config.tag(s.key)} {event}")

    def _to(self, s: Session) -> str:
        return s.reply_to or s.key

    async def _try(self, s: Session, coro) -> bool:
        """Runs one Graph call; a refusal is logged (status and code only) and reported as False, never raised into the flow."""
        try:
            await coro
            return True
        except GraphError as e:
            self._log(s, f"send failed status={e.status} code={e.code}")
        except ValueError as e:
            self._log(s, f"send not valid: {e}")
        return False

    async def say(self, s: Session, text: str) -> None:
        for chunk in _chunks(text):
            if not await self._try(s, self.graph.send_text(self._to(s), chunk)):
                return

    async def buttons(self, s: Session, body: str, options: list[tuple[str, str]]) -> None:
        """Sends reply buttons; `options` is [(action, title)]. Replaces the valid option ids with this menu's."""
        ids = s.new_menu([a for a, _ in options])
        await self._try(s, self.graph.send_buttons(self._to(s), body, [(i, t) for i, (_, t) in zip(ids, options)]))

    async def rows(self, s: Session, body: str, button: str, options: list[tuple[str, str, str]]) -> None:
        """Sends a list; `options` is [(action, title, description)], at most 10. Titles and descriptions are cut to WhatsApp's limits."""
        ids = s.new_menu([a for a, _, _ in options[:10]])
        rows = [(i, copy.cut(copy.clean(t), 24) or "Option", copy.cut(copy.clean(d), 72)) for i, (_, t, d) in zip(ids, options)]
        await self._try(s, self.graph.send_list(self._to(s), body[:4000], button, rows))

    async def choose(self, s: Session, body: str, options: list[tuple[str, str]], button: str = "Choose") -> None:
        """Buttons for up to 3 options, a list for more: always one message with the real options for this moment."""
        if len(options) <= 3 and len(body) <= 1000:
            return await self.buttons(s, body, [(a, copy.cut(t, 20)) for a, t in options])
        await self.rows(s, body, button, [(a, t, "") for a, t in options])

    async def _typing(self, s: Session) -> None:
        if s.last_wamid:
            await self._try(s, self.graph.send_typing(s.last_wamid))

    def servings(self, s: Session) -> int:
        n = s.prefs.get("servings")
        return n if isinstance(n, int) and 1 <= n <= 8 else DEFAULT_SERVINGS

    def pref_kwargs(self, s: Session) -> dict:
        """The same preferences the web app sends with a scan, applied the same way (prompt_rules)."""
        diet = s.prefs.get("diet")
        preferences = prompt_rules.preferences_from(diet if diet and diet != "none" else None, s.prefs.get("spice"))
        return {"preferences": preferences} if preferences else {}

    # ---- loading and saving the conversation --------------------------------------------------------------------------------

    async def _restore(self, s: Session) -> list[str]:
        """Once per in-memory session: the user's saved preferences and, after a restart, where they were. Returns notices to say."""
        if s.restored:
            return []
        s.restored = True
        kh, notices = s.kh, []
        seen = await self.db.last_seen(kh)
        s.paused = seen is not None and self.db.clock() - seen > SESSION_TTL
        s.prefs = await self.db.get_prefs(kh)
        saved = await self.db.load_session(kh)
        if saved:
            reply_to = s.reply_to
            notice = persist.apply(s, saved["state"], saved["context"])
            s.reply_to = reply_to
            if notice == "scan_lost":
                notices.append(copy.RESTARTED_SCAN)
            elif notice == "photos_lost":
                notices.append(copy.RESTARTED_PHOTOS)
        return notices

    async def _save(self, s: Session) -> None:
        if s.dropped:
            return
        try:
            await self.db.save_session(s.kh, s.step.value, persist.to_context(s))
            await self.db.touch(s.kh)
            s.paused = False
        except Exception as e:  # losing a save must not lose the reply the user is waiting for
            self._log(s, f"session save failed {type(e).__name__}")

    # ---- one incoming message -----------------------------------------------------------------------------------------------

    async def handle(self, inc: Incoming) -> None:
        s = self.store.get(inc.sender)
        s.last_wamid, s.reply_to = inc.wamid, inc.reply_to
        for notice in await self._restore(s):
            await self.say(s, notice)
        s.reply_to = inc.reply_to
        try:
            await self._dispatch(s, inc)
        finally:
            await self._save(s)

    async def _dispatch(self, s: Session, inc: Incoming) -> None:
        if s.step is Step.IDLE and s.retry and self.clock() > s.retry_until:
            s.clear_work()  # the "Try again" window is over: the photos kept for it go now
        if inc.kind == "unsupported":
            return await self.say(s, copy.UNSUPPORTED)
        if inc.kind == "voice":
            return await self.say(s, copy.VOICE_NOT_SUPPORTED)
        if inc.kind == "text":
            if len(inc.text) > MAX_TEXT_CHARS:
                return await self.say(s, copy.TOO_LONG_TEXT)
            command = commands.parse(inc.text)
            if command:
                return await self._on_command(s, command)
            if not commands.has_letters_or_digits(inc.text):
                return await self.say(s, copy.EMOJI_ONLY)
        if s.step is Step.SCANNING and self.clock() - s.scan_started > STUCK_SECONDS:
            self._log(s, "scan stuck, giving up")
            return await self._fail(s, copy.SCAN_STUCK)
        if inc.kind in ("button", "list"):
            return await self._on_option(s, inc.option_id)  # while scanning no option is valid: it answers "expired" and shows the wait
        if s.step is Step.SCANNING:
            return await self.say(s, copy.STILL_WORKING)
        if inc.kind == "image":
            return await self._on_image(s, inc)
        return await self._on_text(s, inc.text)

    async def _on_command(self, s: Session, command: commands.Command) -> None:
        name = command.name
        if name == "help":
            return await self.say(s, copy.HELP)
        if name == "welcome":
            return await self._menu(s)
        if name == "stop":
            self._cancel_scan(s)
            await self._stop(s)
            return
        if name in ("start_over", "cancel"):
            self._cancel_scan(s)
            await self._drop_confirm(s)
            if s.step is Step.LINK:
                await self.db.cancel_links(s.kh)
            s.clear_work()
            s.step = Step.IDLE
            return await self.say(s, copy.START_OVER if name == "start_over" else copy.CANCELLED)
        if s.step is Step.SCANNING:  # every other command waits for the scan, except the ones that are only information
            return await self.say(s, copy.STILL_WORKING)
        handler = {
            "add": self._add_typed, "pictures_on": self._pictures_on, "pictures_off": self._pictures_off, "menu": self._menu, "menu_scan": self._menu_scan, "menu_dish": self._menu_dish, "popular": self._popular_cmd, "back": self._back, "saved": self._saved_list, "prefs": self._prefs_menu, "delete_data": self._ask_delete_data,
            "logout": self._logout, "login": self._login_command, "orders": self._my_orders, "yes": self._yes, "no": self._no,
            "done": self._done, "number": self._number, "code": self._code, "budget": self._budget, "change": self._edit_change,
            "remove": self._edit_remove, "address": self._change_address, "confirm_total": self._confirm_total_text, "order_again": self._order_again, "qty": self._edit_qty, "servings": self._set_servings, "diet": self._set_diet, "spice": self._set_spice,
        }.get(name)
        if handler is None:
            return await self._on_text(s, "")
        await handler(s, command.arg)

    def _cancel_scan(self, s: Session) -> None:
        s.scan_id += 1  # a late result for the old id is dropped
        if s.task is not None:
            if s.task is not asyncio.current_task():  # the scan task itself, reporting its own failure, must not cancel itself
                s.task.cancel()
            s.task = None

    # ---- photos and text ----------------------------------------------------------------------------------------------------

    async def _on_image(self, s: Session, inc: Incoming) -> None:
        try:
            data = await self.graph.download_media(inc.media_id)
        except MediaTooLarge:
            return await self.say(s, copy.PHOTO_TOO_BIG)
        except MediaBadType:
            return await self.say(s, copy.PHOTO_BAD_TYPE)
        except (GraphError, ValueError) as e:
            self._log(s, f"photo download failed status={getattr(e, 'status', 0)}")
            return await self.say(s, copy.PHOTO_DOWNLOAD_FAILED)
        if s.step is not Step.COLLECTING_PHOTOS:  # a new scan: whatever an earlier one left behind is dropped
            s.clear_work()
        digest = hashlib.sha1(data).hexdigest()
        if digest in s.photo_hashes:
            return await self.say(s, copy.PHOTO_REPEATED)
        s.step = Step.COLLECTING_PHOTOS
        s.photos.append(data)
        s.photo_hashes.append(digest)
        if len(s.photos) >= MAX_PHOTOS:
            await self.say(s, copy.PHOTO_CAP)
            return await self._start_scan(s, "photos")
        await self._photo_menu(s, caption=bool(inc.text.strip()))

    async def _photo_menu(self, s: Session, caption: bool = False) -> None:
        body = (copy.PHOTO_BODY_CAPTION if caption else copy.PHOTO_BODY).format(n=len(s.photos))
        await self.buttons(s, body, [("scan", copy.BTN_SCAN_NOW), ("add", copy.BTN_ADD_PHOTO)])

    async def _on_text(self, s: Session, text: str) -> None:
        if s.step is Step.COLLECTING_PHOTOS:
            await self.say(s, copy.REMIND_PHOTOS)
            return await self._photo_menu(s)
        if s.step is Step.PICK_DISH:
            await self.say(s, copy.REMIND_PICK)
            return await self._send_dish_list(s)
        if s.step is Step.RECIPE:
            return await self._send_next(s, copy.NEXT_BODY)
        if s.step in (Step.ORDER_ITEMS, Step.ORDER_CART, Step.ORDER_ADDRESS, Step.ORDER_OFFERS, Step.ORDER_SWAPS, Step.ORDER_EDIT, Step.ORDER_ITEM,
                      Step.ORDER_QTY, Step.ORDER_ADD, Step.PANTRY, Step.ORDER_CONFIRM, Step.CONFIRM_DELETE, Step.CONFIRM_DELETE_DATA, Step.LINK):
            return await self._reshow(s)  # a question is waiting for its answer: show it again
        if s.step in (Step.MENU, Step.PREFS, Step.SAVED, Step.SAVED_RECIPE, Step.ORDERS, Step.ORDER_PLACED):
            s.step, s.offered = Step.IDLE, set()  # just a screen: whatever they type now is a new request
        dish = " ".join(_CONTROL.sub(" ", text).split())
        if not dish:
            return await self.say(s, copy.SEND_PHOTO_OR_DISH)
        if len(dish) > MAX_DISH_CHARS:
            return await self.say(s, copy.DISH_TOO_LONG)
        s.clear_work()
        s.dish = dish
        await self._start_scan(s, "dish")

    async def _back(self, s: Session, _arg: str = "") -> None:
        """One step back: from a recipe to the dishes, from the dishes to the start; the order screens go back to the recipe."""
        if s.step is Step.RECIPE and len(s.suggestions) > 1:
            s.step = Step.PICK_DISH
            return await self._send_dish_list(s)
        if s.step is Step.ORDER_CONFIRM:
            return await self._cancel_confirm(s)
        if s.step is Step.ORDER_ADD:
            return await self._add_back(s)
        if s.step is Step.PANTRY:
            s.order, s.step = {}, Step.RECIPE
            return await self._send_next(s, copy.NEXT_BODY)
        if s.step in (Step.ORDER_EDIT, Step.ORDER_ITEM, Step.ORDER_QTY):
            return await self._edit_back(s)
        if s.step is Step.ORDER_PLACED:
            s.order, s.step = {}, Step.IDLE
            return await self.say(s, copy.GENTLE_RESET)
        if s.step in (Step.ORDER_ITEMS, Step.ORDER_CART, Step.ORDER_ADDRESS, Step.ORDER_OFFERS, Step.ORDER_SWAPS) and s.chosen is not None:
            s.order, s.step = {}, Step.RECIPE
            return await self._send_next(s, copy.NEXT_BODY)
        if s.step in (Step.SAVED_RECIPE, Step.CONFIRM_DELETE):
            return await self._saved_list(s)
        if s.step in (Step.PREFS, Step.SAVED, Step.MENU, Step.ORDERS, Step.CONFIRM_DELETE_DATA):
            s.step, s.offered = Step.IDLE, set()
            return await self.say(s, copy.SEND_PHOTO_OR_DISH)
        await self.say(s, copy.NOTHING_TO_GO_BACK)

    # ---- the numbered replies and options -----------------------------------------------------------------------------------

    async def _yes(self, s: Session, _arg: str = "") -> None:
        if s.step is Step.ORDER_CONFIRM:  # a bare yes, ok or confirm never places an order
            return await self._say_tap_to_confirm(s)
        action = {Step.CONFIRM_DELETE: "delete_yes", Step.CONFIRM_DELETE_DATA: "wipe_yes", Step.ORDER_ITEMS: "build"}.get(s.step)
        if action and (match := next((o for o in s.offered if o.endswith(f":{action}")), None)):
            return await self._on_option(s, match)
        await self.say(s, copy.SEND_PHOTO_OR_DISH)

    async def _no(self, s: Session, _arg: str = "") -> None:
        if s.step is Step.ORDER_CONFIRM:
            return await self._cancel_confirm(s)
        action = {Step.CONFIRM_DELETE: "delete_no", Step.CONFIRM_DELETE_DATA: "wipe_no", Step.ORDER_ITEMS: "order_cancel"}.get(s.step)
        if action and (match := next((o for o in s.offered if o.endswith(f":{action}")), None)):
            return await self._on_option(s, match)
        await self.say(s, copy.SEND_PHOTO_OR_DISH)

    async def _done(self, s: Session, _arg: str = "") -> None:
        s.step, s.offered = Step.IDLE, set()
        await self.say(s, copy.HELP_LATER)

    async def _number(self, s: Session, _arg: str = "") -> None:
        await self._on_text(s, "")

    async def _on_option(self, s: Session, option_id: str) -> None:
        if option_id not in s.offered:  # stale (an older menu), foreign (not ours at all) or from before a long pause
            if option_id.split(":", 2)[-1] in _HARMLESS and not s.offered and s.step is Step.IDLE:
                return await self.say(s, copy.GENTLE_RESET)  # Done, Cancel or Back after the chat expired: nothing is lost, so no scolding
            if s.paused and not s.offered and s.step is Step.IDLE:
                return await self.say(s, copy.LONG_PAUSE)
            await self.say(s, copy.EXPIRED)
            return await self._reshow(s)
        action = option_id.split(":", 2)[2]
        if action == "scan" and s.step is Step.COLLECTING_PHOTOS and s.photos:
            return await self._start_scan(s, "photos")
        if action == "add":
            return await self.say(s, copy.ADD_PHOTO)
        if action.startswith("dish:") and s.step is Step.PICK_DISH:
            index = action[5:]
            if index.isdigit() and int(index) < len(s.suggestions):
                return await self._show_recipe(s, int(index))
        if action == "other" and s.step is Step.RECIPE:
            if len(s.suggestions) <= 1:
                return await self.say(s, copy.ONLY_ONE_RECIPE)
            s.step = Step.PICK_DISH
            return await self._send_dish_list(s)
        if action == "start_over":
            s.clear_work()
            s.step = Step.IDLE
            return await self.say(s, copy.START_OVER)
        if action == "retry" and s.retry and self.clock() <= s.retry_until:
            return await self._start_scan(s, s.retry)
        if (await self._on_account_option(s, action) or await self._on_order_option(s, action) or await self._on_place_option(s, action)
                or await self._on_edit_option(s, action) or await self._on_again_option(s, action) or await self._on_add_option(s, action)):
            return None
        await self.say(s, copy.EXPIRED)
        await self._reshow(s)

    async def _reshow(self, s: Session) -> None:
        """Shows the current step again after an option expired."""
        if s.step is Step.COLLECTING_PHOTOS and s.photos:
            return await self._photo_menu(s)
        if s.step is Step.PICK_DISH and s.suggestions:
            return await self._send_dish_list(s)
        if s.step is Step.RECIPE and s.chosen is not None:
            return await self._send_next(s, copy.NEXT_BODY)
        if s.step is Step.SCANNING:
            return await self.say(s, copy.STILL_WORKING)
        if await self._reshow_account(s) or await self._reshow_order(s) or await self._reshow_place(s) or await self._reshow_edit(s) or await self._reshow_add(s):
            return None
        await self.say(s, copy.SEND_PHOTO_OR_DISH)

    # ---- scanning -----------------------------------------------------------------------------------------------------------

    async def _start_scan(self, s: Session, kind: str) -> None:
        if not self.limiter.check(f"scan:{s.key}", config.scans_per_hour(), 3600.0):
            self._log(s, "scan rate limited")
            return await self.say(s, copy.SCAN_LIMIT)
        if not self.slots.take(config.max_concurrent_scans()):
            self._log(s, "scan turned away: too many in flight")
            return await self._offer_retry(s, kind, copy.BUSY)
        s.scan_id += 1
        scan_id = s.scan_id
        s.step, s.offered, s.partial_sent = Step.SCANNING, set(), False
        s.scan_started = self.clock()
        s.retry = kind
        photos = [(data, _suffix(data)) for data in s.photos] if kind == "photos" else []
        dish = s.dish if kind == "dish" else None
        task = asyncio.create_task(self._run_scan(s, scan_id, photos, dish))
        task.add_done_callback(lambda _t: self.slots.release())  # also runs if the task is cancelled before it ever starts
        s.task = task
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)
        self._log(s, f"scan started kind={kind}")
        await self._typing(s)
        notice = asyncio.create_task(self._working_notice(s, scan_id, kind, dish))  # only said if the wait turns out to be long
        task.add_done_callback(lambda _t: notice.cancel())
        self.tasks.add(notice)
        notice.add_done_callback(self.tasks.discard)

    async def _working_notice(self, s: Session, scan_id: int, kind: str, dish: str | None) -> None:
        await asyncio.sleep(self.notice_delay)
        async with self.lock(s.key):
            if self._current(s, scan_id):
                await self.say(s, copy.SCAN_STARTED if kind == "photos" else copy.PLAN_STARTED.format(dish=copy.clean(dish or "")))

    def _current(self, s: Session, scan_id: int) -> bool:
        return s.scan_id == scan_id and s.step is Step.SCANNING

    async def _run_scan(self, s: Session, scan_id: int, photos: list[tuple[bytes, str]], dish: str | None) -> None:
        kwargs = {"top_up": _skip_top_up, **self.scan_kwargs}
        try:
            async with asyncio.timeout(HARD_TIMEOUT_SECONDS):
                async with aclosing(scan_service.scan_events(
                    photos, target_dish=dish, mode=None if photos else "recipe", servings=self.servings(s), pref_kwargs=self.pref_kwargs(s), **kwargs,
                )) as events:
                    async for event in events:
                        async with self.lock(s.key):
                            if not self._current(s, scan_id):
                                return
                            if await self._on_event(s, event):
                                await self._save(s)
                                return
                async with self.lock(s.key):  # the stream ended without a dish choice
                    if self._current(s, scan_id):
                        await self._fail(s, copy.GENERIC_FAILED)
                        await self._save(s)
        except TimeoutError:
            async with self.lock(s.key):
                if self._current(s, scan_id):
                    self._log(s, "scan hit the hard time limit")
                    await self._fail(s, copy.SCAN_STUCK)
                    await self._save(s)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            self._log(s, f"scan crashed {type(e).__name__}")
            async with self.lock(s.key):
                if self._current(s, scan_id):
                    await self._fail(s, copy.GENERIC_FAILED)
                    await self._save(s)

    async def _on_event(self, s: Session, event: dict) -> bool:
        """Acts on one pipeline event. Returns True when the scan is over (finished or failed) and the stream can be closed."""
        kind = event.get("type")
        if kind == "step1_partial" and not s.partial_sent:
            names = [i.get("name", "") for i in event.get("ingredients") or []][:8]
            if names:
                s.partial_sent = True
                await self.say(s, copy.PARTIAL.format(items=copy.join_names(names)))
        elif kind == "step1":
            if event.get("timed_out"):
                await self._fail(s, copy.SCAN_FAILED)
                return True
            if event.get("source") != "recipe":
                names = [i.get("name", "") for i in event.get("ingredients") or []]
                if not names:
                    s.clear_work()
                    s.step = Step.IDLE
                    await self.say(s, copy.NO_INGREDIENTS)
                    return True
                s.found = [copy.clean(n) for n in names if copy.clean(n)]
        elif kind == "step2":
            s.suggestions = list(event.get("suggestions") or [])
            s.recommended = event.get("recommended_meal")
        elif kind == "awaiting_user_choice":
            if not s.suggestions:
                await self._fail(s, copy.PLAN_FAILED)
                return True
            s.photos.clear()  # a finished scan keeps no photo
            s.photo_hashes = []
            s.retry = None
            if s.dish:
                names = [x.get("name") for x in s.suggestions]
                await self._show_recipe(s, names.index(s.recommended) if s.recommended in names else 0)
            else:
                s.step = Step.PICK_DISH
                await self._send_dish_list(s)
            return True
        elif kind == "error":
            reason = {"scan_failed": copy.SCAN_FAILED, "plan_failed": copy.PLAN_FAILED, "photo_unreadable": copy.PHOTO_UNREADABLE}.get(event.get("kind"), copy.GENERIC_FAILED)
            await self._fail(s, reason, retry=event.get("kind") != "photo_unreadable")
            return True
        elif kind == "auth_required":  # the scan itself never signs in to Swiggy, so this is just a failure
            await self._fail(s, copy.GENERIC_FAILED)
            return True
        return False

    async def _fail(self, s: Session, message: str, *, retry: bool = True) -> None:
        """Ends a scan with an honest message and, when it can be run again, one Try again button."""
        kind = s.retry
        self._cancel_scan(s)
        s.step = Step.IDLE
        s.offered = set()
        if kind and retry and (s.photos or s.dish):
            await self._offer_retry(s, kind, message)
        else:
            s.clear_work()
            await self.say(s, message)

    async def _offer_retry(self, s: Session, kind: str, message: str) -> None:
        s.retry, s.retry_until = kind, self.clock() + RETRY_WINDOW_SECONDS
        s.step = Step.IDLE
        await self.buttons(s, message, [("retry", copy.BTN_TRY_AGAIN)])

    # ---- dishes and recipes -------------------------------------------------------------------------------------------------

    async def _send_dish_list(self, s: Session) -> None:
        options = []
        for i, suggestion in enumerate(s.suggestions[:10]):
            options.append((f"dish:{i}", copy.clean(suggestion.get("name") or f"Dish {i + 1}"), _describe(suggestion)))
        body = copy.DISH_LIST_WITH_FOUND.format(items=copy.join_names(s.found)) if s.found else copy.DISH_LIST_BODY
        await self.rows(s, body, copy.DISH_LIST_BUTTON, options)

    async def _show_recipe(self, s: Session, index: int) -> None:
        s.chosen, s.step = index, Step.RECIPE
        suggestion = s.suggestions[index]
        ingredients = suggestion.get("recipe_ingredients") or []
        missing = [m for m in suggestion.get("missing_ingredients") or []]
        have = [_with_quantity(r) for r in ingredients if r.get("found_in_fridge") and not r.get("is_staple")]
        staples = [r.get("name", "") for r in ingredients if r.get("is_staple")]
        servings = self.servings(s)
        lines = [copy.RECIPE_HEAD.format(name=copy.clean(suggestion.get("name", "")), servings=servings, people=copy.people(servings),
                                         minutes=suggestion.get("prep_time_minutes") or 30), ""]
        if s.dish:
            lines.append(copy.NO_FRIDGE_SCAN)
        elif have:
            lines.append(copy.RECIPE_HAVE.format(items=copy.join_names(have)))
        lines.append(copy.RECIPE_NEED.format(items=copy.join_names(missing)) if missing else copy.RECIPE_NEED_NONE)
        if staples:
            lines.append(copy.RECIPE_STAPLES.format(items=copy.join_names(staples)))
        await self.say(s, "\n".join(lines))
        steps = [copy.clean(t) for t in suggestion.get("cooking_steps") or [] if copy.clean(t)]
        steps_text = copy.STEPS_HEAD + "\n" + "\n".join(f"{n}. {t}" for n, t in enumerate(steps, 1)) if steps else ""
        await self._send_next(s, f"{steps_text}\n\n{copy.NEXT_BODY}" if steps_text else copy.NEXT_BODY)  # the steps ride on the choices message

    async def _send_next(self, s: Session, body: str) -> None:
        """The one 'what next' message after a recipe, with the options that make sense right now."""
        suggestion = s.suggestions[s.chosen] if s.chosen is not None and s.chosen < len(s.suggestions) else {}
        options = []
        if suggestion.get("missing_ingredients"):
            options.append(("order", copy.BTN_ORDER))
        if self._staples(s):
            options.append(("pantry", copy.PANTRY_BTN))
        if not await self._already_saved(s, suggestion):
            options.append(("save", copy.SAVE_BTN))
        if len(s.suggestions) > 1:
            options.append(("other", copy.BTN_OTHER))
        options.append(("start_over", copy.BTN_START_OVER))
        await self.choose(s, body, options, button=copy.NEXT_BUTTON)

    async def _already_saved(self, s: Session, suggestion: dict) -> bool:
        title = copy.clean(suggestion.get("name", "")).lower()
        return any(r["recipe"].get("title", "").lower() == title and r["recipe"].get("servings") == self.servings(s) for r in await self.db.list_saved(s.kh))


def _chunks(text: str, limit: int = 4000) -> list[str]:
    """Splits long text at line breaks so each piece fits one WhatsApp message."""
    if len(text) <= limit:
        return [text] if text else []
    out, current = [], ""
    for line in text.split("\n"):
        while len(line) > limit:  # one absurdly long line: hard slices
            if current:
                out.append(current)
                current = ""
            out.append(line[:limit])
            line = line[limit:]
        if current and len(current) + len(line) + 1 > limit:
            out.append(current)
            current = line
        else:
            current = f"{current}\n{line}" if current else line
    if current:
        out.append(current)
    return out


def _suffix(data: bytes) -> str:
    return {"jpeg": ".jpg", "png": ".png", "webp": ".webp"}.get(scan_guard.sniff_image_type(data[:12]) or "", ".jpg")


def _describe(suggestion: dict) -> str:
    parts = []
    if suggestion.get("cuisine"):
        parts.append(copy.clean(suggestion["cuisine"]))
    if suggestion.get("prep_time_minutes"):
        parts.append(f"{suggestion['prep_time_minutes']} min")
    missing = len(suggestion.get("missing_ingredients") or [])
    parts.append(f"{missing} missing" if missing else "nothing missing")
    return ", ".join(parts)


def _with_quantity(ingredient: dict) -> str:
    name, quantity = copy.clean(ingredient.get("name", "")), copy.clean(ingredient.get("quantity") or "")
    return f"{name} ({quantity})" if quantity else name
