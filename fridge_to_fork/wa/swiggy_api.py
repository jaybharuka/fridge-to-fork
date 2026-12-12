"""The only door from the WhatsApp channel to Swiggy: a thin, read-and-build facade over the existing Instamart modules, so tests can swap
in a fake and so it is easy to see what the chat can do.

It deliberately offers no way to pay: there is no checkout, payment or order-placing method here, and tests/test_wa_no_checkout.py fails
if anything in the wa package so much as names one. The one write it can make is build_cart (see instamart.build_cart): it REPLACES the
user's Swiggy cart with exactly the chosen items, which is why the bot asks before calling it.
"""

from __future__ import annotations

from .. import instamart, instamart_addresses, instamart_orders


class SwiggyApi:
    async def addresses(self, token: str) -> dict:
        return await instamart_addresses.list_addresses(token)

    async def search(self, token: str, ingredients: list[str], address_id: str | None, max_options: int | None = None) -> dict:
        return await instamart.search_ingredients(token, ingredients, address_id, max_options)

    async def build_cart(self, token: str, address_id: str, selections: list[dict]) -> dict:
        return await instamart.build_cart(token, address_id, selections)

    async def cart_review(self, token: str, address_id: str) -> dict:
        """Read-only: Swiggy's cart exactly as it is now, with its bill and payment choices. Changes nothing."""
        async with instamart._session(token) as session:
            cart = await instamart._call(session, "get_cart")
            review = instamart._review(cart, await instamart._fetch_payment(session, cart, stage="cart"))
            return await instamart._verify_cart_address(session, review, address_id, stage="cart")

    async def active_order_ids(self, token: str) -> list[str]:
        """Read-only: the ids of the orders Swiggy lists as active right now."""
        listing = await instamart_orders.list_orders(token, True)
        return [o["orderId"] for o in listing.get("orders") or [] if o.get("orderId")]

    async def apply_coupon(self, token: str, address_id: str, code: str) -> dict:
        return await instamart.apply_coupon(token, address_id, code)

    async def orders(self, token: str) -> dict:
        return await instamart_orders.list_orders(token, False)

    async def order_status(self, token: str, order_id: str, address_id: str | None) -> dict:
        return await instamart_orders.order_status(token, order_id, address_id, None, None)
