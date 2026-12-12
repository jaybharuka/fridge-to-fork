"""A small client for the WhatsApp Cloud (Graph) API: send text, reply buttons, lists and a link button, show the typing indicator, and
download a photo. Free-form messages only (we only ever reply inside the 24-hour window), no templates.

Every request goes to config.graph_base(), so a test points it at a fake. Nothing is written to disk. The access token is sent as a
bearer header and is never logged; failures log the HTTP status and Meta's numeric error code, never a body (a body can hold a number).
"""

from __future__ import annotations

import re

import httpx

from .. import scan_guard
from . import config
from .config import tag as _tag  # noqa: F401  (re-exported for callers that log)

MAX_BUTTONS = 3
BUTTON_TITLE, BUTTON_BODY = 20, 1024
MAX_ROWS = 10
ROW_TITLE, ROW_DESCRIPTION, LIST_BUTTON, LIST_BODY, ROW_ID = 24, 72, 20, 4096, 200
TEXT_BODY = 4096
MAX_MEDIA_BYTES = 5 * 1024 * 1024
MEDIA_TYPES = {"image/jpeg", "image/png", "image/webp"}
TIMEOUT = httpx.Timeout(15.0, connect=5.0)


class GraphError(Exception):
    """A send or download that Meta refused or that did not arrive. `status` and `code` are safe to log."""

    def __init__(self, what: str, status: int = 0, code: int | str = "") -> None:
        super().__init__(f"{what} (status {status}, code {code})")
        self.what, self.status, self.code = what, status, code


class MediaTooLarge(GraphError):
    pass


class MediaBadType(GraphError):
    pass


def _kind(payload: dict) -> str:
    """For a log line: typing, text or interactive (the read mark and the typing indicator are one call, logged as typing)."""
    if "typing_indicator" in payload:
        return "typing"
    if "status" in payload:
        return "read"
    return "interactive" if payload.get("type") == "interactive" else payload.get("type") or "unknown"


def _safe_text(value: object) -> str:
    """Meta's own error message for a log line: one line, long digit runs masked (in case it echoes a number), cut short. Never our message body."""
    return re.sub(r"\d{7,}", "<digits>", " ".join(str(value or "").split()))[:200]


def _check(ok: bool, what: str) -> None:
    if not ok:
        raise ValueError(what)


