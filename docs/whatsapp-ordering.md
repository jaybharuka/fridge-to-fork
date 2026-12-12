# WhatsApp ordering (phase 2b)

The bot can place a pay-on-delivery Instamart order from the chat. It is off by default and only works for people on `WA_ALLOWED_USERS`
(the channel is not approved by Swiggy).

## Switches (environment variables)

| Variable | Default | Effect |
|---|---|---|
| `WA_ORDERING_ENABLED` | off | `1`/`true`/`yes` turns ordering on. Off: no Place order button, the cart ends with Pay in Swiggy. Checked again at the moment of confirming. |
| `WA_MAX_ORDER_VALUE` | 500 | Rupees. A cart above it only offers Pay in Swiggy. |
| `WA_MAX_ORDERS_PER_DAY` | 2 | Per person, rolling 24 hours. Orders that were sent, placed or are unknown all count. |
| `WA_SWIGGY_OPEN_URL` | `https://www.swiggy.com/instamart` | Where the **Open Instamart** button goes (Pay in Swiggy, and the over-limit cart). Must be https. Set it empty to drop the button and send the text-only message. Swiggy documents no link that opens the cart itself, so this opens Instamart and the user signs in with the same Swiggy account to find the cart. |

**To turn ordering off:** set `WA_ORDERING_ENABLED` to empty or `0` in Render and save (the service restarts in about a minute). Nothing else changes.

## How an order happens

1. Cart is built (read and write on the Swiggy cart only, no order). The last message offers **Place order** only if ordering is on, the total is
   under the cap, the daily cap is not used up, Swiggy lets the cart check out, and Swiggy's own payment view lists pay on delivery (the same test as the web order sheet).
2. **Place order** re-reads the cart from Swiggy, then shows a confirm step: items, address label, "Pay on delivery", the total, "This will place a real order." It is a row in
   `wa_order_attempts` (state `staged`) whose id (the review id) is inside the **Confirm and order** button. It works once, for one person, for 10 minutes.
   A bare "yes"/"ok" never orders. The text fallback `CONFIRM <total>` works only while that step is on screen and only with its exact total.
3. **Confirm and order** (`bot_confirm._confirmed_order`, the only caller of `Ordering.execute`):
   - atomic compare-and-set `staged` to `sent` (a double tap or a repeated webhook loses the race and does nothing);
   - `Ordering.execute` runs the existing Instamart checkout through `guarded_checkout`, with the review id as the idempotency key and an expected total,
     so a changed total is refused ("cart changed", new review shown) and nothing is sent;
   - the guard's persistence hook writes the outcome back: `placed`, `failed`, `not_sent` or `unknown`.
4. One checkout at a time per person. While a previous attempt is `sent` or `unknown`, new checkouts are refused until it is reconciled with Swiggy's active orders list
   (found: it was placed; no new order for 1 hour with a readable list: cleared, and a cleared attempt still counts toward the daily cap; otherwise it stays blocked).
5. On boot, any attempt left in `sent` by a process that died is marked `unknown`. It is never retried.

The web app is unchanged. `guarded_checkout` only gained an optional `persist` hook (default none) in its own commit with its own tests.

## What the user sees

placed (order id, "Pay on delivery: total", Powered by Swiggy); failed (Swiggy's reason, Pay in Swiggy, Try again);
unknown (we could not confirm, check Swiggy or `my orders`, no retry button); COD unavailable (Pay in Swiggy); cart changed (new review).

## Runbook: an order of unknown outcome

1. Ask the person to open Swiggy and look at Orders. If the order is there it happened; do not order again.
2. Look at the attempt (the user key is hashed; match by time): `SELECT review_id, state, sent_at, finished_at, order_ids FROM wa_order_attempts ORDER BY created_at DESC LIMIT 10;`
3. The bot reconciles by itself the next time the person taps Place order or `my orders`. If Swiggy shows no order, after 1 hour the block clears (still counted toward the daily cap).
4. To clear by hand once you have checked Swiggy yourself: `UPDATE wa_order_attempts SET state='cleared' WHERE review_id='...' AND state='unknown';`
5. Never edit a row to `staged`.

## Privacy of the log

`[CHECKOUT]` lines carry order ids and codes only. The bot logs no message text, address, phone number or token; users appear as short hash prefixes.
