"""A signed-in TestClient, for the tests of routes that need a Swiggy session."""

from datetime import datetime, timedelta, timezone

import app as a


def signed_in(client):
    expires = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
    client.headers["Authorization"] = f"Bearer {a._seal_token('test-token', expires)}"
    return client


# The first bytes of a real JPEG: uploads are now checked by their bytes, not by their name or declared type.
TINY_JPEG = bytes([0xFF, 0xD8, 0xFF, 0xE0]) + bytes(20)
