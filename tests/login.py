"""A signed-in TestClient, for the tests of routes that need a Swiggy session."""

from datetime import datetime, timedelta, timezone

import app as a


def signed_in(client):
    expires = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
    client.headers["Authorization"] = f"Bearer {a._seal_token('test-token', expires)}"
    return client
