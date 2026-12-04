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
from pytest_clerk_mock.services.organizations import MockOrganizationsClient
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
SHORTEST_SESSION_EXPIRY: Final[timedelta] = timedelta(minutes=5)
LONGEST_SESSION_EXPIRY: Final[timedelta] = timedelta(days=3650)
UPDATABLE_SESSION_STATUSES: Final[frozenset[models.Status]] = frozenset(
    {models.Status.ACTIVE, models.Status.PENDING}
)

SIGNED_OUT_MESSAGE: Final[str] = "You are signed out."
SESSION_NOT_UPDATABLE_MESSAGE: Final[str] = "Only an active or pending session can be updated."
EXPIRE_AT_OUT_OF_RANGE_MESSAGE: Final[str] = "expire_at must be between 5 minutes and 10 years from now."


class MockSessionsClient:
    """Mock implementation of Clerk's Sessions API."""

    def __init__(
        self,
        users: MockUsersClient,
        organizations: MockOrganizationsClient,
        organization_memberships: MockOrganizationMembershipsClient,
    ) -> None:
        self._users = users
        self._organizations = organizations
        self._organization_memberships = organization_memberships
        self._sessions: dict[str, models.Session] = {}
        self._reverifications: dict[str, models.Reverification] = {}

    def reset(self) -> None:
        """Clear every stored session and reverification."""

        self._sessions.clear()
        self._reverifications.clear()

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

    def end_user_sessions(self, user_id: str, status: models.Status) -> None:
        """Move every active or pending session a user holds to an ended status."""

        for session in [
            session
            for session in self._sessions.values()
            if session.user_id == user_id and session.status in UPDATABLE_SESSION_STATUSES
        ]:
            self.set_status(session.id, status)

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
        membership = None
        organization = None

        if organization_id is not None:
            membership = self._organizations.find_membership(organization_id, session.user_id)

        if membership is not None:
            organization = SessionTokenOrganization(
                id=membership.organization_id,
                rol=membership.role,
                slg=self._organizations.get_or_error(membership.organization_id).slug,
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
        reset_client_trust: bool | None = False,
    ) -> models.Session:
        """End a session so it can issue no more tokens."""

        _ = reset_client_trust

        return self.set_status(session_id, models.Status.REVOKED)

    def update(
        self,
        *,
        session_id: str,
        expire_at: datetime,
    ) -> models.Session:
        """Change when an active or pending session expires."""

        session = self.get_or_error(session_id)
        now = datetime.now(expire_at.tzinfo)

        if session.status not in UPDATABLE_SESSION_STATUSES:
            raise create_clerk_error(
                status_code=HTTPStatus.BAD_REQUEST,
                code=ClerkErrorCode.SESSION_NOT_UPDATABLE,
                message=SESSION_NOT_UPDATABLE_MESSAGE,
                response_text=SESSION_NOT_UPDATABLE_MESSAGE,
            )

        if not now + SHORTEST_SESSION_EXPIRY <= expire_at <= now + LONGEST_SESSION_EXPIRY:
            raise create_clerk_error(
                status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
                code=ClerkErrorCode.INVALID_VALUE,
                message=EXPIRE_AT_OUT_OF_RANGE_MESSAGE,
                response_text=EXPIRE_AT_OUT_OF_RANGE_MESSAGE,
            )

        expires = clerk_milliseconds(expire_at)
        updated = session.model_copy(
            update={
                "expire_at": expires,
                "abandon_at": max(session.abandon_at, expires),
                "updated_at": clerk_milliseconds(now),
            }
        )

        self._sessions[session_id] = updated

        return updated

    def add_reverification(
        self,
        session_id: str,
        level: models.Level = models.Level.FIRST_FACTOR,
    ) -> models.Reverification:
        """Record a completed reverification of a session at the given level."""

        session = self.get_or_error(session_id)
        verified_at = clerk_milliseconds(datetime.now())
        reverification = models.Reverification(
            object=models.ReverificationObject.REVERIFICATION,
            id=generate_clerk_id("rev"),
            session_id=session_id,
            user_id=session.user_id,
            level=level,
            status=models.ReverificationStatus.COMPLETE,
            first_factor_verified_at=None if level is models.Level.SECOND_FACTOR else verified_at,
            second_factor_verified_at=None if level is models.Level.FIRST_FACTOR else verified_at,
            created_at=verified_at,
            updated_at=verified_at,
        )

        self._reverifications[reverification.id] = reverification

        return reverification

    def get_reverification(
        self,
        *,
        session_id: str,
        reverification_id: str,
    ) -> models.Reverification:
        """Get a reverification scoped to a session."""

        self.get_or_error(session_id)

        reverification = self._reverifications.get(reverification_id)

        if reverification is None or reverification.session_id != session_id:
            raise create_clerk_not_found_error(resource="Reverification", identifier=reverification_id)

        return reverification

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
