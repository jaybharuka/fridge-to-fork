"""The ONE place the WhatsApp channel can place an order, and the record that makes sure a tap places at most one.

Only bot_confirm.py's confirm handler calls Ordering.execute (tests/test_wa_no_checkout.py fails if anything else in the wa package
names checkout, or if anything but that handler calls execute). It wraps the same Instamart checkout the web app uses, through the same
swiggy_common.guarded_checkout (so the outcome classification, the replay cache and the one-at-a-time rule are the web path's own),
and adds a persisted record of every attempt:

    staged  (a confirm step is on screen)     written when the user taps Place order
    sent    (written BEFORE Swiggy is called)  by one atomic compare-and-set, so a double tap or a webhook retry gives ONE call
    placed / failed / not_sent / unknown      the outcome, written by the guard's persistence hook (also on cancellation)

A restart between sent and the outcome reads back as unknown and is never retried. While an attempt is in flight or unknown, the same
user cannot start another checkout; reconcile() looks the order up in Swiggy's own active-orders list to settle it.
Nothing here logs a token, a message, an address or a phone number: ids and codes only.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import timedelta

from .. import instamart, instamart_orders
from ..swiggy_common import SwiggyError, guarded_checkout

log = logging.getLogger("wa.ordering")

CLEAR_AFTER = timedelta(hours=1)         # an unknown attempt with a readable orders list and no new order is let go after this
CLEAR_AFTER_BLIND = timedelta(hours=2)      # ... and after this when we never got a baseline to compare against
_STATE_FOR = {"placed": "placed", "failed": "failed"}  # every other outcome status (unknown, partial, pending_payment) is "unknown"


class Ordering:
    def __init__(self) -> None:
        self.live: set[str] = set()  # review ids whose checkout is running in THIS process; a `sent` row not in here was interrupted

    async def active_ids(self, token: str) -> list[str] | None:
        """The active order ids right now, or None when the list could not be read."""
        try:
            listing = await instamart_orders.list_orders(token, True)
        except Exception:  # noqa: BLE001 - a baseline we cannot get only makes reconciling slower, never wrong
            return None
        return [o["orderId"] for o in listing.get("orders") or [] if o.get("orderId")]

    async def execute(self, db, kh: str, token: str, review_id: str, address_id: str, expected_total: str, payment_key: str) -> dict:
        """Places the order for a confirmed review. Returns {"kind": "refused", "why": ...} when nothing was sent because the attempt was
        not allowed to go (used, expired, blocked, missing), {"kind": "not_sent", "code", "message"} when the checkout stopped before
        anything left, or {"kind": "outcome", "outcome": {...}} with the guard's own classification."""
        before = await self.active_ids(token)
        self.live.add(review_id)  # before the row can read "sent", so no sweep can mistake this running attempt for an interrupted one
        verdict = await db.send_attempt(kh, review_id, before)  # the compare-and-set: from here the attempt is "sent"
        if verdict != "ok":
            self.live.discard(review_id)
            return {"kind": "refused", "why": verdict}

        holder: dict = {}

        async def persist(run, outcome, error_code):
            holder["run"] = run
            if outcome is None:  # stopped before anything was sent (or the token was refused): nothing was ordered
                ok = await db.finish_attempt(kh, review_id, "not_sent", {"status": "not_sent", "code": error_code}, [])
            else:
                outcome = _doubt(run, outcome)
                ok = await db.finish_attempt(kh, review_id, _STATE_FOR.get(outcome["status"], "unknown"), _public(outcome), list(outcome.get("orderIds") or []))
            if not ok:
                log.warning("[CHECKOUT] attempt record was not updated (row no longer in the sent state)")

        try:
            outcome = await guarded_checkout(
                "instamart", token, review_id,
                lambda run: instamart._checkout_locked(token, address_id, expected_total, payment_key, run),
                lambda outcome, run: instamart._verify(token, outcome, run.before),
                persist=persist,
            )
            return {"kind": "outcome", "outcome": _public(_doubt(holder.get("run"), outcome))}
        except SwiggyError as e:
            if e.code == "checkout_in_progress":  # the guard refused before its own try block: no hook call, and nothing was sent
                await db.finish_attempt(kh, review_id, "not_sent", {"status": "not_sent", "code": e.code}, [])
            return {"kind": "not_sent", "code": e.code, "message": e.message}
        finally:
            self.live.discard(review_id)

    async def reconcile(self, db, kh: str, token: str, now) -> dict | None:
        """Settles this user's unknown attempt if Swiggy's list can. Returns None when there is nothing blocking, else
        {"state": "placed"|"cleared"|"blocked", "order_ids": [...], "attempt": row}."""
        await db.mark_stale_sent(self.live)
        row = await db.blocking_attempt(kh)
        if row is None:
            return None
        if row["state"] == "sent":  # genuinely running right now in this process
            return {"state": "blocked", "order_ids": [], "attempt": row}
        active = await self.active_ids(token)
        before = row.get("before_ids")
        age = now - (row.get("sent_at") or row["created_at"])
        if active is not None and before is not None:
            new = [i for i in active if i not in before]
            if new:
                await db.resolve_attempt(kh, row["review_id"], "placed", new)
                return {"state": "placed", "order_ids": new, "attempt": row}
            if age >= CLEAR_AFTER:
                await db.resolve_attempt(kh, row["review_id"], "cleared", [])
                return {"state": "cleared", "order_ids": [], "attempt": row}
        elif active is not None and age >= CLEAR_AFTER_BLIND:
            await db.resolve_attempt(kh, row["review_id"], "cleared", [])
            return {"state": "cleared", "order_ids": [], "attempt": row}
        return {"state": "blocked", "order_ids": [], "attempt": row}


def _doubt(run, outcome: dict) -> dict:
    """A "failed" after the request left, when we never managed to read the orders list beforehand, cannot be told from an order that
    went through: treat it as unknown (no Try again button) rather than as definitely not placed."""
    if outcome.get("status") == "failed" and run is not None and getattr(run, "sent", False) and getattr(run, "before", None) is None:
        return {**outcome, "status": "unknown", "message": None}
    return outcome


def _public(outcome: dict) -> dict:
    """What is kept and shown from the guard's outcome: status, ids, message, verified flag, total. Nothing else."""
    return {k: outcome.get(k) for k in ("status", "orderIds", "message", "verified", "total")}
