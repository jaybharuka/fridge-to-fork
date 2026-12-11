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
    reply_to: str = ""                                  # the address replies are sent to (see messages.Incoming.reply_to)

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
