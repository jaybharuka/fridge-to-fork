"""Per-sender conversation state, in memory, with a time-to-live (about 2 hours of silence). One service instance only."""

from __future__ import annotations

import asyncio
import secrets
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import Enum

SESSION_TTL_SECONDS = 2 * 3600.0
MAX_SESSIONS = 200


class Step(str, Enum):
    IDLE = "idle"
    COLLECTING_PHOTOS = "collecting_photos"
    SCANNING = "scanning"
    PICK_DISH = "pick_dish"
    RECIPE = "recipe"
    MENU = "menu"                    # a list of things to do is on screen
    PREFS = "prefs"                  # choosing diet, spice or servings
    SAVED = "saved"                  # the saved recipes list is on screen
    SAVED_RECIPE = "saved_recipe"    # one saved recipe is open
    CONFIRM_DELETE = "confirm_delete"            # delete one saved recipe?
    CONFIRM_DELETE_DATA = "confirm_delete_data"  # delete everything?
    LINK = "link"                    # waiting for the Swiggy code
    ORDER_ADDRESS = "order_address"  # choosing where it goes
    ORDER_ITEMS = "order_items"      # the picked items, before anything touches the Swiggy cart
    ORDER_CART = "order_cart"        # the real Swiggy cart, reviewed
    ORDER_OFFERS = "order_offers"    # choosing an offer
    ORDER_SWAPS = "order_swaps"      # choosing a cheaper swap
    ORDERS = "orders"                # the my-orders list is on screen
    ORDER_EDIT = "order_edit"        # the cart's items are listed to pick one to change
    ORDER_ITEM = "order_item"        # one item is open: quantity, swap or remove
    ORDER_QTY = "order_qty"          # choosing a quantity for that item
    ORDER_CONFIRM = "order_confirm"  # the confirm step of a real order is on screen
    ORDER_ADD = "order_add"          # Instamart results for an added item are on screen
    PANTRY = "pantry"                # the pantry basics list is on screen
    ORDER_PLACED = "order_placed"    # an order was placed (or its outcome is unknown) and its next buttons are on screen


@dataclass
class Session:
    key: str
    touched: float
    step: Step = Step.IDLE
    photos: list[bytes] = field(default_factory=list)   # held in memory only while collecting, scanning, or waiting for "Try again"
    dish: str | None = None                             # a typed dish name (the no-photo flow)
    suggestions: list[dict] = field(default_factory=list)
    recommended: str | None = None
    chosen: int | None = None
    offered: set[str] = field(default_factory=set)      # the button and list ids that are valid right now, and no others
    scan_id: int = 0                                    # bumped on every start and cancel: a result for an older id is dropped
    scan_started: float = 0.0
    partial_sent: bool = False
    task: asyncio.Task | None = None
    retry: str | None = None                            # "photos" or "dish": what "Try again" would run
    retry_until: float = 0.0
    last_wamid: str = ""
    restored: bool = False                              # True once the saved copy (if any) has been loaded after a restart
    order: dict = field(default_factory=dict)           # the order in progress: ingredients, address, picks, the cart (see bot_order)
    saved_view: list[str] = field(default_factory=list) # saved recipe ids behind the rows on screen, in order
    found: list[str] = field(default_factory=list)      # ingredient names seen in the photos (shown with the dish list)
    prefs: dict = field(default_factory=dict)           # diet, spice, servings, budget, address_id: the user's saved preferences
    photo_hashes: list[str] = field(default_factory=list)  # to notice the same photo sent twice (memory only)
    pictures_blocked: bool = False                      # most cart pictures failed to send: no more this session (memory only)
    paused: bool = False                                # True when this user came back after the session had expired
    dropped: bool = False                               # forgotten (stop, delete my data): do not save it again
    resume: str = ""                                    # what to carry on with once the Swiggy login finishes ("order", "orders")
    reply_to: str = ""                                  # the address replies are sent to (see messages.Incoming.reply_to)

    @property
    def kh(self) -> str:
        """The user's key in the database: a keyed hash, never the conversation key itself."""
        from .vault import key_hash

        return key_hash(self.key)

    def new_menu(self, actions: list[str]) -> list[str]:
        """Replaces the valid option ids with fresh ones (a random nonce per menu) and returns them in the order of `actions`."""
        nonce = secrets.token_hex(4)
        ids = [f"wa:{nonce}:{a}" for a in actions]
        self.offered = set(ids)
        return ids

    def clear_work(self) -> None:
        self.photos.clear()
        self.dish = None
        self.suggestions = []
        self.recommended = None
        self.chosen = None
        self.offered = set()
        self.retry = None
        self.partial_sent = False
        self.order = {}
        self.saved_view = []
        self.resume = ""
        self.found = []
        self.photo_hashes = []


class SessionStore:
    def __init__(self, ttl: float = SESSION_TTL_SECONDS, cap: int = MAX_SESSIONS, clock: Callable[[], float] = time.monotonic) -> None:
        self._ttl, self._cap, self._clock = ttl, cap, clock
        self._sessions: dict[str, Session] = {}

    def get(self, key: str) -> Session:
        """The sender's session, fresh if there is none or it has been silent longer than the TTL. Touches it."""
        now = self._clock()
        self._sweep(now)
        s = self._sessions.get(key)
        if s is None or now - s.touched > self._ttl:
            if s is not None and s.task is not None:
                s.task.cancel()
            s = Session(key=key, touched=now)
            self._sessions[key] = s
        s.touched = now
        return s

    def peek(self, key: str) -> Session | None:
        return self._sessions.get(key)

    def drop(self, key: str) -> None:
        s = self._sessions.pop(key, None)
        if s is not None and s.task is not None:
            s.task.cancel()

    def _sweep(self, now: float) -> None:
        for key in [k for k, s in self._sessions.items() if now - s.touched > self._ttl]:
            self.drop(key)
        if len(self._sessions) >= self._cap:  # a flood of senders: forget the quietest
            for key in sorted(self._sessions, key=lambda k: self._sessions[k].touched)[: len(self._sessions) - self._cap + 1]:
                self.drop(key)

    def __len__(self) -> int:
        return len(self._sessions)
