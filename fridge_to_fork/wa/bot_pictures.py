"""Product pictures in the cart review. A mixin of Bot (bot.py).

Each item (up to six) goes out as an image message by link, one after another, with a short caption; the complete text review with its
buttons is always sent LAST, so nothing depends on a picture arriving. Swiggy's own image link is passed to WhatsApp as it is: nothing is
downloaded, stored or proxied here. A picture that cannot go (no link, a WebP link we cannot turn into JPEG, a refusal from Meta) is
skipped without a word; only counts and Meta's error codes are logged, never the links. If most pictures fail, none are sent again this session.
"""

from __future__ import annotations

import asyncio
import re

from . import copy
from .graph import GraphError
from .state import Session

MAX_PICTURES = 6
PICTURES_BUDGET = 20.0  # seconds for all six together; past it the rest are dropped and the review goes out
_CLOUDINARY = "/image/upload/"  # the shape Swiggy's image hosts are expected to use; not verified live (see docs)


def image_link(url) -> str | None:
    """A link WhatsApp can fetch as JPEG or PNG, or None. WebP is refused by WhatsApp for image messages: a link in the Cloudinary
    shape (/image/upload/...) is asked for as JPEG instead (extension .jpg, f_auto becomes f_jpg); any other WebP link is skipped."""
    if not isinstance(url, str):
        return None
    url = url.strip()
    if url[:8].lower() == "https://":
        url = "https://" + url[8:]
    if not url.startswith("https://") or len(url) > 1500 or re.search(r"\s", url):
        return None
    path, sep, query = url.partition("?")
    if path.lower().endswith(".webp") or "f_webp" in path:
        if _CLOUDINARY not in path:
            return None
        path = re.sub(r"\.webp$", ".jpg", path, flags=re.IGNORECASE).replace("f_webp", "f_jpg")
    if _CLOUDINARY in path:
        path = path.replace("f_auto", "f_jpg")  # auto may pick WebP for Meta's fetcher
    return path + sep + query


class PicturesMixin:
    def _wants_pictures(self, s: Session) -> bool:
        return s.prefs.get("pictures") != "off" and not s.pictures_blocked

    async def _send_pictures(self, s: Session, items: list[dict]) -> int:
        """Up to six image messages, strictly one after another, in cart order, within a total time budget. Never raises and never blocks the
        review. Returns how many went out."""
        try:
            return await asyncio.wait_for(self._send_pictures_now(s, items), PICTURES_BUDGET)
        except asyncio.TimeoutError:
            self._log(s, "pictures stopped: out of time")
            s.pictures_blocked = True
            return 0

    async def _send_pictures_now(self, s: Session, items: list[dict]) -> int:
        attempted, failed, codes = 0, 0, set()
        for item in items[:MAX_PICTURES]:
            link = image_link(item.get("imageUrl"))
            if link is None:
                continue
            attempted += 1
            try:
                name = copy.clean(item.get("name") or "")
                size = copy.clean(item.get("variant") or "")
                caption = copy.PIC_CAPTION.format(name=f"{name} ({size})" if size else name, qty=item.get("quantity") or 1,
                                                  price=copy.rupees(round((item.get("price") or 0) * (item.get("quantity") or 1), 2)))
                await self.graph.send_image(self._to(s), link, caption[:1000])
            except asyncio.CancelledError:
                raise
            except Exception as e:  # noqa: BLE001 - a picture is a nicety: nothing here may stop the review
                failed += 1
                codes.add(str(getattr(e, "code", "") or type(e).__name__))
        if failed:
            self._log(s, f"pictures failed {failed} of {attempted} codes={','.join(sorted(codes))}")
        if attempted and failed * 2 > attempted:
            s.pictures_blocked = True
            self._log(s, "pictures stopped for this session")
        return attempted - failed
