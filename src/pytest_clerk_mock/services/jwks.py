from __future__ import annotations

from typing import Callable, List, Mapping, Tuple

import httpx
from clerk_backend_api import models, utils
from clerk_backend_api._hooks.types import HookContext
from clerk_backend_api.types import UNSET, OptionalNullable

from pytest_clerk_mock.tokens import build_session_jwks
from pytest_clerk_mock.utils import build_http_response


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

    def do_request(
        self,
        hook_ctx: HookContext,
        request: httpx.Request,
        is_error_status_code: Callable[[int], bool],
        stream: bool = False,
        retry_config: Tuple[utils.RetryConfig, List[str]] | None = None,
    ) -> httpx.Response:
        """Return a generic successful response for low-level SDK hooks."""

        _ = hook_ctx, request, is_error_status_code, stream, retry_config

        return build_http_response()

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

    async def do_request_async(
        self,
        hook_ctx: HookContext,
        request: httpx.Request,
        is_error_status_code: Callable[[int], bool],
        stream: bool = False,
        retry_config: Tuple[utils.RetryConfig, List[str]] | None = None,
    ) -> httpx.Response:
        """Async version of do_request."""

        return self.do_request(
            hook_ctx,
            request,
            is_error_status_code,
            stream=stream,
            retry_config=retry_config,
        )
