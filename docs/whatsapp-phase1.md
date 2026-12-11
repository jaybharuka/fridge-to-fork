# WhatsApp channel, phase 1

A sender on an allow-list sends a photo (up to 3) or a dish name to the WhatsApp number. The bot answers with the ingredients it sees,
dish choices, the recipe, and what the sender has and is missing. "Order missing" sends a link to the web app: **ordering stays in the web
app.** Nothing in this channel holds, reads or sends a Swiggy token, address, cart or order, and it makes no Swiggy call.

## Where it lives

| File | What it does |
|---|---|
| `fridge_to_fork/scan_service.py` | The scan pipeline as an async generator of event dicts. `/api/scan` wraps it as SSE; the bot reads the same events. |
| `fridge_to_fork/wa/webhook.py` | `GET/POST /wa/webhook`: handshake, signature check, allow-list, de-duplication, rate limits, immediate 200. |
| `fridge_to_fork/wa/bot.py` | The conversation (IDLE, COLLECTING_PHOTOS, SCANNING, PICK_DISH, RECIPE) and the scan task. |
| `fridge_to_fork/wa/graph.py` | Graph API client: text, buttons, list, link button, typing indicator, media download. |
| `fridge_to_fork/wa/copy.py` | Every word the bot says. |
| `tests/wa_fakes.py` | The fake Meta (records every outbound message, serves media), payload builders and fake Gemini steps. |

## Environment variables

`WA_ENABLED` (kill switch, off by default), `WA_ALLOWED_USERS` (empty means nobody), `WHATSAPP_ACCESS_TOKEN`, `WHATSAPP_APP_SECRET`,
`WHATSAPP_VERIFY_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID`, `WHATSAPP_GRAPH_VERSION`, `WHATSAPP_GRAPH_BASE`, and the existing `APP_BASE_URL`
(the web app's address, for the link). Optional limits: `WA_MESSAGES_PER_MINUTE` (20), `WA_SCANS_PER_HOUR` (5), `WA_MAX_CONCURRENT_SCANS` (2).
`WA_ALLOWED_USERS` format: comma-separated phone numbers as digits with the country code and no plus, for example `919876543210,919876543211`. A leading plus, spaces and dashes are tolerated and removed. An id that contains a dot (a business-scoped user id such as `US.abc123`) is kept as written. Empty means nobody.

Secrets live only in the environment: never in the repo, a log or a chat.

## One instance only

Sessions, de-duplication, rate limits and the scan counters are in this process's memory, like the scan guard and the duplicate-order guard.
Run exactly one instance of the service. A restart forgets every conversation (a sender just starts again).

## What is kept, and for how long

- A photo is held in memory only while it is being collected, scanned, or kept for "Try again" after a failure (15 minutes). A scan that
  finishes keeps none. The scan itself writes a temporary file for each photo and deletes it when the scan ends, as the web scan does.
- A conversation is forgotten after 2 hours of silence. "stop" forgets it at once and cancels a running scan.
- Logs carry only an 8-character hash of the sender id and fixed event names: never a message, a phone number or a token.

## Meta setup this relies on (not yet done or verified against a real account)

1. A Meta developer app (type Business) with the WhatsApp product added; a WhatsApp business account and a phone number (the test number
   is enough). Note its **phone number ID** (`WHATSAPP_PHONE_NUMBER_ID`).
2. A token that can send messages (`WHATSAPP_ACCESS_TOKEN`): a system-user token with `whatsapp_business_messaging`, for anything longer than
   the temporary 24-hour test token.
3. The app secret (App settings, Basic) as `WHATSAPP_APP_SECRET`: the webhook signature is checked with it.
4. Webhook: callback URL `https://<backend>/wa/webhook`, verify token = `WHATSAPP_VERIFY_TOKEN`, subscribe to the `messages` field.
5. With the test number, add your own number as an allowed recipient, and message the number first (replies are free-form, so they only
   work inside the 24 hours after the sender last wrote).
6. Set `WA_ALLOWED_USERS` to your own number, then `WA_ENABLED=1`.

## Allow-list matching, and finding your own id

A sender is allowed if ANY identifier Meta sends for them is on `WA_ALLOWED_USERS`: the phone digits (the message `from` and the contact `wa_id`) or the business-scoped user id (like `IN.abc123`). Replies go to the business-scoped id when there is one, else the phone.

If your messages are being ignored and you do not know which id Meta uses for you: set `WA_LOG_REJECTED_SENDER_IDS=1` (owner setup only), message the bot once, copy your id from the Render log line "rejected sender ids", add it to `WA_ALLOWED_USERS`, then **turn the flag off again** and delete the log lines if you can (the ids are phone numbers). With the flag off, the log only has a hash and which kinds of id were present ("phone", "bsuid").
