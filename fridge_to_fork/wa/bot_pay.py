"""The Pay in Swiggy hand-over with an Open Instamart button. A mixin of Bot (bot.py), placed BEFORE PlaceMixin so its _pay_in_swiggy replaces
the text-only one without touching bot_confirm.py (ordering and checkout code are not changed by this).

Swiggy documents no link that opens the cart (checked: the get_cart and update_cart references and the earlier live inspection), so the
button opens WA_SWIGGY_OPEN_URL, Instamart's own page, where the user signs in with the same Swiggy account and finds the cart. If that
setting is empty, or the send fails, the plain text message goes out instead.
"""

from __future__ import annotations

from . import config, copy
from .state import Session, Step


class PayMixin:
    async def _send_open_swiggy(self, s: Session, body: str) -> bool:
        """One call-to-action message with the Open Instamart button. False when there is no link configured or Meta refused it."""
        url = config.swiggy_open_url()
        if not url:
            return False
        return await self._try(s, self.graph.send_link_button(self._to(s), body, copy.OPEN_INSTAMART_BTN, url))

    async def _pay_in_swiggy(self, s: Session) -> None:
        s.order, s.step, s.offered = {}, Step.IDLE, set()
        if not await self._send_open_swiggy(s, copy.OPEN_INSTAMART_BODY):
            await self.say(s, copy.PAY_IN_SWIGGY)
