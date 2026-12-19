"""Random tokens and their stored hashes."""

from __future__ import annotations

import hashlib
import hmac
import secrets

API_KEY_PREFIX = "sth_"


def new_session_token() -> str:
    return secrets.token_urlsafe(32)  # 256 bits


def new_api_key() -> str:
    return API_KEY_PREFIX + secrets.token_hex(32)  # 32 random bytes


def new_csrf_token() -> str:
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    """SHA-256 is right for high-entropy random tokens (fast hash, no salt needed)."""
    return hashlib.sha256(token.encode()).hexdigest()


def tokens_equal(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode(), b.encode())