class GraphClient:
    def __init__(self, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._transport = transport
        self._client: httpx.AsyncClient | None = None

    def _http(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(timeout=TIMEOUT, transport=self._transport, follow_redirects=False)
        return self._client

    async def aclose(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {config.access_token()}"}

    def _messages_url(self) -> str:
        return f"{config.graph_base()}/{config.graph_version()}/{config.phone_number_id()}/messages"

    # ---- sending ------------------------------------------------------------------------------------------------------------

    async def _post(self, payload: dict) -> None:
        """One POST to /messages, awaited to its answer. One retry after a 5xx or a network error; a 4xx is final."""
        what = _kind(payload)
        via = "recipient" if "recipient" in payload else "to" if "to" in payload else "-"  # "-": a typing indicator names no recipient
        for attempt in (1, 2):
            try:
                resp = await self._http().post(self._messages_url(), json=payload, headers=self._headers())
            except httpx.HTTPError as e:
                if attempt == 2:
                    print(f"[WA] graph send failed kind={what} via={via} error={type(e).__name__}")
                    raise GraphError(f"send {what} failed ({type(e).__name__})") from None
                continue
            if resp.status_code < 300:
                print(f"[WA] graph ok kind={what} via={via} status={resp.status_code}")
                return
            code, text = "", ""
            try:
                error = resp.json().get("error") or {}
                code, text = error.get("code", ""), _safe_text(error.get("message"))
            except (ValueError, AttributeError):
                pass
            if resp.status_code >= 500 and attempt == 1:
                continue
            print(f"[WA] graph send failed kind={what} via={via} status={resp.status_code} code={code} message={text}")
            raise GraphError(f"send {what} refused", resp.status_code, code)

    @staticmethod
    def _to(recipient: str) -> dict:
        """A phone number goes in `to`; a business-scoped user id (it has a dot, like US.123) goes in `recipient`."""
        return {"recipient": recipient} if "." in recipient else {"to": recipient}

    def _base(self, recipient: str, kind: str) -> dict:
        return {"messaging_product": "whatsapp", "recipient_type": "individual", **self._to(recipient), "type": kind}

    async def send_text(self, recipient: str, body: str) -> None:
        _check(bool(body) and len(body) <= TEXT_BODY, "text body 1 to 4096 characters")
        await self._post({**self._base(recipient, "text"), "text": {"body": body, "preview_url": False}})

    async def send_image(self, recipient: str, link: str, caption: str) -> None:
        """One image message by link (Meta fetches it; JPEG or PNG, up to 5 MB). https only; the caption is up to 1024 characters."""
        _check(link.startswith("https://") and len(link) <= 1500, "image link must be https")
        _check(len(caption) <= 1024, "image caption up to 1024 characters")
        await self._post({**self._base(recipient, "image"), "image": {"link": link, **({"caption": caption} if caption else {})}})

    async def send_buttons(self, recipient: str, body: str, buttons: list[tuple[str, str]]) -> None:
        """`buttons` is a list of (id, title): at most 3, titles up to 20 characters, body up to 1024."""
        _check(1 <= len(buttons) <= MAX_BUTTONS, "1 to 3 buttons")
        _check(0 < len(body) <= BUTTON_BODY, "button body 1 to 1024 characters")
        for bid, title in buttons:
            _check(0 < len(title) <= BUTTON_TITLE and 0 < len(bid) <= ROW_ID, "button title up to 20 characters")
        await self._post({
            **self._base(recipient, "interactive"),
            "interactive": {
                "type": "button",
                "body": {"text": body},
                "action": {"buttons": [{"type": "reply", "reply": {"id": bid, "title": title}} for bid, title in buttons]},
            },
        })

    async def send_list(self, recipient: str, body: str, button: str, rows: list[tuple[str, str, str]]) -> None:
        """`rows` is a list of (id, title, description): at most 10; title 24, description 72, id 200, button label 20, body 4096."""
        _check(1 <= len(rows) <= MAX_ROWS, "1 to 10 list rows")
        _check(0 < len(body) <= LIST_BODY and 0 < len(button) <= LIST_BUTTON, "list body or button label length")
        for rid, title, description in rows:
            _check(0 < len(rid) <= ROW_ID and 0 < len(title) <= ROW_TITLE and len(description) <= ROW_DESCRIPTION, "list row too long")
        await self._post({
            **self._base(recipient, "interactive"),
            "interactive": {
                "type": "list",
                "body": {"text": body},
                "action": {
                    "button": button,
                    "sections": [{"title": "Dishes", "rows": [
                        {"id": rid, "title": title, **({"description": d} if d else {})} for rid, title, d in rows
                    ]}],
                },
            },
        })

    async def send_link_button(self, recipient: str, body: str, label: str, url: str) -> None:
        """A message with one button that opens `url` (a call-to-action URL button). https only."""
        _check(url.startswith("https://") and 0 < len(label) <= BUTTON_TITLE and 0 < len(body) <= BUTTON_BODY, "link button")
        await self._post({
            **self._base(recipient, "interactive"),
            "interactive": {
                "type": "cta_url",
                "body": {"text": body},
                "action": {"name": "cta_url", "parameters": {"display_text": label, "url": url}},
            },
        })

    async def send_typing(self, message_id: str) -> None:
        """Marks the incoming message read and shows the typing indicator (it fades by itself after about 25 seconds)."""
        await self._post({"messaging_product": "whatsapp", "status": "read", "message_id": message_id, "typing_indicator": {"type": "text"}})

    # ---- downloading --------------------------------------------------------------------------------------------------------

    async def download_media(self, media_id: str) -> bytes:
        """Two GETs: /{media-id} for a short-lived URL, then the URL itself with the bearer token, straight away. JPEG, PNG or WebP
        only, at most 5 MB (checked on the announced size, then on the bytes as they arrive). Held in memory, never written to disk."""
        _check(bool(media_id) and "/" not in media_id, "media id")
        base = config.graph_base()
        try:
            meta = await self._http().get(f"{base}/{config.graph_version()}/{media_id}", headers=self._headers())
            if meta.status_code >= 300:
                raise GraphError("media lookup refused", meta.status_code)
            info = meta.json()
        except httpx.HTTPError as e:
            raise GraphError(f"media lookup failed ({type(e).__name__})") from None
        except ValueError:
            raise GraphError("media lookup gave no json") from None
        url, mime, size = info.get("url", ""), info.get("mime_type", ""), info.get("file_size")
        if mime not in MEDIA_TYPES:
            raise MediaBadType("media type not allowed")
        if isinstance(size, int) and size > MAX_MEDIA_BYTES:
            raise MediaTooLarge("media over 5 MB")
        if not (url.startswith("https://") or url.startswith(base + "/")):
            raise GraphError("media url not https")
        data = bytearray()
        try:
            async with self._http().stream("GET", url, headers=self._headers()) as resp:
                if resp.status_code >= 300:
                    raise GraphError("media download refused", resp.status_code)
                async for chunk in resp.aiter_bytes():
                    data.extend(chunk)
                    if len(data) > MAX_MEDIA_BYTES:
                        raise MediaTooLarge("media over 5 MB")
        except httpx.HTTPError as e:
            raise GraphError(f"media download failed ({type(e).__name__})") from None
        if scan_guard.sniff_image_type(bytes(data[:12])) is None:
            raise MediaBadType("media bytes are not an image")
        return bytes(data)
