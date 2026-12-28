"""Stdlib-only password hashing (scrypt), HS256 signed tokens, and RBAC permission map."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
from typing import Any, Literal

RoleName = Literal["admin", "operator", "viewer"]

VALID_ROLES: tuple[RoleName, ...] = ("admin", "operator", "viewer")

# Explicit capability matrix per role (single source of truth for backend & frontend).
ROLE_PERMISSIONS: dict[RoleName, list[str]] = {
    "admin": [
        "conversations:read",
        "conversations:write",
        "window:fit",
        "limits:update",
        "runs:read",
        "runs:start",
        "traces:read",
        "traces:export",
        "users:manage",
    ],
    "operator": [
        "conversations:read",
        "conversations:write",
        "window:fit",
        "limits:update",
        "runs:read",
        "runs:start",
        "traces:read",
        "traces:export",
    ],
    "viewer": [
        "conversations:read",
        "runs:read",
        "traces:read",
        "traces:export",
    ],
}

_SCRYPT_N = 16384
_SCRYPT_R = 8
_SCRYPT_P = 1


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(encoded: str) -> bytes:
    padding = "=" * (-len(encoded) % 4)
    return base64.urlsafe_b64decode(encoded + padding)


def hash_password(password: str) -> str:
    """Hash a plaintext password using scrypt with a random 16-byte salt."""
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=_SCRYPT_N,
        r=_SCRYPT_R,
        p=_SCRYPT_P,
    )
    return f"scrypt${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify a password against a stored scrypt hash in constant time."""
    try:
        scheme, salt_hex, expected_hex = stored_hash.split("$", 2)
        if scheme != "scrypt":
            return False
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(expected_hex)
    except (ValueError, TypeError):
        return False

    actual = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=_SCRYPT_N,
        r=_SCRYPT_R,
        p=_SCRYPT_P,
    )
    return hmac.compare_digest(actual, expected)


def create_access_token(
    *,
    user_id: str,
    username: str,
    role: str,
    secret_key: str,
    ttl_seconds: int = 28800,
) -> str:
    """Create an HS256-signed compact JWT access token."""
    now = int(time.time())
    header = {"alg": "HS256", "typ": "JWT"}
    payload = {
        "sub": user_id,
        "username": username,
        "role": role,
        "iat": now,
        "exp": now + ttl_seconds,
    }
    header_b64 = _b64url_encode(json.dumps(header, separators=(",", ":")).encode("utf-8"))
    payload_b64 = _b64url_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    sig = hmac.new(secret_key.encode("utf-8"), signing_input, hashlib.sha256).digest()
    return f"{header_b64}.{payload_b64}.{_b64url_encode(sig)}"


def decode_access_token(token: str, *, secret_key: str) -> dict[str, Any]:
    """Validate signature and expiration of an HS256 JWT token."""
    parts = token.split(".")
    if len(parts) != 3:
        raise ValueError("Malformed token format")
    header_b64, payload_b64, sig_b64 = parts
    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    expected_sig = hmac.new(secret_key.encode("utf-8"), signing_input, hashlib.sha256).digest()
    try:
        actual_sig = _b64url_decode(sig_b64)
    except Exception as exc:
        raise ValueError("Invalid token signature encoding") from exc
    if not hmac.compare_digest(actual_sig, expected_sig):
        raise ValueError("Invalid token signature")

    try:
        header = json.loads(_b64url_decode(header_b64).decode("utf-8"))
        payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
    except Exception as exc:
        raise ValueError("Invalid token payload encoding") from exc

    if header.get("alg") != "HS256":
        raise ValueError("Unsupported token algorithm")

    exp = payload.get("exp")
    if not isinstance(exp, int) or exp < int(time.time()):
        raise ValueError("Token has expired")

    if not payload.get("sub") or payload.get("role") not in VALID_ROLES:
        raise ValueError("Invalid token claims")

    return payload


def get_permissions_for_role(role: str) -> list[str]:
    return list(ROLE_PERMISSIONS.get(role, []))  # type: ignore[arg-type]
