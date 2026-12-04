from __future__ import annotations

from datetime import datetime, timedelta
from http import HTTPStatus
from typing import Callable, Final, Iterable, List, Mapping, Tuple

import httpx
from clerk_backend_api import models, utils
from clerk_backend_api._hooks.types import HookContext
from clerk_backend_api.models import ClerkErrors
from clerk_backend_api.types import UNSET, OptionalNullable

from pytest_clerk_mock.models.errors import ClerkErrorCode
from pytest_clerk_mock.utils import (
    SIGN_IN_TICKET_URL,
    build_http_response,
    create_clerk_error,
    generate_clerk_id,
    get_request_value,
    resolve_optional_nullable,
)

INVITATION_NOT_FOUND_RESPONSE_TEXT: Final[str] = "Invitation not found."
DEFAULT_INVITATION_LIFETIME: Final[timedelta] = timedelta(days=30)
DESCENDING_PREFIX: Final[str] = "-"


def _create_invitation_not_found_error(invitation_id: str) -> ClerkErrors:
    """Create a ClerkErrors exception for a missing invitation."""

    return create_clerk_error(
        status_code=HTTPStatus.NOT_FOUND,
        response_text=INVITATION_NOT_FOUND_RESPONSE_TEXT,
        code=ClerkErrorCode.RESOURCE_NOT_FOUND,
        message=f"Invitation not found: {invitation_id}",
    )


def _milliseconds(moment: datetime) -> int:
    """Return a moment as Clerk's millisecond timestamp."""

    return int(moment.timestamp() * 1000)


