from datetime import UTC, datetime, timedelta
from http import HTTPStatus

import jwt
import pytest
from clerk_backend_api import Clerk
from clerk_backend_api.models import (
    ClerkErrors,
    CreateOrganizationRequestBody,
    CreateSessionRequestBody,
    Level,
    QueryParamStatus,
    ReverificationStatus,
    Status,
)

from pytest_clerk_mock.client import MockClerkClient
from pytest_clerk_mock.models.errors import ClerkErrorCode
from pytest_clerk_mock.tokens import SESSION_TOKEN_ALGORITHM

LONGER_LIFETIME = timedelta(days=90)


class TestSessions:
    """Test that sessions start, issue tokens and end."""

    async def test_session_issues_tokens(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """Test that a started session is active and issues a token naming it."""

        user = clerk.users.create(email_address=["session@example.test"])

        session = await clerk.sessions.create_async(request=CreateSessionRequestBody(user_id=user.id))
        token = await clerk.sessions.create_token_async(session_id=session.id)
        templated = clerk.sessions.create_token_from_template(session_id=session.id, template_name="example")

        assert session.status is Status.ACTIVE
        assert session.user_id == user.id
        assert (
            jwt.decode(token.jwt, mock_clerk.jwt_public_key, algorithms=[SESSION_TOKEN_ALGORITHM])["sid"]
            == session.id
        )

        assert (
            jwt.decode(templated.jwt, mock_clerk.jwt_public_key, algorithms=[SESSION_TOKEN_ALGORITHM])["sub"]
            == user.id
        )

    def test_token_lifetime_follows_the_request(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """Test that a token asked to expire in a given time carries that expiry."""

        user = clerk.users.create(email_address=["session@example.test"])
        session = clerk.sessions.create(request=CreateSessionRequestBody(user_id=user.id))

        token = clerk.sessions.create_token(session_id=session.id, expires_in_seconds=600)
        claims = jwt.decode(token.jwt, mock_clerk.jwt_public_key, algorithms=[SESSION_TOKEN_ALGORITHM])

        assert claims["exp"] - claims["iat"] == 600

    def test_update_extends_expiry_and_abandonment(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """Test that a later expiry moves both expire_at and abandon_at to it."""

        user = clerk.users.create(email_address=["session@example.test"])
        session = clerk.sessions.create(request=CreateSessionRequestBody(user_id=user.id))
        expire_at = datetime.now(UTC) + LONGER_LIFETIME
        expected = int(expire_at.timestamp() * 1000)

        updated = clerk.sessions.update(session_id=session.id, expire_at=expire_at)

        assert updated.expire_at == expected
        assert updated.abandon_at == expected
        assert clerk.sessions.get(session_id=session.id).expire_at == expected

    @pytest.mark.parametrize(
        ("revoked", "expires_in", "status"),
        [
            (True, LONGER_LIFETIME, HTTPStatus.BAD_REQUEST),
            (False, timedelta(minutes=1), HTTPStatus.UNPROCESSABLE_ENTITY),
            (False, timedelta(days=3660), HTTPStatus.UNPROCESSABLE_ENTITY),
        ],
        ids=("revoked", "too-soon", "too-late"),
    )
    def test_update_is_refused(
        self,
        mock_clerk: MockClerkClient,
        clerk: Clerk,
        revoked: bool,
        expires_in: timedelta,
        status: HTTPStatus,
    ) -> None:
        """Test that an ended session, or an expiry outside five minutes to ten years, is refused."""

        user = clerk.users.create(email_address=["session@example.test"])
        session = clerk.sessions.create(request=CreateSessionRequestBody(user_id=user.id))

        if revoked:
            clerk.sessions.revoke(session_id=session.id)

        with pytest.raises(ClerkErrors) as error:
            clerk.sessions.update(session_id=session.id, expire_at=datetime.now(UTC) + expires_in)

        assert error.value.raw_response.status_code == status

    def test_reverification_is_read_through_its_session(
        self, mock_clerk: MockClerkClient, clerk: Clerk
    ) -> None:
        """Test that a reverification reads back under its session and is not found under another."""

        user = clerk.users.create(email_address=["session@example.test"])
        session = clerk.sessions.create(request=CreateSessionRequestBody(user_id=user.id))
        other = clerk.sessions.create(request=CreateSessionRequestBody(user_id=user.id))
        reverification = mock_clerk.sessions.add_reverification(session.id, Level.MULTI_FACTOR)

        read = clerk.sessions.get_reverification(session_id=session.id, reverification_id=reverification.id)

        assert read.status is ReverificationStatus.COMPLETE
        assert read.second_factor_verified_at == read.first_factor_verified_at

        with pytest.raises(ClerkErrors) as error:
            clerk.sessions.get_reverification(session_id=other.id, reverification_id=reverification.id)

        assert error.value.raw_response.status_code == HTTPStatus.NOT_FOUND

    def test_list_filters_by_user_and_status(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """Test that listing returns only the sessions matching every filter given."""

        first = clerk.users.create(email_address=["first@example.test"])
        second = clerk.users.create(email_address=["second@example.test"])
        kept = clerk.sessions.create(request=CreateSessionRequestBody(user_id=first.id))
        ended = clerk.sessions.create(request=CreateSessionRequestBody(user_id=first.id))
        clerk.sessions.create(request=CreateSessionRequestBody(user_id=second.id))

        clerk.sessions.revoke(session_id=ended.id)
        active = clerk.sessions.list(user_id=first.id, status=QueryParamStatus.ACTIVE)

        assert [session.id for session in active] == [kept.id]

    async def test_revoked_session_reads_back_revoked(
        self, mock_clerk: MockClerkClient, clerk: Clerk
    ) -> None:
        """Test that a revoked session reads back as revoked."""

        user = clerk.users.create(email_address=["session@example.test"])
        session = clerk.sessions.create(request=CreateSessionRequestBody(user_id=user.id))

        await clerk.sessions.revoke_async(session_id=session.id)

        assert clerk.sessions.get(session_id=session.id).status is Status.REVOKED

    def test_token_carries_the_active_organization(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """Test that a session in an organization issues tokens naming it, its slug and the member's role."""

        user = clerk.users.create(email_address=["session@example.test"])
        organization = clerk.organizations.create(
            request=CreateOrganizationRequestBody(name="Acme", slug="acme", created_by=user.id)
        )

        clerk.organization_memberships.create(
            organization_id=organization.id, user_id=user.id, role="org:member"
        )

        session = clerk.sessions.create(
            request=CreateSessionRequestBody(user_id=user.id, active_organization_id=organization.id)
        )

        token = clerk.sessions.create_token(session_id=session.id)
        claims = jwt.decode(token.jwt, mock_clerk.jwt_public_key, algorithms=[SESSION_TOKEN_ALGORITHM])

        assert claims["o"] == {"id": organization.id, "rol": "member", "slg": "acme"}

    @pytest.mark.parametrize("removal", ("organization", "membership"))
    def test_token_drops_an_organization_the_user_left(
        self, mock_clerk: MockClerkClient, clerk: Clerk, removal: str
    ) -> None:
        """Test that a session whose organization or membership is gone issues a token without it."""

        user = clerk.users.create(email_address=["session@example.test"])
        organization = clerk.organizations.create(request=CreateOrganizationRequestBody(name="Acme"))

        clerk.organization_memberships.create(
            organization_id=organization.id, user_id=user.id, role="org:member"
        )

        session = clerk.sessions.create(
            request=CreateSessionRequestBody(user_id=user.id, active_organization_id=organization.id)
        )

        if removal == "organization":
            clerk.organizations.delete(organization_id=organization.id)
        else:
            clerk.organization_memberships.delete(organization_id=organization.id, user_id=user.id)

        token = clerk.sessions.create_token(session_id=session.id)
        claims = jwt.decode(token.jwt, mock_clerk.jwt_public_key, algorithms=[SESSION_TOKEN_ALGORITHM])

        assert claims["sid"] == session.id
        assert "o" not in claims

    def test_session_outside_a_membership_is_refused(self, clerk: Clerk) -> None:
        """Test that a session cannot start in an organization the user does not belong to."""

        user = clerk.users.create(email_address=["session@example.test"])
        organization = clerk.organizations.create(request=CreateOrganizationRequestBody(name="Acme"))

        with pytest.raises(ClerkErrors) as exc_info:
            clerk.sessions.create(
                request=CreateSessionRequestBody(user_id=user.id, active_organization_id=organization.id)
            )

        assert exc_info.value.raw_response.status_code == HTTPStatus.NOT_FOUND

    @pytest.mark.parametrize("status", (Status.ENDED, Status.EXPIRED))
    @pytest.mark.parametrize("templated", (False, True), ids=("token", "template"))
    def test_inactive_session_issues_no_token(
        self, mock_clerk: MockClerkClient, clerk: Clerk, status: Status, templated: bool
    ) -> None:
        """Test that a session no longer active is refused a token with a 401 error body."""

        user = clerk.users.create(email_address=["session@example.test"])
        session = clerk.sessions.create(request=CreateSessionRequestBody(user_id=user.id))

        mock_clerk.sessions.set_status(session.id, status)

        with pytest.raises(ClerkErrors) as error:
            if templated:
                clerk.sessions.create_token_from_template(session_id=session.id, template_name="example")
            else:
                clerk.sessions.create_token(session_id=session.id)

        assert error.value.raw_response.status_code == HTTPStatus.UNAUTHORIZED
        assert error.value.data.errors[0].code == ClerkErrorCode.SIGNED_OUT

    def test_revoked_session_issues_no_token(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """Test that revoking a session through the SDK stops it issuing tokens."""

        user = clerk.users.create(email_address=["session@example.test"])
        session = clerk.sessions.create(request=CreateSessionRequestBody(user_id=user.id))

        clerk.sessions.revoke(session_id=session.id, reset_client_trust=True)

        with pytest.raises(ClerkErrors) as error:
            clerk.sessions.create_token(session_id=session.id)

        assert error.value.data.errors[0].code == ClerkErrorCode.SIGNED_OUT

    def test_deleted_users_session_issues_no_token(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """Test that deleting a user removes its sessions, which then issue no tokens."""

        user = clerk.users.create(email_address=["session@example.test"])
        session = clerk.sessions.create(request=CreateSessionRequestBody(user_id=user.id))

        clerk.users.delete(user_id=user.id)

        with pytest.raises(ClerkErrors) as error:
            clerk.sessions.create_token(session_id=session.id)

        assert clerk.sessions.get(session_id=session.id).status is Status.REMOVED
        assert error.value.raw_response.status_code == HTTPStatus.UNAUTHORIZED

    def test_unknown_session_is_not_found(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """Test that a token for an unknown session raises Clerk's not-found error."""

        with pytest.raises(ClerkErrors):
            clerk.sessions.create_token(session_id="sess_missing")

    def test_refresh_issues_a_new_token(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """Test that refreshing a session returns a fresh token."""

        user = clerk.users.create(email_address=["session@example.test"])
        session = clerk.sessions.create(request=CreateSessionRequestBody(user_id=user.id))

        refreshed = clerk.sessions.refresh(
            session_id=session.id,
            expired_token="expired",
            refresh_token="refresh",
            request_origin="https://app.example.test",
        )

        assert (
            jwt.decode(refreshed.jwt, mock_clerk.jwt_public_key, algorithms=[SESSION_TOKEN_ALGORITHM])["sid"]
            == session.id
        )
