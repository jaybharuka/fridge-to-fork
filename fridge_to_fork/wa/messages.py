"""Turns Meta's webhook JSON into plain Incoming records. The sender is the business-scoped user id when Meta sends one, else the phone
number: the rest of the channel treats it as an opaque key and never assumes a phone number exists. Message bodies are never logged."""

from __future__ import annotations

from dataclasses import dataclass

from .config import normalize_sender

KINDS = ("text", "image", "button", "list", "voice", "unsupported")


@dataclass(frozen=True)
class Incoming:
    sender: str          # the key: BSUID if present, else the phone number
    wamid: str
    kind: str            # text | image | button | list | voice | unsupported
    text: str = ""       # the text, a photo's caption, or the title of a chosen option
    media_id: str = ""   # for an image
    option_id: str = ""  # for a button or list reply
    reply_to: str = ""   # where replies go: the phone digits if the payload has a phone (sent as "to"), else the BSUID (sent as "recipient")
    ids: tuple[str, ...] = ()  # every identifier the payload carries for this sender: phone digits and/or BSUID (allow-list matches any)


def _ids_of(message: dict, contacts: list[dict]) -> tuple[str, ...]:
    """Every identifier for the sender, BSUID first (Meta names it user_id, and on messages from_user_id), then the phone number (from, or
    the contact's wa_id). The first is the conversation key; the allow-list accepts the sender if any of them is on it."""
    contact = next((c for c in contacts if isinstance(c, dict)), {})
    out: list[str] = []
    for candidate in (message.get("from_user_id"), message.get("user_id"), contact.get("user_id"), message.get("from"), contact.get("wa_id")):
        if isinstance(candidate, str) and candidate.strip():
            value = normalize_sender(candidate)
            if value and value not in out:
                out.append(value)
    return tuple(out)


def id_kinds(ids: tuple[str, ...]) -> str:
    """For a log line: which kinds of identifier were present, for example 'phone, bsuid'. Never the identifiers themselves."""
    kinds = [k for k, present in (("phone", any("." not in i for i in ids)), ("bsuid", any("." in i for i in ids))) if present]
    return ", ".join(kinds) or "none"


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
    ids, wamid, kind = _ids_of(message, contacts), message.get("id"), message.get("type")
    sender = ids[0] if ids else ""
    reply_to = next((i for i in ids if "." not in i), sender)
    if not sender or not isinstance(wamid, str) or not wamid:
        return None
    if kind == "reaction" or message.get("group_id") or (message.get("context") or {}).get("group_id"):
        return None  # reactions are not messages; group chats are ignored (no reply, no processing)
    if kind == "text":
        body = (message.get("text") or {}).get("body")
        return Incoming(sender, wamid, "text", ids=ids, reply_to=reply_to, text=body if isinstance(body, str) else "")
    if kind == "image":
        media_id = (message.get("image") or {}).get("id")
        if isinstance(media_id, str) and media_id:
            caption = (message.get("image") or {}).get("caption")
            return Incoming(sender, wamid, "image", ids=ids, reply_to=reply_to, media_id=media_id, text=caption if isinstance(caption, str) else "")
        return Incoming(sender, wamid, "unsupported", ids=ids, reply_to=reply_to)
    if kind == "audio" and (message.get("audio") or {}).get("voice"):
        return Incoming(sender, wamid, "voice", ids=ids, reply_to=reply_to)
    if kind == "interactive":
        interactive = message.get("interactive") or {}
        for key, name in (("button_reply", "button"), ("list_reply", "list")):
            reply = interactive.get(key)
            if isinstance(reply, dict) and isinstance(reply.get("id"), str):
                title = reply.get("title")
                return Incoming(sender, wamid, name, ids=ids, reply_to=reply_to, text=title if isinstance(title, str) else "", option_id=reply["id"])
    return Incoming(sender, wamid, "unsupported", ids=ids, reply_to=reply_to)
