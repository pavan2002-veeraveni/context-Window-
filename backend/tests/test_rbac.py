"""Unit tests for password hashing, HS256 JWT tokens, and RBAC permission matrix."""
from __future__ import annotations

import time
import unittest

from app.core.auth import (
    ROLE_PERMISSIONS,
    create_access_token,
    decode_access_token,
    get_permissions_for_role,
    hash_password,
    verify_password,
)


class TestAuthAndRbacCore(unittest.TestCase):
    def test_password_hashing_uses_random_salt_and_verifies(self) -> None:
        h1 = hash_password("StrongPass!123")
        h2 = hash_password("StrongPass!123")
        self.assertTrue(h1.startswith("scrypt$"))
        self.assertNotEqual(h1, h2, "Identical passwords must use unique salts")
        self.assertTrue(verify_password("StrongPass!123", h1))
        self.assertFalse(verify_password("WrongPass!123", h1))
        self.assertFalse(verify_password("StrongPass!123", "malformed-hash"))

    def test_jwt_roundtrip_and_tamper_rejection(self) -> None:
        secret = "unit-test-ephemeral-signing-key"
        token = create_access_token(
            user_id="user-1", username="operator", role="operator", secret_key=secret, ttl_seconds=60
        )
        claims = decode_access_token(token, secret_key=secret)
        self.assertEqual(claims["sub"], "user-1")
        self.assertEqual(claims["role"], "operator")

        with self.assertRaises(ValueError):
            decode_access_token(token, secret_key="wrong-secret")

        header, payload, sig = token.split(".")
        tampered = f"{header}.{payload}.AAAA{sig[4:]}"
        with self.assertRaises(ValueError):
            decode_access_token(tampered, secret_key=secret)

    def test_jwt_expiration_rejected(self) -> None:
        secret = "unit-test-ephemeral-signing-key"
        expired = create_access_token(
            user_id="user-1", username="viewer", role="viewer", secret_key=secret, ttl_seconds=-5
        )
        self.assertLess(time.time() - 1, time.time())
        with self.assertRaises(ValueError):
            decode_access_token(expired, secret_key=secret)

    def test_role_permission_matrix_least_privilege(self) -> None:
        self.assertIn("users:manage", get_permissions_for_role("admin"))
        self.assertNotIn("users:manage", get_permissions_for_role("operator"))
        self.assertIn("window:fit", get_permissions_for_role("operator"))
        self.assertIn("runs:start", get_permissions_for_role("operator"))

        viewer_perms = set(get_permissions_for_role("viewer"))
        self.assertNotIn("conversations:write", viewer_perms)
        self.assertNotIn("window:fit", viewer_perms)
        self.assertNotIn("limits:update", viewer_perms)
        self.assertNotIn("runs:start", viewer_perms)
        self.assertNotIn("users:manage", viewer_perms)
        self.assertIn("traces:export", viewer_perms)
        self.assertEqual(set(ROLE_PERMISSIONS.keys()), {"admin", "operator", "viewer"})


if __name__ == "__main__":
    unittest.main()
