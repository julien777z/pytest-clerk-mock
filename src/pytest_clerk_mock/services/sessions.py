from __future__ import annotations

from datetime import datetime, timedelta
from http import HTTPStatus
from typing import Any, Final, List, Mapping

from clerk_backend_api import models, utils
from clerk_backend_api.types import UNSET, OptionalNullable

from pytest_clerk_mock.models.errors import ClerkErrorCode
from pytest_clerk_mock.services.organization_memberships import MockOrganizationMembershipsClient
from pytest_clerk_mock.services.users import MockUsersClient
from pytest_clerk_mock.tokens import (
    SESSION_TOKEN_LIFETIME,
    build_session_token_claims,
    session_signing_key,
    sign_session_token,
)
from pytest_clerk_mock.utils import (
    clerk_milliseconds,
    create_clerk_error,
    create_clerk_not_found_error,
    generate_clerk_id,
    get_request_value,
    resolve_optional_nullable,
)

SESSION_LIFETIME: Final[timedelta] = timedelta(days=7)
SIGNED_OUT_MESSAGE: Final[str] = "You are signed out."


class MockSessionsClient:
    """Mock implementation of Clerk's Sessions API."""

    def __init__(
        self, users: MockUsersClient, organization_memberships: MockOrganizationMembershipsClient
    ) -> None:
        self._users = users
        self._organization_memberships = organization_memberships
        self._sessions: dict[str, models.Session] = {}

    def reset(self) -> None:
        """Clear every stored session."""

        self._sessions.clear()

    def get_or_error(self, session_id: str) -> models.Session:
        """Return a stored session, or raise the Clerk not-found error."""

        if session_id not in self._sessions:
            raise create_clerk_not_found_error(resource="Session", identifier=session_id)

        return self._sessions[session_id]

    def set_status(self, session_id: str, status: models.Status) -> models.Session:
        """Move a stored session to another status."""

        updated = self.get_or_error(session_id).model_copy(
            update={"status": status, "updated_at": clerk_milliseconds(datetime.now())}
        )

        self._sessions[session_id] = updated

        return updated

    def issue_token(self, session_id: str, expires_in_seconds: OptionalNullable[int] = UNSET) -> str:
        """Issue a signed session token for a stored session."""

        session = self.get_or_error(session_id)

        if session.status is not models.Status.ACTIVE or session.expire_at <= clerk_milliseconds(
            datetime.now()
        ):
            raise create_clerk_error(
                status_code=HTTPStatus.UNAUTHORIZED,
                code=ClerkErrorCode.SIGNED_OUT,
                message=SIGNED_OUT_MESSAGE,
                response_text=SIGNED_OUT_MESSAGE,
            )

        organization_id = session.last_active_organization_id
        org_role = None
        org_slug = None

        if organization_id is not None:
            membership = self._organization_memberships.get(
                organization_id=organization_id, user_id=session.user_id
            )

            org_role = membership.role
            org_slug = membership.organization.slug

        lifetime = resolve_optional_nullable(expires_in_seconds)
        claims = build_session_token_claims(
            user_id=session.user_id,
            session_id=session.id,
            org_id=organization_id,
            org_role=org_role,
            org_slug=org_slug,
            actor=None,
            expires_in=SESSION_TOKEN_LIFETIME if lifetime is None else timedelta(seconds=lifetime),
        )

        return sign_session_token(claims, session_signing_key())

    def create(
        self,
        *,
        request: models.CreateSessionRequestBody | models.CreateSessionRequestBodyTypedDict | None = None,
        retries: OptionalNullable[utils.RetryConfig] = UNSET,
        server_url: str | None = None,
        timeout_ms: int | None = None,
        http_headers: Mapping[str, str] | None = None,
    ) -> models.Session:
        """Start an active session for a user."""

        _ = retries, server_url, timeout_ms, http_headers

        user_id = get_request_value(request, "user_id")
        organization_id = get_request_value(request, "active_organization_id")

        self._users.get_user_or_error(user_id)

        if organization_id is not None:
            self._organization_memberships.get_stored_or_error(organization_id, user_id)

        started_at = datetime.now()
        session = models.Session.model_validate(
            {
                "object": "session",
                "id": generate_clerk_id("sess"),
                "user_id": user_id,
                "client_id": generate_clerk_id("client"),
                "status": "active",
                "last_active_organization_id": organization_id,
                "last_active_at": clerk_milliseconds(started_at),
                "expire_at": clerk_milliseconds(started_at + SESSION_LIFETIME),
                "abandon_at": clerk_milliseconds(started_at + SESSION_LIFETIME),
                "created_at": clerk_milliseconds(started_at),
                "updated_at": clerk_milliseconds(started_at),
            }
        )

        self._sessions[session.id] = session

        return session

    def get(
        self,
        *,
        session_id: str,
        retries: OptionalNullable[utils.RetryConfig] = UNSET,
        server_url: str | None = None,
        timeout_ms: int | None = None,
        http_headers: Mapping[str, str] | None = None,
    ) -> models.Session:
        """Get a session by ID."""

        _ = retries, server_url, timeout_ms, http_headers

        return self.get_or_error(session_id)

    def list(
        self,
        *,
        client_id: str | None = None,
        user_id: str | None = None,
        status: models.QueryParamStatus | None = None,
        paginated: bool | None = None,
        limit: int | None = 10,
        offset: int | None = 0,
        retries: OptionalNullable[utils.RetryConfig] = UNSET,
        server_url: str | None = None,
        timeout_ms: int | None = None,
        http_headers: Mapping[str, str] | None = None,
    ) -> List[models.Session]:
        """List sessions matching the given filters, newest first."""

        _ = paginated, retries, server_url, timeout_ms, http_headers

        matching = sorted(
            (
                session
                for session in self._sessions.values()
                if (client_id is None or session.client_id == client_id)
                and (user_id is None or session.user_id == user_id)
                and (status is None or session.status.value == status.value)
            ),
            key=lambda session: session.created_at,
            reverse=True,
        )

        start = offset or 0

        return matching[start : start + (limit or 10)]

    def revoke(
        self,
        *,
        session_id: str,
        retries: OptionalNullable[utils.RetryConfig] = UNSET,
        server_url: str | None = None,
        timeout_ms: int | None = None,
        http_headers: Mapping[str, str] | None = None,
    ) -> models.Session:
        """End a session so it can issue no more tokens."""

        _ = retries, server_url, timeout_ms, http_headers

        return self.set_status(session_id, models.Status.REVOKED)

    def create_token(
        self,
        *,
        session_id: str,
        expires_in_seconds: OptionalNullable[int] = UNSET,
        retries: OptionalNullable[utils.RetryConfig] = UNSET,
        server_url: str | None = None,
        timeout_ms: int | None = None,
        http_headers: Mapping[str, str] | None = None,
    ) -> models.CreateSessionTokenResponseBody:
        """Issue a session token."""

        _ = retries, server_url, timeout_ms, http_headers

        return models.CreateSessionTokenResponseBody.model_validate(
            {"object": "token", "jwt": self.issue_token(session_id, expires_in_seconds)}
        )

    def create_token_from_template(
        self,
        *,
        session_id: str,
        template_name: str,
        expires_in_seconds: OptionalNullable[int] = UNSET,
        retries: OptionalNullable[utils.RetryConfig] = UNSET,
        server_url: str | None = None,
        timeout_ms: int | None = None,
        http_headers: Mapping[str, str] | None = None,
    ) -> models.CreateSessionTokenFromTemplateResponseBody:
        """Issue a session token shaped by a JWT template."""

        _ = template_name, retries, server_url, timeout_ms, http_headers

        return models.CreateSessionTokenFromTemplateResponseBody.model_validate(
            {"object": "token", "jwt": self.issue_token(session_id, expires_in_seconds)}
        )

    def refresh(
        self,
        *,
        session_id: str,
        expired_token: str,
        refresh_token: str,
        request_origin: str,
        request_headers: OptionalNullable[Mapping[str, Any]] = UNSET,
        format_: OptionalNullable[models.Format] = models.Format.TOKEN,
        request_originating_ip: OptionalNullable[str] = UNSET,
        retries: OptionalNullable[utils.RetryConfig] = UNSET,
        server_url: str | None = None,
        timeout_ms: int | None = None,
        http_headers: Mapping[str, str] | None = None,
    ) -> models.SessionRefresh:
        """Issue a fresh token for a session."""

        _ = expired_token, refresh_token, request_origin, request_headers, format_, request_originating_ip
        _ = retries, server_url, timeout_ms, http_headers

        return models.Token.model_validate({"object": "token", "jwt": self.issue_token(session_id)})

    async def create_async(
        self,
        *,
        request: models.CreateSessionRequestBody | models.CreateSessionRequestBodyTypedDict | None = None,
        retries: OptionalNullable[utils.RetryConfig] = UNSET,
        server_url: str | None = None,
        timeout_ms: int | None = None,
        http_headers: Mapping[str, str] | None = None,
    ) -> models.Session:
        """Async version of create."""

        return self.create(
            request=request,
            retries=retries,
            server_url=server_url,
            timeout_ms=timeout_ms,
            http_headers=http_headers,
        )

    async def get_async(
        self,
        *,
        session_id: str,
        retries: OptionalNullable[utils.RetryConfig] = UNSET,
        server_url: str | None = None,
        timeout_ms: int | None = None,
        http_headers: Mapping[str, str] | None = None,
    ) -> models.Session:
        """Async version of get."""

        return self.get(
            session_id=session_id,
            retries=retries,
            server_url=server_url,
            timeout_ms=timeout_ms,
            http_headers=http_headers,
        )

    async def list_async(
        self,
        *,
        client_id: str | None = None,
        user_id: str | None = None,
        status: models.QueryParamStatus | None = None,
        paginated: bool | None = None,
        limit: int | None = 10,
        offset: int | None = 0,
        retries: OptionalNullable[utils.RetryConfig] = UNSET,
        server_url: str | None = None,
        timeout_ms: int | None = None,
        http_headers: Mapping[str, str] | None = None,
    ) -> List[models.Session]:
        """Async version of list."""

        return self.list(
            client_id=client_id,
            user_id=user_id,
            status=status,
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
        session_id: str,
        retries: OptionalNullable[utils.RetryConfig] = UNSET,
        server_url: str | None = None,
        timeout_ms: int | None = None,
        http_headers: Mapping[str, str] | None = None,
    ) -> models.Session:
        """Async version of revoke."""

        return self.revoke(
            session_id=session_id,
            retries=retries,
            server_url=server_url,
            timeout_ms=timeout_ms,
            http_headers=http_headers,
        )

    async def create_token_async(
        self,
        *,
        session_id: str,
        expires_in_seconds: OptionalNullable[int] = UNSET,
        retries: OptionalNullable[utils.RetryConfig] = UNSET,
        server_url: str | None = None,
        timeout_ms: int | None = None,
        http_headers: Mapping[str, str] | None = None,
    ) -> models.CreateSessionTokenResponseBody:
        """Async version of create_token."""

        return self.create_token(
            session_id=session_id,
            expires_in_seconds=expires_in_seconds,
            retries=retries,
            server_url=server_url,
            timeout_ms=timeout_ms,
            http_headers=http_headers,
        )

    async def create_token_from_template_async(
        self,
        *,
        session_id: str,
        template_name: str,
        expires_in_seconds: OptionalNullable[int] = UNSET,
        retries: OptionalNullable[utils.RetryConfig] = UNSET,
        server_url: str | None = None,
        timeout_ms: int | None = None,
        http_headers: Mapping[str, str] | None = None,
    ) -> models.CreateSessionTokenFromTemplateResponseBody:
        """Async version of create_token_from_template."""

        return self.create_token_from_template(
            session_id=session_id,
            template_name=template_name,
            expires_in_seconds=expires_in_seconds,
            retries=retries,
            server_url=server_url,
            timeout_ms=timeout_ms,
            http_headers=http_headers,
        )

    async def refresh_async(
        self,
        *,
        session_id: str,
        expired_token: str,
        refresh_token: str,
        request_origin: str,
        request_headers: OptionalNullable[Mapping[str, Any]] = UNSET,
        format_: OptionalNullable[models.Format] = models.Format.TOKEN,
        request_originating_ip: OptionalNullable[str] = UNSET,
        retries: OptionalNullable[utils.RetryConfig] = UNSET,
        server_url: str | None = None,
        timeout_ms: int | None = None,
        http_headers: Mapping[str, str] | None = None,
    ) -> models.SessionRefresh:
        """Async version of refresh."""

        return self.refresh(
            session_id=session_id,
            expired_token=expired_token,
            refresh_token=refresh_token,
            request_origin=request_origin,
            request_headers=request_headers,
            format_=format_,
            request_originating_ip=request_originating_ip,
            retries=retries,
            server_url=server_url,
            timeout_ms=timeout_ms,
            http_headers=http_headers,
        )
