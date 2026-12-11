"""The WhatsApp conversation: what to say to one sender's message, given where that sender is (state.Step).

Phase 1 reads photos and dish names and answers with ingredients, dish choices and recipes. Ordering stays in the web app: the only thing
this module does about it is send a link. It holds no Swiggy token, address, cart or order, and makes no Swiggy call.

handle() is called once per message, under that sender's lock (see Bot.lock), so a sender's messages are processed in order. A scan runs
as a separate task that takes the same lock for each message it sends, so "cancel" still gets through while a scan is running.
"""

from __future__ import annotations

import asyncio
import re
import time
from collections.abc import Callable
from contextlib import aclosing
from typing import Any

from .. import scan_guard, scan_service
from . import config, copy
from .graph import GraphClient, GraphError, MediaBadType, MediaTooLarge
from .limits import SlidingLimiter
from .messages import Incoming
from .state import Session, SessionStore, Step

MAX_PHOTOS = 3
STUCK_SECONDS = 150.0
HARD_TIMEOUT_SECONDS = 180.0
RETRY_WINDOW_SECONDS = 15 * 60.0
MAX_DISH_CHARS = 80
SERVINGS = 2

COMMANDS = {
    "help": "help",
    "start over": "start_over", "startover": "start_over", "restart": "start_over", "reset": "start_over",
    "cancel": "cancel",
    "stop": "stop",
}
_PUNCT = re.compile(r"[^\w\s]", re.UNICODE)
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")


def _command(text: str) -> str | None:
    return COMMANDS.get(" ".join(_PUNCT.sub("", text.lower()).split()))


def _skip_top_up(*_args: Any, **_kwargs: Any) -> list:
    """The web app shows 'add to your order' suggestions; there is no ordering here, so this chat does not pay for that Gemini call."""
    return []


