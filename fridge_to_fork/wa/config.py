"""Settings for the WhatsApp channel, all from environment variables and read on every use (so a test or a redeploy changes them without
a restart of the module). Secrets are never logged: see tag() for the only form of a sender id that may appear in a log line."""

import hashlib
import os

DEFAULT_GRAPH_VERSION = "v21.0"
DEFAULT_GRAPH_BASE = "https://graph.facebook.com"


def enabled() -> bool:
    """Kill switch. Off unless WA_ENABLED is exactly 1, true or yes."""
    return os.environ.get("WA_ENABLED", "").strip().lower() in {"1", "true", "yes"}


def normalize_sender(value: str) -> str:
    """Phone numbers arrive as digits, people write them with + and spaces; a BSUID (for example US.123) is kept as it is."""
    value = (value or "").strip()
    return value if "." in value else "".join(c for c in value if c.isdigit())


def allowed_users() -> frozenset[str]:
    """WA_ALLOWED_USERS, comma-separated. Empty means nobody."""
    raw = os.environ.get("WA_ALLOWED_USERS", "")
    return frozenset(normalize_sender(p) for p in raw.split(",") if p.strip())


def log_rejected_ids() -> bool:
    """Owner setup only: WA_LOG_REJECTED_SENDER_IDS=1 logs the raw identifiers of rejected senders so the owner can copy theirs into
    WA_ALLOWED_USERS. Off by default; turn it off again afterwards (the ids are phone numbers)."""
    return os.environ.get("WA_LOG_REJECTED_SENDER_IDS", "").strip() == "1"


def access_token() -> str:
    return os.environ.get("WHATSAPP_ACCESS_TOKEN", "")


def app_secret() -> str:
    return os.environ.get("WHATSAPP_APP_SECRET", "")


def verify_token() -> str:
    return os.environ.get("WHATSAPP_VERIFY_TOKEN", "")


def phone_number_id() -> str:
    return os.environ.get("WHATSAPP_PHONE_NUMBER_ID", "")


def graph_version() -> str:
    return os.environ.get("WHATSAPP_GRAPH_VERSION", "").strip() or DEFAULT_GRAPH_VERSION


def graph_base() -> str:
    return (os.environ.get("WHATSAPP_GRAPH_BASE", "").strip() or DEFAULT_GRAPH_BASE).rstrip("/")


def app_base_url() -> str:
    """The web app's address for the 'open the app' link; empty means the link is left out."""
    return os.environ.get("APP_BASE_URL", "").strip().rstrip("/")


def _int(name: str, default: int) -> int:
    try:
        value = int(os.environ.get(name, ""))
    except ValueError:
        return default
    return value if value > 0 else default


def messages_per_minute() -> int:
    return _int("WA_MESSAGES_PER_MINUTE", 20)


def swiggy_open_url() -> str:
    """Where the Open Instamart button goes. Unset: Instamart's page. Set to empty: no button, the text-only message is used."""
    value = os.environ.get("WA_SWIGGY_OPEN_URL")
    return "https://www.swiggy.com/instamart" if value is None else value.strip()


def searches_per_minute() -> int:
    """Instamart searches one person can start from add phrases and the pantry list per minute."""
    return _int("WA_SEARCHES_PER_MINUTE", 6)


def scans_per_hour() -> int:
    return _int("WA_SCANS_PER_HOUR", 5)


def max_concurrent_scans() -> int:
    return _int("WA_MAX_CONCURRENT_SCANS", 2)


def ordering_enabled() -> bool:
    """The kill switch for placing orders from the chat (default OFF). Off: no Place order button anywhere, the cart flow ends at Pay in Swiggy."""
    return os.environ.get("WA_ORDERING_ENABLED", "").strip().lower() in {"1", "true", "yes"}


def max_order_value() -> int:
    """Rupees. A cart whose total is above this can only be paid in the Swiggy app."""
    return _int("WA_MAX_ORDER_VALUE", 500)


def max_orders_per_day() -> int:
    """Orders one person can place from the chat in 24 hours."""
    return _int("WA_MAX_ORDERS_PER_DAY", 2)


def tag(sender: str) -> str:
    """The only form of a sender id that is ever logged: eight hex characters of its SHA-256."""
    return hashlib.sha256(sender.encode()).hexdigest()[:8]
