from __future__ import annotations

from datetime import datetime, timedelta
from http import HTTPStatus
from typing import Callable, Final, List, Mapping, Tuple

import httpx
import jwt
from clerk_backend_api import models, utils
from clerk_backend_api._hooks.types import HookContext
from clerk_backend_api.models import ClerkErrors
from clerk_backend_api.types import UNSET, OptionalNullable

from pytest_clerk_mock.models.errors import ClerkErrorCode
from pytest_clerk_mock.services.users import MockUsersClient
from pytest_clerk_mock.tokens import SESSION_TOKEN_ALGORITHM, session_signing_key
from pytest_clerk_mock.utils import (
    SIGN_IN_TICKET_URL,
    build_http_response,
    create_clerk_error,
    generate_clerk_id,
    get_request_value,
    resolve_optional_nullable,
)

SIGN_IN_TOKEN_NOT_FOUND_RESPONSE_TEXT: Final[str] = "Sign-in token not found."
DEFAULT_SIGN_IN_TOKEN_LIFETIME: Final[timedelta] = timedelta(days=30)


def _create_sign_in_token_not_found_error(sign_in_token_id: str) -> ClerkErrors:
    """Create a ClerkErrors exception for a missing sign-in token."""

    return create_clerk_error(
        status_code=HTTPStatus.NOT_FOUND,
        response_text=SIGN_IN_TOKEN_NOT_FOUND_RESPONSE_TEXT,
        code=ClerkErrorCode.RESOURCE_NOT_FOUND,
        message=f"Sign-in token not found: {sign_in_token_id}",
    )


def _milliseconds(moment: datetime) -> int:
    """Return a moment as Clerk's millisecond timestamp."""

    return int(moment.timestamp() * 1000)


class MockSignInTokensClient:
    """Mock implementation of Clerk's SignInTokens API."""

    def __init__(self, users: MockUsersClient) -> None:
        self._users = users
        self._tokens: dict[str, models.SignInToken] = {}

    @property
    def issued(self) -> list[models.SignInToken]:
        """Every sign-in token issued, oldest first."""

        return list(self._tokens.values())

    def reset(self) -> None:
        """Clear every issued sign-in token."""

        self._tokens.clear()

    def create(
        self,
        *,
        request: (
            models.CreateSignInTokenRequestBody | models.CreateSignInTokenRequestBodyTypedDict | None
        ) = None,
        retries: OptionalNullable[utils.RetryConfig] = UNSET,
        server_url: str | None = None,
        timeout_ms: int | None = None,
        http_headers: Mapping[str, str] | None = None,
    ) -> models.SignInToken:
        """Issue a sign-in ticket for a user."""

        _ = retries, server_url, timeout_ms, http_headers

        user_id = get_request_value(request, "user_id")
        self._users._get_user_or_error(user_id)
        issued_at = datetime.now()
        lifetime = resolve_optional_nullable(get_request_value(request, "expires_in_seconds"))
        expires_at = issued_at + (
            DEFAULT_SIGN_IN_TOKEN_LIFETIME if lifetime is None else timedelta(seconds=lifetime)
        )

        sign_in_token_id = generate_clerk_id("sit")
        ticket = jwt.encode(
            {"sid": sign_in_token_id, "sub": user_id, "exp": int(expires_at.timestamp())},
            session_signing_key(),
            algorithm=SESSION_TOKEN_ALGORITHM,
        )

        sign_in_token = models.SignInToken.model_validate(
            {
                "object": "sign_in_token",
                "id": sign_in_token_id,
                "status": "pending",
                "user_id": user_id,
                "token": ticket,
                "url": SIGN_IN_TICKET_URL.format(token=ticket),
                "created_at": _milliseconds(issued_at),
                "updated_at": _milliseconds(issued_at),
            }
        )

        self._tokens[sign_in_token.id] = sign_in_token

        return sign_in_token

    def revoke(
        self,
        *,
        sign_in_token_id: str,
        retries: OptionalNullable[utils.RetryConfig] = UNSET,
        server_url: str | None = None,
        timeout_ms: int | None = None,
        http_headers: Mapping[str, str] | None = None,
    ) -> models.SignInToken:
        """Revoke a pending sign-in ticket."""

        _ = retries, server_url, timeout_ms, http_headers

        if sign_in_token_id not in self._tokens:
            raise _create_sign_in_token_not_found_error(sign_in_token_id)

        revoked = self._tokens[sign_in_token_id].model_copy(
            update={"status": models.SignInTokenStatus.REVOKED, "updated_at": _milliseconds(datetime.now())}
        )

        self._tokens[sign_in_token_id] = revoked

        return revoked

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

    async def create_async(
        self,
        *,
        request: (
            models.CreateSignInTokenRequestBody | models.CreateSignInTokenRequestBodyTypedDict | None
        ) = None,
        retries: OptionalNullable[utils.RetryConfig] = UNSET,
        server_url: str | None = None,
        timeout_ms: int | None = None,
        http_headers: Mapping[str, str] | None = None,
    ) -> models.SignInToken:
        """Async version of create."""

        return self.create(
            request=request,
            retries=retries,
            server_url=server_url,
            timeout_ms=timeout_ms,
            http_headers=http_headers,
        )

    async def revoke_async(
        self,
        *,
        sign_in_token_id: str,
        retries: OptionalNullable[utils.RetryConfig] = UNSET,
        server_url: str | None = None,
        timeout_ms: int | None = None,
        http_headers: Mapping[str, str] | None = None,
    ) -> models.SignInToken:
        """Async version of revoke."""

        return self.revoke(
            sign_in_token_id=sign_in_token_id,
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