class Bot:
    def __init__(
        self,
        graph: GraphClient,
        store: SessionStore,
        *,
        limiter: SlidingLimiter,
        slots: scan_guard.Slots,
        clock: Callable[[], float] = time.monotonic,
        scan_kwargs: dict | None = None,
    ) -> None:
        self.graph, self.store, self.limiter, self.slots, self.clock = graph, store, limiter, slots, clock
        self.scan_kwargs = scan_kwargs or {}     # tests pass fake Gemini steps here (identify=, plan_runner=)
        self._locks: dict[str, asyncio.Lock] = {}
        self.tasks: set[asyncio.Task] = set()

    # ---- plumbing -----------------------------------------------------------------------------------------------------------

    def lock(self, sender: str) -> asyncio.Lock:
        return self._locks.setdefault(sender, asyncio.Lock())

    @staticmethod
    def _log(s: Session, event: str) -> None:
        print(f"[WA] sender={config.tag(s.key)} {event}")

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
            if not await self._try(s, self.graph.send_text(s.reply_to or s.key, chunk)):
                return

    async def buttons(self, s: Session, body: str, options: list[tuple[str, str]]) -> None:
        """Sends reply buttons; `options` is [(action, title)]. Replaces the valid option ids with this menu's."""
        ids = s.new_menu([a for a, _ in options])
        await self._try(s, self.graph.send_buttons(s.reply_to or s.key, body, [(i, t) for i, (_, t) in zip(ids, options)]))

    async def _typing(self, s: Session) -> None:
        if s.last_wamid:
            await self._try(s, self.graph.send_typing(s.last_wamid))

    # ---- one incoming message -----------------------------------------------------------------------------------------------

    async def handle(self, inc: Incoming) -> None:
        s = self.store.get(inc.sender)
        s.last_wamid = inc.wamid
        s.reply_to = inc.reply_to  # where replies go: the phone when the payload has one, else the BSUID (the key is unchanged)
        if s.step is Step.IDLE and s.retry and self.clock() > s.retry_until:
            s.clear_work()  # the "Try again" window is over: the photos kept for it go now
        if inc.kind == "unsupported":
            return await self.say(s, copy.UNSUPPORTED)
        if inc.kind == "text":
            command = _command(inc.text)
            if command:
                return await self._on_command(s, command)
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

    async def _on_command(self, s: Session, command: str) -> None:
        if command == "help":
            return await self.say(s, copy.HELP)
        self._cancel_scan(s)
        if command == "stop":
            self.store.drop(s.key)  # nothing more goes out until they write again
            return await self.say(s, copy.STOPPED)
        s.clear_work()
        s.step = Step.IDLE
        await self.say(s, copy.START_OVER if command == "start_over" else copy.CANCELLED)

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
        s.step = Step.COLLECTING_PHOTOS
        s.photos.append(data)
        if len(s.photos) >= MAX_PHOTOS:
            await self.say(s, copy.PHOTO_CAP)
            return await self._start_scan(s, "photos")
        await self.buttons(s, copy.PHOTO_BODY.format(n=len(s.photos)), [("scan", copy.BTN_SCAN_NOW), ("add", copy.BTN_ADD_PHOTO)])

    async def _on_text(self, s: Session, text: str) -> None:
        if s.step is Step.COLLECTING_PHOTOS:
            await self.say(s, copy.REMIND_PHOTOS)
            return await self.buttons(s, copy.PHOTO_BODY.format(n=len(s.photos)), [("scan", copy.BTN_SCAN_NOW), ("add", copy.BTN_ADD_PHOTO)])
        if s.step is Step.PICK_DISH:
            await self.say(s, copy.REMIND_PICK)
            return await self._send_dish_list(s)
        if s.step is Step.RECIPE:
            return await self._send_next_buttons(s, copy.NEXT_BODY)
        dish = " ".join(_CONTROL.sub(" ", text).split())
        if not dish:
            return await self.say(s, copy.SEND_PHOTO_OR_DISH)
        if len(dish) > MAX_DISH_CHARS:
            return await self.say(s, copy.DISH_TOO_LONG)
        s.clear_work()
        s.dish = dish
        await self._start_scan(s, "dish")

    # ---- buttons and list rows ----------------------------------------------------------------------------------------------

    async def _on_option(self, s: Session, option_id: str) -> None:
        if option_id not in s.offered:  # stale (an older menu) or foreign (not ours at all)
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
        if action == "order" and s.step is Step.RECIPE:
            return await self._send_order_link(s)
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
        await self.say(s, copy.EXPIRED)
        await self._reshow(s)

    async def _reshow(self, s: Session) -> None:
        """Shows the current step again after an option expired."""
        if s.step is Step.COLLECTING_PHOTOS and s.photos:
            return await self.buttons(s, copy.PHOTO_BODY.format(n=len(s.photos)), [("scan", copy.BTN_SCAN_NOW), ("add", copy.BTN_ADD_PHOTO)])
        if s.step is Step.PICK_DISH and s.suggestions:
            return await self._send_dish_list(s)
        if s.step is Step.RECIPE and s.chosen is not None:
            return await self._send_next_buttons(s, copy.NEXT_BODY)
        if s.step is Step.SCANNING:
            return await self.say(s, copy.STILL_WORKING)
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
        await self.say(s, copy.SCAN_STARTED if kind == "photos" else copy.PLAN_STARTED.format(dish=copy.clean(dish)))

    def _current(self, s: Session, scan_id: int) -> bool:
        return s.scan_id == scan_id and s.step is Step.SCANNING

    async def _run_scan(self, s: Session, scan_id: int, photos: list[tuple[bytes, str]], dish: str | None) -> None:
        kwargs = {"top_up": _skip_top_up, **self.scan_kwargs}
        try:
            async with asyncio.timeout(HARD_TIMEOUT_SECONDS):
                async with aclosing(scan_service.scan_events(
                    photos, target_dish=dish, mode=None if photos else "recipe", servings=SERVINGS, **kwargs,
                )) as events:
                    async for event in events:
                        async with self.lock(s.key):
                            if not self._current(s, scan_id):
                                return
                            if await self._on_event(s, event):
                                return
                async with self.lock(s.key):  # the stream ended without a dish choice
                    if self._current(s, scan_id):
                        await self._fail(s, copy.GENERIC_FAILED)
        except TimeoutError:
            async with self.lock(s.key):
                if self._current(s, scan_id):
                    self._log(s, "scan hit the hard time limit")
                    await self._fail(s, copy.SCAN_STUCK)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            self._log(s, f"scan crashed {type(e).__name__}")
            async with self.lock(s.key):
                if self._current(s, scan_id):
                    await self._fail(s, copy.GENERIC_FAILED)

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
                await self.say(s, copy.INGREDIENTS.format(items=copy.join_names(names)))
        elif kind == "step2":
            s.suggestions = list(event.get("suggestions") or [])
            s.recommended = event.get("recommended_meal")
        elif kind == "awaiting_user_choice":
            if not s.suggestions:
                await self._fail(s, copy.PLAN_FAILED)
                return True
            s.photos.clear()  # a finished scan keeps no photo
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
        elif kind == "auth_required":  # nothing in this channel signs in to Swiggy, so this is just a failure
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
        actions = [f"dish:{i}" for i in range(min(len(s.suggestions), 10))]
        ids = s.new_menu(actions)
        rows = []
        for i, (rid, suggestion) in enumerate(zip(ids, s.suggestions)):
            title = copy.cut(copy.clean(suggestion.get("name") or f"Dish {i + 1}"), 24) or f"Dish {i + 1}"
            rows.append((rid, title, copy.cut(_describe(suggestion), 72)))
        await self._try(s, self.graph.send_list(s.reply_to or s.key, copy.DISH_LIST_BODY, copy.DISH_LIST_BUTTON, rows))

    async def _show_recipe(self, s: Session, index: int) -> None:
        s.chosen, s.step = index, Step.RECIPE
        suggestion = s.suggestions[index]
        ingredients = suggestion.get("recipe_ingredients") or []
        missing = [m for m in suggestion.get("missing_ingredients") or []]
        have = [_with_quantity(r) for r in ingredients if r.get("found_in_fridge") and not r.get("is_staple")]
        staples = [r.get("name", "") for r in ingredients if r.get("is_staple")]
        lines = [copy.RECIPE_HEAD.format(name=copy.clean(suggestion.get("name", "")), minutes=suggestion.get("prep_time_minutes") or 30), ""]
        if s.dish:
            lines.append(copy.NO_FRIDGE_SCAN)
        elif have:
            lines.append(copy.RECIPE_HAVE.format(items=copy.join_names(have)))
        lines.append(copy.RECIPE_NEED.format(items=copy.join_names(missing)) if missing else copy.RECIPE_NEED_NONE)
        if staples:
            lines.append(copy.RECIPE_STAPLES.format(items=copy.join_names(staples)))
        price = suggestion.get("total_order_price_inr") or 0
        if missing and price:
            lines.append(copy.RECIPE_COST.format(price=int(price)))
        await self.say(s, "\n".join(lines))
        steps = [copy.clean(t) for t in suggestion.get("cooking_steps") or [] if copy.clean(t)]
        steps_text = copy.STEPS_HEAD + "\n" + "\n".join(f"{n}. {t}" for n, t in enumerate(steps, 1)) if steps else ""
        if steps_text and len(steps_text) <= 1024:
            await self._send_next_buttons(s, steps_text)  # the steps ride on the buttons message
        else:
            if steps_text:
                await self.say(s, steps_text)
            await self._send_next_buttons(s, copy.NEXT_BODY)

    async def _send_next_buttons(self, s: Session, body: str) -> None:
        suggestion = s.suggestions[s.chosen] if s.chosen is not None and s.chosen < len(s.suggestions) else {}
        options = []
        if suggestion.get("missing_ingredients"):
            options.append(("order", copy.BTN_ORDER))
        if len(s.suggestions) > 1:
            options.append(("other", copy.BTN_OTHER))
        options.append(("start_over", copy.BTN_START_OVER))
        await self.buttons(s, body, options)

    async def _send_order_link(self, s: Session) -> None:
        url = config.app_base_url()
        if not url:
            return await self.say(s, copy.ORDER_NO_LINK)
        await self._try(s, self.graph.send_link_button(s.reply_to or s.key, copy.ORDER_LINK_BODY, copy.ORDER_LINK_BUTTON, url))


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
