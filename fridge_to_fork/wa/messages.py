"""Turns Meta's webhook JSON into plain Incoming records. The sender is the business-scoped user id when Meta sends one, else the phone
number: the rest of the channel treats it as an opaque key and never assumes a phone number exists. Message bodies are never logged."""

from __future__ import annotations

from dataclasses import dataclass

from .config import normalize_sender

KINDS = ("text", "image", "button", "list", "unsupported")


@dataclass(frozen=True)
class Incoming:
    sender: str          # the key: BSUID if present, else the phone number
    wamid: str
    kind: str            # text | image | button | list | unsupported
    text: str = ""       # the text, or the title of a chosen option
    media_id: str = ""   # for an image
    option_id: str = ""  # for a button or list reply


def _sender_of(message: dict, contacts: list[dict]) -> str:
    """BSUID first (Meta names it user_id, and on messages from_user_id), then the phone number (from, or the contact's wa_id)."""
    contact = next((c for c in contacts if isinstance(c, dict)), {})
    for candidate in (message.get("from_user_id"), message.get("user_id"), contact.get("user_id"), message.get("from"), contact.get("wa_id")):
        if isinstance(candidate, str) and candidate.strip():
            return normalize_sender(candidate)
    return ""


def parse_payload(payload: dict) -> list[Incoming]:
    """Every user message in a webhook body, in order. Status updates, reactions and malformed entries yield nothing."""
    out: list[Incoming] = []
    if not isinstance(payload, dict):
        return out
    for entry in payload.get("entry") or []:
        for change in (entry or {}).get("changes") or []:
            value = (change or {}).get("value") or {}
            contacts = value.get("contacts") or []
            for message in value.get("messages") or []:
                incoming = _parse_message(message, contacts) if isinstance(message, dict) else None
                if incoming is not None:
                    out.append(incoming)
    return out


def _parse_message(message: dict, contacts: list[dict]) -> Incoming | None:
    sender, wamid, kind = _sender_of(message, contacts), message.get("id"), message.get("type")
    if not sender or not isinstance(wamid, str) or not wamid:
        return None
    if kind == "reaction":
        return None
    if kind == "text":
        body = (message.get("text") or {}).get("body")
        return Incoming(sender, wamid, "text", text=body if isinstance(body, str) else "")
    if kind == "image":
        media_id = (message.get("image") or {}).get("id")
        if isinstance(media_id, str) and media_id:
            return Incoming(sender, wamid, "image", media_id=media_id)
        return Incoming(sender, wamid, "unsupported")
    if kind == "interactive":
        interactive = message.get("interactive") or {}
        for key, name in (("button_reply", "button"), ("list_reply", "list")):
            reply = interactive.get(key)
            if isinstance(reply, dict) and isinstance(reply.get("id"), str):
                title = reply.get("title")
                return Incoming(sender, wamid, name, text=title if isinstance(title, str) else "", option_id=reply["id"])
    return Incoming(sender, wamid, "unsupported")
