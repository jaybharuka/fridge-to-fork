"""
What Swiggy's Instamart (/im) and Food (/food) MCP servers have in common, so the two integrations cannot drift apart:

  * transport and the `{success, data | error}` envelope (domain failures arrive as HTTP 200 + success:false)
  * saved addresses (get_addresses is one shared tool) and the compound-address-id rule
  * payment choices: get_payment_options is one shared tool, so the classification of its methods is too
  * the checkout guards: a replay cache keyed by idempotency key and one in-flight order per account

Every rule here was confirmed against a real account or Swiggy's reference docs; see the comments.
"""

import asyncio
import hashlib
import json
import logging
import re
import time
from contextlib import asynccontextmanager
from urllib.parse import urlsplit

import httpx
from fastapi.responses import JSONResponse
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client
from mcp.shared.exceptions import McpError

log = logging.getLogger("uvicorn.error")

# Cash is normally taken from get_payment_options.cod.id (echoed exactly); this is only the fallback if it is blank.
COD_FALLBACK_ID = "Cash"


class SwiggyError(Exception):
    """`code` is stable for the frontend; `message` is safe to show the user."""

    def __init__(self, code: str, message: str, status: int = 200, tool: str | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status
        self.tool = tool  # the Swiggy tool that refused, when known (used to file a report)


def error_response(exc: SwiggyError) -> JSONResponse:
    error = {"code": exc.code, "message": exc.message, **({"tool": exc.tool} if exc.tool else {})}
    return JSONResponse({"ok": False, "error": error}, status_code=exc.status)


# ---------------------------------------------------------------------------
# Transport + envelope handling
# ---------------------------------------------------------------------------

_AUTH_RE = re.compile(r"\b401\b|unauthori[sz]ed|unauthenticated|token[_ ]expired|invalid_token|-32001", re.I)
_DOMAIN_CODES = {
    "MIN_ORDER_NOT_MET": "min_order_not_met",
    "ADDRESS_NOT_SERVICEABLE": "unserviceable",
    "ITEM_OUT_OF_STOCK": "out_of_stock",
    "CART_EXPIRED": "cart_expired",
}


def _leaves(exc: BaseException):
    if isinstance(exc, BaseExceptionGroup):
        for inner in exc.exceptions:
            yield from _leaves(inner)
    else:
        yield exc


def _translate(exc: Exception) -> SwiggyError:
    if isinstance(exc, SwiggyError):
        return exc
    leaves = list(_leaves(exc))
    # The transport's task group wraps whatever the session body raises, so a real Swiggy answer (address not serviceable, cart
    # changed, ...) arrives here inside an ExceptionGroup. It is not a network failure: hand it on unchanged.
    for leaf in leaves:
        if isinstance(leaf, SwiggyError):
            return leaf
    for leaf in leaves:
        if isinstance(leaf, httpx.HTTPStatusError) and leaf.response.status_code == 401:
            return SwiggyError("auth_required", "Connect your Swiggy account to continue.", 401)
        if _AUTH_RE.search(str(leaf)):
            return SwiggyError("auth_required", "Connect your Swiggy account to continue.", 401)
    log.error("[SWIGGY] transport failure: %s", "; ".join(f"{type(x).__name__}: {x}"[:200] for x in leaves))
    return SwiggyError("upstream_unavailable", "Couldn't reach Swiggy. Please try again.", 502)


@asynccontextmanager
async def open_session(url: str, token: str):
    headers = {"Authorization": f"Bearer {token}"}
    try:
        async with streamablehttp_client(url, headers=headers) as (read, write, _):
            async with ClientSession(read, write) as session:
                await session.initialize()
                yield session
    except Exception as exc:
        raise _translate(exc) from exc


def _payload(result) -> dict:
    structured = getattr(result, "structuredContent", None)
    if isinstance(structured, dict):
        inner = structured.get("result")
        return inner if set(structured) == {"result"} and isinstance(inner, dict) else structured
    for block in getattr(result, "content", None) or []:
        text = getattr(block, "text", None)
        if not text:
            continue
        try:
            parsed = json.loads(text)
        except ValueError:
            return {"success": not getattr(result, "isError", False), "message": text}
        if isinstance(parsed, dict):
            return parsed
    return {}


GENERIC_REJECTION = "Swiggy rejected the request."


def _error_message(payload: dict) -> str | None:
    """The message of a failed tool call, wherever Swiggy put it: `error.message` (the documented envelope), `error` as a
    string, a top-level `message`, or `data.statusMessage` / `data.message` (the mutating cart tools document a
    statusCode + statusMessage inside `data`). None when the payload carries none of them."""
    err = payload.get("error")
    data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
    candidates = [
        err.get("message") if isinstance(err, dict) else err,
        err.get("description") if isinstance(err, dict) else None,
        payload.get("message"),
        data.get("statusMessage"),
        data.get("message"),
    ]
    found = next((c for c in candidates if isinstance(c, str) and c.strip()), None)
    return found.strip() if found else None


def _tool_error(payload: dict) -> SwiggyError:
    message = _error_message(payload) or GENERIC_REJECTION
    if _AUTH_RE.search(message):
        return SwiggyError("auth_required", "Connect your Swiggy account to continue.", 401)
    for marker, code in _DOMAIN_CODES.items():
        if marker in message:
            return SwiggyError(code, message)
    return SwiggyError("tool_error", message)


async def _call(session: ClientSession, name: str, **arguments) -> dict:
    """One MCP tool call. Returns the envelope's `data`; raises on isError OR success:false."""
    try:
        result = await session.call_tool(name, arguments)
    except McpError as exc:  # protocol-level refusal, e.g. a tool that isn't rolled out for this account
        raise SwiggyError("tool_error", f"{name}: {exc}", tool=name) from exc
    payload = _payload(result)
    if getattr(result, "isError", False) or payload.get("success") is False:
        error = _tool_error(payload)
        error.tool = name
        if error.message == GENERIC_REJECTION:
            # Swiggy refused without a readable message: keep the body so the reason can be read from the log (a failure
            # payload carries no personal data). Truncated; the browser only ever sees the generic sentence.
            log.warning("[SWIGGY][diag] %s refused with no readable message: payload=%.700s", name, json.dumps(payload, default=str, ensure_ascii=False))
        raise error
    data = payload.get("data")
    return data if isinstance(data, dict) else payload


def _num(value) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        match = re.search(r"\d+(?:\.\d+)?", value.replace(",", ""))
        return float(match.group()) if match else None
    return None


# ---------------------------------------------------------------------------
# Addresses
# ---------------------------------------------------------------------------

def _public_address(a: dict) -> dict:
    """The address as the frontend sees it. The phone number never leaves the server."""
    return {
        "id": a["id"],
        "label": a.get("addressTag") or (a.get("addressCategory") or "").replace("_", " ").title() or "Saved address",
        "addressLine": a.get("addressLine", ""),
        "category": a.get("addressCategory"),
    }


def _pick_address(addresses: list[dict]) -> dict:
    """Recipe: pick "Home" if present, else the first saved address."""
    def is_home(a: dict) -> bool:
        return "home" in f"{a.get('addressTag', '')} {a.get('addressCategory', '')}".lower()

    return _public_address(next((a for a in addresses if is_home(a)), addresses[0]))


MAX_ADDRESS_PAGES = 3  # get_addresses pages by 10; more than 30 saved addresses is not a real case


async def _saved_addresses(session: ClientSession) -> list[dict]:
    """Raw saved addresses (with phone numbers, server-side only), following get_addresses pagination."""
    found: list[dict] = []
    for page in range(1, MAX_ADDRESS_PAGES + 1):
        data = await _call(session, "get_addresses", page=page, pageSize=10)
        found += [a for a in data.get("addresses") or [] if a.get("id")]
        if not (data.get("pagination") or {}).get("hasMore"):
            break
    return found


async def _resolve_address(session: ClientSession, address_id: str | None) -> dict:
    """The user's chosen address, verified against their saved list, else the Home/first default."""
    addresses = await _saved_addresses(session)
    if not addresses:
        raise SwiggyError("no_address", "Add a delivery address first, then try again.")
    if address_id is None:
        return _pick_address(addresses)
    match = next((a for a in addresses if a["id"] == address_id), None)
    if match is None:
        raise SwiggyError("address_not_found", "That address isn't saved on your Swiggy account anymore. Choose another.")
    return _public_address(match)


_COMPOUND_SEP = "__"


def _same_id(a, b) -> bool:
    """Ids compare as strings: Swiggy documents them as strings, but nothing guarantees one tool doesn't
    hand back 123 where another hands back "123", and a type difference is not an address change."""
    return a is not None and b is not None and str(a).strip() == str(b).strip()


def _same_address_id(full_id, other_id) -> bool:
    """Is `other_id` the same Swiggy address as `full_id`?

    Confirmed on a real account: get_addresses returns compound ids ("<base>__<token>") while get_cart's
    selectedAddressDetails.id reports only the base. So `other_id` matches when it is identical, or when it
    is exactly the part of `full_id` before its FIRST "__". Deliberately narrow: not an arbitrary prefix or
    substring, not the reverse direction, not a different token on the same base. Anything else is a real
    mismatch and still blocks.
    """
    if _same_id(full_id, other_id):
        return True
    if full_id is None or other_id is None:
        return False
    base, sep, _ = str(full_id).strip().partition(_COMPOUND_SEP)
    other = str(other_id).strip()
    return bool(sep and other and base == other)


# ---------------------------------------------------------------------------
# Payment choices (get_payment_options is one tool shared by every Swiggy server)
# ---------------------------------------------------------------------------

def _view_methods(view: dict) -> list[dict]:
    """The payment methods a PaymentOptionsView lists: allMethods, else the platform groups' methods."""
    return view.get("allMethods") or [
        m for group in (view.get("platforms") or {}).values() for m in (group or {}).get("methods") or []
    ]


# Friendly names for UPI app URI schemes, used only when Swiggy sends no displayName.
_UPI_APP_NAMES = {
    "gpay": "Google Pay", "phonepe": "PhonePe", "paytmmp": "Paytm", "bhim": "BHIM", "credpay": "CRED", "super": "super.money",
}


def _method_kind(m: dict) -> str | None:
    """Is this method a UPI "qr" or an app "intent"? Swiggy's types make `kind` optional and a real account
    sends none at all, so: use `kind` when it is valid, else classify by `groupName` (real values seen: "UPI",
    "COD", "SWIGGYPAY") and the id. Inside the UPI group an id with a URI scheme ("gpay://upi/") is an app,
    and an id naming a QR ("PayWithQR") is the QR method. Anything else is not something we can complete."""
    kind = m.get("kind")
    if kind in ("qr", "intent"):
        return kind
    if str(m.get("groupName") or "").strip().casefold() != "upi":
        return None
    method_id = str(m.get("id") or "")
    if "://" in method_id:
        return "intent"
    if "qr" in method_id.casefold():
        return "qr"
    return None


def _intent_label(m: dict) -> str:
    if m.get("displayName"):
        return m["displayName"]
    scheme = str(m.get("id") or "").partition("://")[0].casefold()
    return _UPI_APP_NAMES.get(scheme) or (f"UPI app ({scheme})" if scheme else "UPI app")


def _explain_methods(view: dict) -> list[str]:
    """One entry per method Swiggy listed, with how it was classified and why it was offered or dropped
    (mirrors _payment_options)."""
    seen_qr, out = False, []
    for m in _view_methods(view)[:20]:
        method_id, kind, enabled, group = m.get("id"), m.get("kind"), m.get("enabled"), m.get("groupName")
        as_kind = _method_kind(m)
        if enabled is False:
            why = "dropped: enabled=false"
        elif not method_id:
            why = "dropped: no id"
        elif as_kind == "qr":
            why = "dropped: extra qr" if seen_qr else "offered"
            seen_qr = True
        elif as_kind == "intent":
            why = "offered"
        elif str(group or "").strip().casefold() == "cod":
            why = "dropped: cash is offered from the cod object"
        else:
            why = f"dropped: not a UPI qr/app method (group={group!r})"
        out.append(f"{method_id!r} kind={kind!r} enabled={enabled!r} group={group!r} as={as_kind!r} -> {why}")
    return out


def _payment_options(view: dict | None) -> list[dict]:
    """PaymentOptionsView -> the choices this app can complete. `methodId` is echoed to
    checkout exactly as Swiggy returned it (never reconstructed). One UPI-QR choice at most:
    its bridgeUrl page offers both a scannable QR and an "open in your UPI app" button."""
    view = view or {}
    options: list[dict] = []
    cod = view.get("cod") or {}
    if cod.get("available"):
        options.append({
            "key": "cod", "type": "cod",
            "label": cod.get("displayName") or "Cash on delivery",
            "methodId": cod.get("id") or COD_FALLBACK_ID,
        })
    has_qr = False
    for m in _view_methods(view):
        if m.get("enabled") is False or not m.get("id"):
            continue
        kind = _method_kind(m)
        if kind == "qr" and not has_qr:
            has_qr = True
            options.append({"key": "upi_qr", "type": "upi_qr", "label": m.get("displayName") or "Pay with UPI (scan QR)", "methodId": m["id"]})
        elif kind == "intent":
            options.append({"key": f"upi_intent:{m['id']}", "type": "upi_intent", "label": _intent_label(m), "methodId": m["id"]})
    return options


async def _fetch_payment(
    session: ClientSession, embedded_view: dict | None, *, tag: str, stage: str, cart_note: str, **tool_args
) -> dict:
    """Live payment choices for the current cart. The cart response embeds the same view (`paymentOptions`),
    used as a fallback if get_payment_options itself is unavailable or comes back empty."""
    view: dict | None = None
    source, tool_error = "get_payment_options", None
    try:
        view = await _call(session, "get_payment_options", **tool_args)
    except SwiggyError as exc:
        if exc.code == "auth_required":
            raise
        source, tool_error = "none", exc.message
    options = _payment_options(view)
    if not options and embedded_view:
        view = embedded_view
        options = _payment_options(view)
        source = "cart.paymentOptions (fallback)"
    _log_payment_view(tag, stage, source, tool_error, view, options, cart_note)
    return {"options": options, "amount": (view or {}).get("paymentAmount")}


def _describe_view_extras(view: dict) -> str:
    """The parts of a PaymentOptionsView the classifier does NOT read, so "no cash offered" can be told from "cash is
    somewhere we don't look". Food's view (get_food_cart docs) adds upiMethods, allGroups[{group_name, display_name,
    methods}] (snake_case, unlike groupName) and markdown. Ids, group names and field types only; nothing personal."""
    def ids(methods) -> list[str]:
        return [str(m.get("id")) for m in methods if isinstance(m, dict)][:20] if isinstance(methods, list) else []

    groups_raw = view.get("allGroups")
    groups = [
        {"group": g.get("group_name") or g.get("groupName"), "display": g.get("display_name") or g.get("displayName"), "ids": ids(g.get("methods"))}
        for g in (groups_raw if isinstance(groups_raw, list) else []) if isinstance(g, dict)
    ]
    platforms = {name: ids(g.get("methods")) for name, g in (view.get("platforms") or {}).items() if isinstance(g, dict)}
    return (
        f"allGroups={groups} upiMethods={ids(view.get('upiMethods'))} platform_ids={platforms} "
        f"placeOrderToolName={view.get('placeOrderToolName')!r} field_types={ {k: type(v).__name__ for k, v in view.items()} }"
    )


def _log_payment_view(tag: str, stage: str, source: str, tool_error: str | None, view: dict | None, options: list[dict], cart_note: str) -> None:
    """Diagnostic: exactly what Swiggy listed before our filtering, next to the cart's value, so "Swiggy offered
    only cash" can be told from "we filtered a method out". Identifiers and amounts only; nothing personal."""
    view = view if isinstance(view, dict) else {}
    platforms = {name: len((group or {}).get("methods") or []) for name, group in (view.get("platforms") or {}).items()}
    log.warning(
        "[%s][diag] payment options (%s): source=%s tool_error=%r view_keys=%s cod=%s allMethods=%d platform_methods=%s "
        "paymentAmount=%r | offered=%s | methods=%s | extras: %s | cart: %s",
        tag, stage, source, tool_error, sorted(view), view.get("cod"), len(view.get("allMethods") or []), platforms,
        view.get("paymentAmount"), [o["key"] for o in options], _explain_methods(view), _describe_view_extras(view), cart_note,
    )


# ---------------------------------------------------------------------------
# Checkout guards (in-process; fine for the single Render instance, WEB_CONCURRENCY=1)
# ---------------------------------------------------------------------------

_attempts: dict[str, tuple[float, dict]] = {}  # idempotency key -> (time, result)
_inflight: set[str] = set()  # accounts with a checkout running (shared by Instamart and Food on purpose)
ATTEMPT_TTL_SECONDS = 6 * 3600


def _account(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()[:16]


def _remember(key: str, result: dict) -> dict:
    now = time.time()
    for k in [k for k, (t, _) in _attempts.items() if now - t > ATTEMPT_TTL_SECONDS]:
        del _attempts[k]
    _attempts[key] = (now, result)
    return result


def _outcome(
    status: str, message: str, order_ids: list[str] | None = None, verified: bool = False, total=None, payment: dict | None = None
) -> dict:
    return {"status": status, "orderIds": order_ids or [], "message": message, "verified": verified, "total": total, "payment": payment}


# ---------------------------------------------------------------------------
# The checkout guard: what any failure means once the request may have been sent (shared by Instamart and Food)
# ---------------------------------------------------------------------------

UNKNOWN_MESSAGE = "We couldn't confirm whether the order went through. Check the Swiggy app before trying again."
NOT_SENT_MESSAGE = "Couldn't reach Swiggy, so nothing was ordered. Please try again."


class CheckoutRun:
    """What one checkout attempt has learned so far, shared between its body and the guard around it.

    `sent` flips to True immediately BEFORE the checkout tool call is awaited, and that is where "the request may have been sent"
    begins: everything earlier (reading the cart, checking the address, the total, the payment option, the order snapshot) cannot
    place an order, so a failure there is a plain failure. From that point on a failure cannot tell us whether Swiggy acted, so
    it must never be reported as "not placed"."""

    def __init__(self, kind: str):
        self.kind = kind
        self.sent = False
        self.before: set[str] | None = None   # active order ids taken just before the request, for the re-check
        self.payment = "-"                    # cod / upi_qr / upi_intent
        self.status_raw: str | None = None    # the status string Swiggy's checkout answered with, exactly as sent
        self.error_code: str | None = None
        self.outcome: dict | None = None      # the definite answer, as soon as there is one
        self.ctx: dict = {}                   # whatever the product's own re-check needs (Food: the resolved address id)


def raw_status(*values) -> str | None:
    """Swiggy's own status strings from a checkout answer, joined, with line breaks stripped and the length capped.
    Logged as-is on purpose: we have never seen the real values, and this is how we learn them."""
    parts = [str(v) for v in values if v not in (None, "")]
    return " / ".join(parts).replace("\n", " ").replace("\r", " ")[:80] if parts else None


def _outcome_label(outcome: dict) -> str:
    status = outcome.get("status")
    if status == "placed":
        return "placed" if outcome.get("verified") else "unverified"
    return str(status)


def log_checkout(run: CheckoutRun, outcome: dict | None, started: float, *, error_code: str | None = None, replayed: bool = False) -> None:
    """One structured line per checkout outcome: order type, payment, Swiggy's raw status, error code, order ids, whether it was
    verified, what the client was told, how long it took. Ids and codes only: no names, phones or addresses."""
    label = _outcome_label(outcome) if outcome else "failed"
    ids = ",".join(outcome.get("orderIds") or []) if outcome else ""
    log.warning(
        "[CHECKOUT] kind=%s payment=%s sent=%s status_raw=%s error_code=%s order_ids=%s verified=%s outcome=%s%s elapsed=%.2fs",
        run.kind, run.payment, "yes" if run.sent else "no", repr(run.status_raw) if run.status_raw else "-",
        error_code or run.error_code or "-", ids or "-", "yes" if (outcome or {}).get("verified") else "no", label,
        " replayed=yes" if replayed else "", time.monotonic() - started,
    )


async def _persist(persist, run: CheckoutRun, outcome: dict | None, error_code: str | None) -> None:
    """Calls the optional persistence hook; whatever it does, it can never change what the checkout returns or raises."""
    if persist is None:
        return
    try:
        await persist(run, outcome, error_code)
    except Exception as exc:  # noqa: BLE001 - recording is best effort; the outcome the caller gets is already decided
        log.error("[CHECKOUT] persistence hook failed (%s)", type(exc).__name__)


async def guarded_checkout(kind: str, token: str, key: str, locked, recheck, persist=None) -> dict:
    """Run one checkout under the guards both products share, and decide what every kind of failure means.

    - A key seen before returns its stored result: a replayed click or retry never places an order twice.
    - One checkout at a time per account.
    - `locked(run)` does the work and returns an outcome. A failure BEFORE the request is sent (cart, address, total, payment,
      auth, or the network) is raised as a plain failure and is not stored, so the user can fix it and order again.
    - A failure AFTER the request may have been sent, other than an expired session, is never a plain failure: the order may
      exist. If the call had already produced an answer, that answer stands (the session closing badly afterwards cannot undo it);
      otherwise the outcome is "unknown", re-checked against Swiggy's order list through `recheck(outcome, run)`.
    - Whatever the outcome after a send (including a cancelled request), it is stored under the key, so resending the same key
      cannot run checkout a second time.
    - `persist` (default None, which changes nothing): an optional async hook `persist(run, outcome, error_code)` called once when this
      call has reached its end, whichever way: `outcome` is the stored result, or None with the error code when the checkout failed
      before anything was sent. The WhatsApp channel uses it to keep its own record; the web path never passes it."""
    started = time.monotonic()
    run = CheckoutRun(kind)
    if key in _attempts:
        cached = _attempts[key][1]
        log_checkout(run, cached, started, replayed=True)
        return cached
    account = _account(token)
    if account in _inflight:
        error = SwiggyError("checkout_in_progress", "An order is already being placed. Give it a moment.")
        log_checkout(run, None, started, error_code=error.code)
        raise error
    _inflight.add(account)
    try:
        try:
            outcome = await locked(run)
        except asyncio.CancelledError:
            unknown = run.outcome or _outcome("unknown", UNKNOWN_MESSAGE)
            if run.sent and key not in _attempts:
                _remember(key, unknown)
            log_checkout(run, unknown if run.sent else None, started, error_code="cancelled")
            await _persist(persist, run, unknown if run.sent else None, "cancelled")
            raise
        except Exception as exc:
            code = exc.code if isinstance(exc, SwiggyError) else type(exc).__name__
            if not run.sent or (isinstance(exc, SwiggyError) and exc.code == "auth_required"):
                if not run.sent and isinstance(exc, SwiggyError) and exc.code == "upstream_unavailable":
                    exc = SwiggyError("checkout_not_sent", NOT_SENT_MESSAGE, 502)  # the request never left: nothing was ordered
                log_checkout(run, None, started, error_code=getattr(exc, "code", code))
                await _persist(persist, run, None, getattr(exc, "code", code))
                raise exc
            if run.outcome is not None:
                outcome = run.outcome
                log.warning("[CHECKOUT] kind=%s the session closed badly after the answer was in (%s); keeping the answer", kind, code)
            else:
                log.error("[CHECKOUT] kind=%s failure after the request was sent (%s: %s); outcome is unknown", kind, type(exc).__name__, str(exc)[:200])
                run.error_code = run.error_code or code
                outcome = _outcome("unknown", UNKNOWN_MESSAGE)
                try:
                    outcome = await recheck(outcome, run)
                except Exception:  # noqa: BLE001 - the re-check can only improve on "unknown", never make it worse
                    pass
        _remember(key, outcome)
        log_checkout(run, outcome, started)
        await _persist(persist, run, outcome, None)
        return outcome
    finally:
        _inflight.discard(account)


# ---------------------------------------------------------------------------
# UPI: the pending-payment outcome and one poll/confirm step (the same recipe on every server; only the arguments differ)
# ---------------------------------------------------------------------------

MAX_PAYMENT_POLL_SECONDS = 300
_PAYMENT_FAILED_STATES = {"failed", "cancelled", "cart_changed", "refund-initiated"}
_PAYMENT_MESSAGES = {
    "cancelled": "The payment was cancelled. If money was debited it will be refunded. Check the Swiggy app.",
    "refund-initiated": "The payment couldn't be completed and a refund has started. Check the Swiggy app.",
    "cart_changed": "Prices or stock changed while paying, so the order wasn't placed. Review your cart and order again.",
}


def _pending_outcome(data: dict, *, total, echo: dict | None = None) -> dict:
    """The place-order call returned PENDING_PAYMENT (UPI). The browser opens `bridgeUrl` (a scan-or-tap page) and
    polls; nothing is held open server-side. `echo` carries whatever else the server needs handed back on each poll."""
    order_id = str(data.get("orderId") or "")
    bridge = data.get("bridgeUrl")
    if not (order_id and data.get("paasId") and isinstance(bridge, str) and urlsplit(bridge).scheme == "https"):
        return _outcome(
            "unknown", "Payment was started but Swiggy didn't give us a payment page. Check the Swiggy app before trying again.",
            [order_id] if order_id else None,
        )
    payment = {
        "orderId": order_id,
        "paasId": str(data["paasId"]),
        "bridgeUrl": bridge,
        "pollIntervalMs": min(max(int(data.get("pollingIntervalInMs") or 3000), 1000), 10_000),
        "maxPollMs": min(int(data.get("maxTimeToPollForInMs") or 120_000), MAX_PAYMENT_POLL_SECONDS * 1000),
        **(echo or {}),
    }
    return _outcome("pending_payment", "Complete the payment to place your order.", [order_id], total=total, payment=payment)


async def _settle_payment(session: ClientSession, order_id: str, *, check_args: dict, confirm_args: dict, final: bool) -> dict:
    """One poll of a pending UPI payment. Per the payment recipe: on terminal success that isn't already confirmed,
    call confirm_order once; at the polling deadline (`final`) call it once more and let Swiggy reconcile a late
    payment. Never confirms after a failure. Returns an outcome; "placed" is a claim the caller cross-checks."""
    status = await _call(session, "check_payment_status", **check_args)
    state = str(status.get("status") or "").lower()
    if status.get("isTerminalFailure") or state in _PAYMENT_FAILED_STATES:
        # the order id stays on a failure: it exists on Swiggy's side, and a problem report has to name it
        return _outcome("failed", _PAYMENT_MESSAGES.get(state, "The payment didn't go through. Nothing was ordered."), [order_id])
    succeeded = bool(status.get("isTerminalSuccess")) or state in {"success", "paid"}
    if succeeded and status.get("confirmed"):
        return _outcome("placed", "Order placed.", [order_id])
    if not (succeeded or final):
        return _outcome("pending_payment", "Waiting for your payment…", [order_id])
    confirmed = await _call(session, "confirm_order", **confirm_args)
    result = str(confirmed.get("result") or "").lower()
    if result == "success":
        return _outcome("placed", "Order placed.", [order_id])
    if result == "failed":
        return _outcome("failed", "Swiggy couldn't complete the order after payment. Check the Swiggy app.", [order_id])
    if final:
        return _outcome("unknown", "We couldn't confirm the payment yet. Check the Swiggy app before trying again.", [order_id])
    return _outcome("pending_payment", "Confirming your payment…", [order_id])


# ---------------------------------------------------------------------------
# "Report a problem": Swiggy's report_error is one tool on every server, so preparing a report is shared too
# ---------------------------------------------------------------------------

async def _prepare_report(
    session: ClientSession, *, domain: str, tool: str, error_message: str, flow: str | None, context: dict[str, str], notes: str | None
) -> dict:
    """report_error(tool, errorMessage, domain?, flowDescription?, toolContext?, userNotes?) -> data.mailto (a pre-filled
    mailto: link) + data.summary {subject, body}. Nothing is sent by the tool: the user opens the email and sends it to
    the Swiggy MCP team themselves. Identity and token come from the authenticated session, never from arguments."""
    args: dict = {"tool": tool, "errorMessage": error_message, "domain": domain}
    if flow:
        args["flowDescription"] = flow
    if context:
        args["toolContext"] = context
    if notes:
        args["userNotes"] = notes
    data = await _call(session, "report_error", **args)
    mailto = data.get("mailto")
    if not (isinstance(mailto, str) and mailto.lower().startswith("mailto:")):
        # Only ever hand the browser a real mailto: link, whatever the tool returned.
        mailto = None
    subject, body = _report_summary(data.get("summary"))
    if not mailto and not body:
        raise SwiggyError("tool_error", "Swiggy didn't return a report to send.")
    return {"report": {"mailto": mailto, "subject": subject, "body": body}}


def _report_summary(summary) -> tuple[str | None, str | None]:
    """The docs say `summary` is {subject, body}; a live Food call returned something that crashed `.get`, so a plain string
    (taken as the body) is accepted too, and anything else is logged by type and treated as absent."""
    if isinstance(summary, str):
        return None, summary or None
    if isinstance(summary, dict):
        text = lambda v: v if isinstance(v, str) and v else None  # noqa: E731
        return text(summary.get("subject")), text(summary.get("body"))
    if summary is not None:
        log.warning("[SWIGGY] report_error summary has an unexpected type: %s", type(summary).__name__)
    return None, None
