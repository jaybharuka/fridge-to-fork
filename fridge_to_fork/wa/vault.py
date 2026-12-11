"""Sealing for the WhatsApp channel: the Swiggy token and the PKCE verifier are stored encrypted (Fernet, rotatable), and a user is only ever
known by a keyed hash of the conversation key, so the tables hold no phone number and no BSUID.

WA_VAULT_KEYS is a comma-separated list of Fernet keys, NEWEST FIRST: the first encrypts, every one can decrypt, so a key is rotated by
putting a new one in front and removing the old one once nothing sealed with it is left (tokens last about 5 days). It is a separate secret
from SECRET_KEY. Generate one with: python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
from datetime import datetime, timezone

from cryptography.fernet import Fernet, InvalidToken, MultiFernet


class VaultUnavailable(RuntimeError):
    """No usable WA_VAULT_KEYS: nothing secret may be stored."""


def _keys() -> list[str]:
    return [k.strip() for k in os.environ.get("WA_VAULT_KEYS", "").split(",") if k.strip()]


def configured() -> bool:
    try:
        _multi()
        return True
    except VaultUnavailable:
        return False


def _multi() -> MultiFernet:
    keys = _keys()
    if not keys:
        raise VaultUnavailable("WA_VAULT_KEYS is not set")
    try:
        return MultiFernet([Fernet(k.encode()) for k in keys])
    except (ValueError, TypeError):
        raise VaultUnavailable("WA_VAULT_KEYS holds a key that is not a valid Fernet key") from None


def seal(value: str) -> str:
    return _multi().encrypt(value.encode()).decode()


def unseal(blob: str | None) -> str | None:
    """The plaintext, or None for anything that is not authentic under one of the keys. Never raises."""
    if not blob:
        return None
    try:
        return _multi().decrypt(blob.encode()).decode()
    except (InvalidToken, VaultUnavailable, ValueError):
        return None


def seal_token(access_token: str, expires_at: str) -> str:
    return seal(json.dumps({"t": access_token, "exp": expires_at}))


def unseal_token(blob: str | None) -> tuple[str, str] | None:
    """(access token, expiry) if authentic and not yet expired, else None."""
    plain = unseal(blob)
    if plain is None:
        return None
    try:
        data = json.loads(plain)
        token, expires_at = data["t"], data["exp"]
        if not isinstance(token, str) or not token or datetime.fromisoformat(expires_at) <= datetime.now(timezone.utc):
            return None
        return token, expires_at
    except (ValueError, KeyError, TypeError):
        return None


def _hash_secret() -> bytes:
    """Domain-separated from every other use of SECRET_KEY. Changing SECRET_KEY orphans stored users (they start fresh)."""
    return hashlib.sha256(b"f2f-wa-user-key:v1:" + os.environ.get("SECRET_KEY", "dev-secret").encode()).digest()


def key_hash(conversation_key: str) -> str:
    """The primary key of a user in every table: HMAC-SHA256 of the conversation key, hex."""
    return hmac.new(_hash_secret(), conversation_key.encode(), hashlib.sha256).hexdigest()


def digest(value: str) -> str:
    """A fast hash for high-entropy one-time values (link token, OAuth state), stored instead of the value."""
    return hashlib.sha256(value.encode()).hexdigest()


def code_digest(key: str, code: str) -> str:
    """A keyed hash of a 6-digit code, bound to the user it was made for (a code has little entropy, so it is HMAC'd, never plain)."""
    return hmac.new(_hash_secret(), f"code:{key}:{code}".encode(), hashlib.sha256).hexdigest()
