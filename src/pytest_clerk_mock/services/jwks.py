from __future__ import annotations

from clerk_backend_api import models

from pytest_clerk_mock.tokens import build_session_jwks


class MockJwksClient:
    """Mock implementation of Clerk's JWKS API."""

    def get_jwks(self) -> models.Jwks:
        """Return the public keys that verify session tokens."""

        return build_session_jwks()
