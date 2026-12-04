from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timedelta
from http import HTTPStatus
from typing import TYPE_CHECKING, Final, List

from clerk_backend_api import models
from clerk_backend_api.types import UNSET, OptionalNullable

from pytest_clerk_mock.models.auth import SessionTokenOrganization
from pytest_clerk_mock.models.errors import ClerkErrorCode
from pytest_clerk_mock.services.organization_memberships import MockOrganizationMembershipsClient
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

if TYPE_CHECKING:
    from pytest_clerk_mock.services.users import MockUsersClient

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

    def remove_user(self, user_id: str) -> None:
        """Mark every session a user holds as removed."""

        for session in [session for session in self._sessions.values() if session.user_id == user_id]:
            self.set_status(session.id, models.Status.REMOVED)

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
        organization = None

        if organization_id is not None:
            membership = self._organization_memberships.get(
                organization_id=organization_id, user_id=session.user_id
            )

            organization = SessionTokenOrganization(
                id=organization_id, rol=membership.role, slg=membership.organization.slug
            )

        lifetime = resolve_optional_nullable(expires_in_seconds)
        claims = build_session_token_claims(
            user_id=session.user_id,
            session_id=session.id,
            organization=organization,
            actor=None,
            expires_in=SESSION_TOKEN_LIFETIME if lifetime is None else timedelta(seconds=lifetime),
        )

        return sign_session_token(claims, session_signing_key())

    def create(
        self,
        *,
        request: models.CreateSessionRequestBody | models.CreateSessionRequestBodyTypedDict | None = None,
    ) -> models.Session:
        """Start an active session for a user."""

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
    ) -> models.Session:
        """Get a session by ID."""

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
    ) -> List[models.Session]:
        """List sessions matching the given filters, newest first."""

        _ = paginated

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
    ) -> models.Session:
        """End a session so it can issue no more tokens."""

        return self.set_status(session_id, models.Status.REVOKED)

    def create_token(
        self,
        *,
        session_id: str,
        expires_in_seconds: OptionalNullable[int] = UNSET,
    ) -> models.CreateSessionTokenResponseBody:
        """Issue a session token."""

        return models.CreateSessionTokenResponseBody.model_validate(
            {"object": "token", "jwt": self.issue_token(session_id, expires_in_seconds)}
        )

    def create_token_from_template(
        self,
        *,
        session_id: str,
        template_name: str,
        expires_in_seconds: OptionalNullable[int] = UNSET,
    ) -> models.CreateSessionTokenFromTemplateResponseBody:
        """Issue a session token shaped by a JWT template."""

        _ = template_name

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
        request_headers: OptionalNullable[Mapping[str, object]] = UNSET,
        format_: OptionalNullable[models.Format] = models.Format.TOKEN,
        request_originating_ip: OptionalNullable[str] = UNSET,
    ) -> models.SessionRefresh:
        """Issue a fresh token for a session."""

        _ = expired_token, refresh_token, request_origin, request_headers, format_, request_originating_ip
        return models.Token.model_validate({"object": "token", "jwt": self.issue_token(session_id)})