class MockInvitationsClient:
    """Mock implementation of Clerk's Invitations API."""

    def __init__(self) -> None:
        self._invitations: dict[str, models.Invitation] = {}

    @property
    def issued(self) -> list[models.Invitation]:
        """Every invitation sent, oldest first."""

        return list(self._invitations.values())

    def reset(self) -> None:
        """Clear every invitation."""

        self._invitations.clear()

    def _invite(
        self,
        request: (
            models.CreateInvitationRequestBody
            | models.CreateInvitationRequestBodyTypedDict
            | models.RequestBody
            | models.RequestBodyTypedDict
            | None
        ),
    ) -> models.Invitation:
        """Store a pending invitation for one email address."""

        created_at = datetime.now()
        lifetime = resolve_optional_nullable(get_request_value(request, "expires_in_days"))
        invitation_id = generate_clerk_id("inv")
        invitation = models.Invitation.model_validate(
            {
                "object": "invitation",
                "id": invitation_id,
                "email_address": get_request_value(request, "email_address"),
                "public_metadata": resolve_optional_nullable(
                    get_request_value(request, "public_metadata", UNSET)
                )
                or {},
                "status": "pending",
                "revoked": False,
                "url": SIGN_IN_TICKET_URL.format(token=invitation_id),
                "expires_at": _milliseconds(
                    created_at
                    + (DEFAULT_INVITATION_LIFETIME if lifetime is None else timedelta(days=lifetime))
                ),
                "created_at": _milliseconds(created_at),
                "updated_at": _milliseconds(created_at),
            }
        )

        self._invitations[invitation.id] = invitation

        return invitation

    def create(
        self,
        *,
        request: (
            models.CreateInvitationRequestBody | models.CreateInvitationRequestBodyTypedDict | None
        ) = None,
        retries: OptionalNullable[utils.RetryConfig] = UNSET,
        server_url: str | None = None,
        timeout_ms: int | None = None,
        http_headers: Mapping[str, str] | None = None,
    ) -> models.Invitation:
        """Invite an email address to sign up."""

        _ = retries, server_url, timeout_ms, http_headers

        return self._invite(request)

    def bulk_create(
        self,
        *,
        request: Iterable[models.RequestBody] | Iterable[models.RequestBodyTypedDict] | None = None,
        retries: OptionalNullable[utils.RetryConfig] = UNSET,
        server_url: str | None = None,
        timeout_ms: int | None = None,
        http_headers: Mapping[str, str] | None = None,
    ) -> List[models.Invitation]:
        """Invite several email addresses at once."""

        _ = retries, server_url, timeout_ms, http_headers

        return [self._invite(item) for item in request or []]

    def list(
        self,
        *,
        status: models.ListInvitationsQueryParamStatus | None = None,
        query: str | None = None,
        order_by: str | None = "-created_at",
        paginated: bool | None = None,
        limit: int | None = 10,
        offset: int | None = 0,
        retries: OptionalNullable[utils.RetryConfig] = UNSET,
        server_url: str | None = None,
        timeout_ms: int | None = None,
        http_headers: Mapping[str, str] | None = None,
    ) -> List[models.Invitation]:
        """List invitations matching a status and an email address search."""

        _ = paginated, retries, server_url, timeout_ms, http_headers

        sort_field = (order_by or "-created_at").removeprefix(DESCENDING_PREFIX).removeprefix("+")
        matching = sorted(
            (
                invitation
                for invitation in self._invitations.values()
                if (status is None or invitation.status.value == status.value)
                and (query is None or query.lower() in invitation.email_address.lower())
            ),
            key=lambda invitation: getattr(invitation, sort_field),
            reverse=(order_by or "").startswith(DESCENDING_PREFIX),
        )

        start = offset or 0

        return matching[start : start + (limit or 10)]

    def revoke(
        self,
        *,
        invitation_id: str,
        retries: OptionalNullable[utils.RetryConfig] = UNSET,
        server_url: str | None = None,
        timeout_ms: int | None = None,
        http_headers: Mapping[str, str] | None = None,
    ) -> models.InvitationRevoked:
        """Revoke a pending invitation."""

        _ = retries, server_url, timeout_ms, http_headers

        if invitation_id not in self._invitations:
            raise _create_invitation_not_found_error(invitation_id)

        revoked = self._invitations[invitation_id].model_copy(
            update={
                "status": models.InvitationStatus.REVOKED,
                "revoked": True,
                "updated_at": _milliseconds(datetime.now()),
            }
        )

        self._invitations[invitation_id] = revoked

        return models.InvitationRevoked.model_validate(revoked.model_dump(by_alias=True))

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
            models.CreateInvitationRequestBody | models.CreateInvitationRequestBodyTypedDict | None
        ) = None,
        retries: OptionalNullable[utils.RetryConfig] = UNSET,
        server_url: str | None = None,
        timeout_ms: int | None = None,
        http_headers: Mapping[str, str] | None = None,
    ) -> models.Invitation:
        """Async version of create."""

        return self.create(
            request=request,
            retries=retries,
            server_url=server_url,
            timeout_ms=timeout_ms,
            http_headers=http_headers,
        )

    async def bulk_create_async(
        self,
        *,
        request: Iterable[models.RequestBody] | Iterable[models.RequestBodyTypedDict] | None = None,
        retries: OptionalNullable[utils.RetryConfig] = UNSET,
        server_url: str | None = None,
        timeout_ms: int | None = None,
        http_headers: Mapping[str, str] | None = None,
    ) -> List[models.Invitation]:
        """Async version of bulk_create."""

        return self.bulk_create(
            request=request,
            retries=retries,
            server_url=server_url,
            timeout_ms=timeout_ms,
            http_headers=http_headers,
        )

    async def list_async(
        self,
        *,
        status: models.ListInvitationsQueryParamStatus | None = None,
        query: str | None = None,
        order_by: str | None = "-created_at",
        paginated: bool | None = None,
        limit: int | None = 10,
        offset: int | None = 0,
        retries: OptionalNullable[utils.RetryConfig] = UNSET,
        server_url: str | None = None,
        timeout_ms: int | None = None,
        http_headers: Mapping[str, str] | None = None,
    ) -> List[models.Invitation]:
        """Async version of list."""

        return self.list(
            status=status,
            query=query,
            order_by=order_by,
            paginated=paginated,
            limit=limit,
            offset=offset,
            retries=retries,
            server_url=server_url,
            timeout_ms=timeout_ms,
            http_headers=http_headers,
        )

    async def revoke_async(
        self,
        *,
        invitation_id: str,
        retries: OptionalNullable[utils.RetryConfig] = UNSET,
        server_url: str | None = None,
        timeout_ms: int | None = None,
        http_headers: Mapping[str, str] | None = None,
    ) -> models.InvitationRevoked:
        """Async version of revoke."""

        return self.revoke(
            invitation_id=invitation_id,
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
