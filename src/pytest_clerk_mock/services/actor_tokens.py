from __future__ import annotations

from datetime import datetime
from typing import Mapping

from clerk_backend_api import models, utils
from clerk_backend_api.types import UNSET, OptionalNullable

from pytest_clerk_mock.services.users import MockUsersClient
from pytest_clerk_mock.utils import (
    SIGN_IN_TICKET_URL,
    clerk_milliseconds,
    create_clerk_not_found_error,
    generate_clerk_id,
    get_request_value,
)


class MockActorTokensClient:
    """Mock implementation of Clerk's ActorTokens API."""

    def __init__(self, users: MockUsersClient) -> None:
        self._users = users
        self._tokens: dict[str, models.ActorToken] = {}

    def reset(self) -> None:
        """Clear every issued actor token."""

        self._tokens.clear()

    def create(
        self,
        *,
        request: (
            models.CreateActorTokenRequestBody | models.CreateActorTokenRequestBodyTypedDict | None
        ) = None,
        retries: OptionalNullable[utils.RetryConfig] = UNSET,
        server_url: str | None = None,
        timeout_ms: int | None = None,
        http_headers: Mapping[str, str] | None = None,
    ) -> models.ActorToken:
        """Issue a pending actor token letting one user act as another."""

        _ = retries, server_url, timeout_ms, http_headers

        user_id = get_request_value(request, "user_id")

        self._users.get_user_or_error(user_id)

        token = generate_clerk_id("act_tkn")
        issued_at = clerk_milliseconds(datetime.now())
        actor_token = models.ActorToken.model_validate(
            {
                "object": "actor_token",
                "id": generate_clerk_id("act"),
                "status": "pending",
                "user_id": user_id,
                "actor": get_request_value(request, "actor"),
                "token": token,
                "url": SIGN_IN_TICKET_URL.format(token=token),
                "created_at": issued_at,
                "updated_at": issued_at,
            }
        )

        self._tokens[actor_token.id] = actor_token

        return actor_token

    def revoke(
        self,
        *,
        actor_token_id: str,
        retries: OptionalNullable[utils.RetryConfig] = UNSET,
        server_url: str | None = None,
        timeout_ms: int | None = None,
        http_headers: Mapping[str, str] | None = None,
    ) -> models.ActorToken:
        """Revoke an actor token so it can no longer be used."""

        _ = retries, server_url, timeout_ms, http_headers

        if actor_token_id not in self._tokens:
            raise create_clerk_not_found_error(resource="Actor token", identifier=actor_token_id)

        revoked = self._tokens[actor_token_id].model_copy(
            update={
                "status": models.ActorTokenStatus.REVOKED,
                "updated_at": clerk_milliseconds(datetime.now()),
            }
        )

        self._tokens[actor_token_id] = revoked

        return revoked

    async def create_async(
        self,
        *,
        request: (
            models.CreateActorTokenRequestBody | models.CreateActorTokenRequestBodyTypedDict | None
        ) = None,
        retries: OptionalNullable[utils.RetryConfig] = UNSET,
        server_url: str | None = None,
        timeout_ms: int | None = None,
        http_headers: Mapping[str, str] | None = None,
    ) -> models.ActorToken:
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
        actor_token_id: str,
        retries: OptionalNullable[utils.RetryConfig] = UNSET,
        server_url: str | None = None,
        timeout_ms: int | None = None,
        http_headers: Mapping[str, str] | None = None,
    ) -> models.ActorToken:
        """Async version of revoke."""

        return self.revoke(
            actor_token_id=actor_token_id,
            retries=retries,
            server_url=server_url,
            timeout_ms=timeout_ms,
            http_headers=http_headers,
        )
