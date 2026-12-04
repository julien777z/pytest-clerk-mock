from __future__ import annotations

from typing import Mapping

from clerk_backend_api import models, utils
from clerk_backend_api.types import UNSET, OptionalNullable

from pytest_clerk_mock.tokens import build_session_jwks


class MockJwksClient:
    """Mock implementation of Clerk's JWKS API."""

    def get_jwks(
        self,
        *,
        retries: OptionalNullable[utils.RetryConfig] = UNSET,
        server_url: str | None = None,
        timeout_ms: int | None = None,
        http_headers: Mapping[str, str] | None = None,
    ) -> models.Jwks:
        """Return the public keys that verify session tokens."""

        _ = retries, server_url, timeout_ms, http_headers

        return build_session_jwks()

    async def get_jwks_async(
        self,
        *,
        retries: OptionalNullable[utils.RetryConfig] = UNSET,
        server_url: str | None = None,
        timeout_ms: int | None = None,
        http_headers: Mapping[str, str] | None = None,
    ) -> models.Jwks:
        """Async version of get_jwks."""

        return self.get_jwks(
            retries=retries,
            server_url=server_url,
            timeout_ms=timeout_ms,
            http_headers=http_headers,
        )
