"""Prepares (does NOT send, unless asked twice) the WhatsApp conversational components: ice breakers and the commands menu.

    python scripts/wa_conversational_components.py            # prints the exact payload and the URL it would POST to. No network.
    python scripts/wa_conversational_components.py --send --yes   # the real call to Meta. Only after the owner has approved the payload.

Meta's endpoint: POST https://graph.facebook.com/<version>/<phone-number-id>/conversational_automation
Prompts (ice breakers): up to 4, 80 characters each, no emoji. Commands: name up to 32 characters, description up to 256.
The access token is read from WHATSAPP_ACCESS_TOKEN and never printed.
"""
import json
import os
import sys

PAYLOAD = {
    "enable_welcome_message": False,
    "prompts": [
        "Scan my fridge",
        "Cook a dish by name",
        "Show popular dishes",
        "Order again",
    ],
    "commands": [
        {"command_name": "menu", "command_description": "Show what I can do"},
        {"command_name": "orders", "command_description": "See your recent Swiggy orders"},
        {"command_name": "saved", "command_description": "Your saved recipes"},
        {"command_name": "help", "command_description": "How this chat works"},
    ],
}


def check(payload: dict) -> None:
    assert len(payload["prompts"]) <= 4
    for p in payload["prompts"]:
        assert len(p) <= 80 and p.isascii(), p  # ice breakers: 80 characters, no emoji
    for c in payload["commands"]:
        assert len(c["command_name"]) <= 32 and len(c["command_description"]) <= 256, c


def main(argv: list[str]) -> int:
    check(PAYLOAD)
    version = os.environ.get("WHATSAPP_GRAPH_VERSION", "v21.0")
    phone_id = os.environ.get("WHATSAPP_PHONE_NUMBER_ID", "<phone-number-id>")
    url = f"https://graph.facebook.com/{version}/{phone_id}/conversational_automation"
    print("POST", url)
    print(json.dumps(PAYLOAD, indent=2))
    if "--send" not in argv or "--yes" not in argv:
        print("\nDry run: nothing was sent.")
        return 0
    import httpx  # already a dependency of the bot
    token = os.environ["WHATSAPP_ACCESS_TOKEN"]
    r = httpx.post(url, json=PAYLOAD, headers={"Authorization": f"Bearer {token}"}, timeout=20)
    print("Meta answered", r.status_code)
    return 0 if r.is_success else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
