"""Password hashing, signed session tokens and input validators (standard library only)."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import secrets
import time
from typing import Any

PBKDF2_ITERATIONS = 240_000
USERNAME_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{2,31}$")


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PBKDF2_ITERATIONS)
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, iterations, salt, digest = stored.split("$")
        if scheme != "pbkdf2_sha256":
            return False
        candidate = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), bytes.fromhex(salt), int(iterations)
        )
        return hmac.compare_digest(candidate.hex(), digest)
    except (ValueError, TypeError):
        return False


DUMMY_HASH = hash_password("not-a-real-password")  # keeps timing equal for unknown users


def password_problem(password: Any, username: str = "") -> str | None:
    """Return a human-readable problem with a new password, or None if acceptable."""
    if not isinstance(password, str) or not password.strip():
        return "Password is required."
    if len(password) < 8:
        return "Password must be at least 8 characters."
    if len(password) > 128:
        return "Password must be at most 128 characters."
    if username and password.lower() == username.lower():
        return "Password must not be the same as the username."
    return None


def normalize_username(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    name = value.strip().lower()
    return name if USERNAME_RE.match(name) else None


def fingerprint(password_hash: str) -> str:
    """Short value tied to the current password; changing the password voids old sessions."""
    return hashlib.sha256(password_hash.encode("utf-8")).hexdigest()[:12]


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


class TokenSigner:
    """Creates and checks tamper-proof tokens: base64(payload).base64(HMAC-SHA256)."""

    def __init__(self, secret: str | bytes) -> None:
        self._secret = secret.encode("utf-8") if isinstance(secret, str) else secret

    def _mac(self, body: str) -> str:
        return _b64(hmac.new(self._secret, body.encode("ascii"), hashlib.sha256).digest())

    def sign(self, payload: dict[str, Any], ttl_seconds: int) -> str:
        data = {**payload, "exp": int(time.time()) + ttl_seconds}
        body = _b64(json.dumps(data, separators=(",", ":")).encode("utf-8"))
        return f"{body}.{self._mac(body)}"

    def verify(self, token: str) -> dict[str, Any] | None:
        try:
            body, mac = token.split(".")
            if not hmac.compare_digest(mac, self._mac(body)):
                return None
            data = json.loads(_unb64(body))
            if not isinstance(data, dict) or data.get("exp", 0) < time.time():
                return None
            return data
        except (ValueError, TypeError, UnicodeError):
            return None
