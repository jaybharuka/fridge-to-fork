"""What of a conversation survives a restart: the step and the small facts behind the menus on screen. Never a photo, never a message, never
the Swiggy token (that has its own sealed table). Timestamps are wall-clock seconds (the in-memory ones are monotonic and mean nothing later)."""

from __future__ import annotations

from .state import Session, Step

_FIELDS = ("dish", "suggestions", "recommended", "chosen", "retry", "order", "saved_view", "resume", "reply_to", "found")


def to_context(s: Session, now_wall: float | None = None) -> dict:
    ctx = {name: getattr(s, name) for name in _FIELDS}
    ctx["offered"] = sorted(s.offered)
    return ctx


def apply(s: Session, state: str, ctx: dict) -> str | None:
    """Loads a saved copy into a fresh session. Returns a 'notice' key when the saved state could not be resumed as it was."""
    try:
        step = Step(state)
    except ValueError:
        return None
    for name in _FIELDS:
        if name in ctx:
            setattr(s, name, ctx[name])
    s.offered = set(ctx.get("offered") or [])
    s.step = step
    if step is Step.SCANNING:  # the scan was running in the process that is gone
        s.step, s.offered, s.retry = Step.IDLE, set(), None
        return "scan_lost"
    if step is Step.COLLECTING_PHOTOS:  # photos are never stored
        s.step, s.offered = Step.IDLE, set()
        return "photos_lost"
    s.retry = None  # a restart forgets the "Try again" window
    return None
