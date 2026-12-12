"""The chat's command vocabulary. A message is a command only if, after lower-casing and dropping punctuation, it IS one of these phrases
(or a command with a number or word after it): a dish called "help me with eggs" is a dish, not help. Greetings are help, never dishes."""

from __future__ import annotations

import re
from dataclasses import dataclass

_PUNCT = re.compile(r"[^\w\s]", re.UNICODE)

GREETINGS = {
    "hi", "hii", "hiii", "hello", "hey", "heya", "hola", "yo", "namaste", "namaskar", "start", "get started", "hi there", "hello there",
    "hey there", "good morning", "good afternoon", "good evening", "gm", "sup", "howdy",
}
PHRASES = {
    "help": {"help", "what can you do", "how does this work", "how do i use this", "commands", "options", "info", "i need help"},
    "menu": {"menu", "home", "main menu", "what next", "whats next"},
    "start_over": {"start over", "startover", "restart", "reset", "new scan", "begin again", "start again", "new"},
    "cancel": {"cancel", "never mind", "nevermind", "forget it", "abort"},
    "back": {"back", "go back", "previous", "undo"},
    "stop": {"stop", "unsubscribe", "quit"},
    "orders": {"my orders", "orders", "order status", "my order", "track order", "track my order", "where is my order"},
    "saved": {"saved", "saved recipes", "my recipes", "my saved recipes", "recipes", "favourites", "favorites"},
    "prefs": {"preferences", "preference", "prefs", "my preferences", "settings", "my settings"},
    "delete_data": {"delete my data", "delete data", "erase my data", "forget me", "delete everything", "delete my account"},
    "logout": {"logout", "log out", "sign out", "disconnect swiggy", "disconnect", "unlink swiggy"},
    "login": {"login", "log in", "connect swiggy", "sign in", "link swiggy"},
    "address": {"change address", "address", "my address", "change delivery address"},
    "yes": {"yes", "y", "yep", "yeah", "ok", "okay", "confirm", "sure", "go ahead"},
    "no": {"no", "n", "nope", "nah"},
    "done": {"done", "thats all", "finished"},
    "menu_scan": {"scan my fridge", "scan fridge", "scan"},
    "menu_dish": {"cook a dish by name", "type a dish"},
    "popular": {"show popular dishes", "popular dishes", "popular"},
    "order_again": {"order again", "reorder", "re order", "order the same again", "repeat order", "same again"},
}
_LOOKUP = {phrase: name for name, phrases in PHRASES.items() for phrase in phrases}
_WITH_ARG = re.compile(r"^(budget|change|remove|qty|quantity|servings|diet|spice|code)\s+(.+)$")


@dataclass(frozen=True)
class Command:
    name: str
    arg: str = ""


def normalize(text: str) -> str:
    return " ".join(_PUNCT.sub("", text.lower().replace("'", "")).split())


def is_greeting(text: str) -> bool:
    return normalize(text) in GREETINGS


def has_letters_or_digits(text: str) -> bool:
    """False for emoji-only or punctuation-only messages."""
    return any(c.isalnum() for c in text)


_CONFIRM_TOTAL = re.compile(r"^\s*confirm\s+(?:rs\.?\s*|inr\s*)?\u20b9?\s*(\d[\d,]*(?:\.\d{1,2})?)\s*$", re.IGNORECASE)


def parse(text: str) -> Command | None:
    m = _CONFIRM_TOTAL.match(text)
    if m:  # parsed before normalize(): that drops the decimal point. A bare "confirm" or "yes" stays an ordinary yes, which never orders.
        return Command("confirm_total", m.group(1).replace(",", ""))
    n = normalize(text)
    if not n:
        return None
    if n in GREETINGS:
        return Command("welcome")
    if n in _LOOKUP:
        return Command(_LOOKUP[n])
    m = _WITH_ARG.match(n)
    if m:
        return Command(m.group(1) if m.group(1) != "quantity" else "qty", m.group(2))
    if re.fullmatch(r"\d{3} ?\d{3}", n):  # a login code, also when typed as 123 456: never forwarded as a dish name
        return Command("code", n.replace(" ", ""))
    if re.fullmatch(r"\d{1,2}", n):
        return Command("number", n)
    return None
