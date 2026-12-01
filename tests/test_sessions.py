import jwt
import pytest
from clerk_backend_api import Clerk
from clerk_backend_api.models import ClerkErrors, CreateSessionRequestBody, QueryParamStatus, Status

from pytest_clerk_mock.client import MockClerkClient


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
        assert jwt.decode(token.jwt, mock_clerk.jwt_public_key, algorithms=["RS256"])["sid"] == session.id
        assert jwt.decode(templated.jwt, mock_clerk.jwt_public_key, algorithms=["RS256"])["sub"] == user.id

    def test_token_lifetime_follows_the_request(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """Test that a token asked to expire in a given time carries that expiry."""

        user = clerk.users.create(email_address=["session@example.test"])
        session = clerk.sessions.create(request={"user_id": user.id})

        token = clerk.sessions.create_token(session_id=session.id, expires_in_seconds=600)
        claims = jwt.decode(token.jwt, mock_clerk.jwt_public_key, algorithms=["RS256"])

        assert claims["exp"] - claims["iat"] == 600

    def test_list_filters_by_user_and_status(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """Test that listing returns only the sessions matching every filter given."""

        first = clerk.users.create(email_address=["first@example.test"])
        second = clerk.users.create(email_address=["second@example.test"])
        kept = clerk.sessions.create(request={"user_id": first.id})
        ended = clerk.sessions.create(request={"user_id": first.id})
        clerk.sessions.create(request={"user_id": second.id})

        clerk.sessions.revoke(session_id=ended.id)
        active = clerk.sessions.list(user_id=first.id, status=QueryParamStatus.ACTIVE)

        assert [session.id for session in active] == [kept.id]

    async def test_revoked_session_reads_back_revoked(
        self, mock_clerk: MockClerkClient, clerk: Clerk
    ) -> None:
        """Test that a revoked session reads back as revoked."""

        user = clerk.users.create(email_address=["session@example.test"])
        session = clerk.sessions.create(request={"user_id": user.id})

        await clerk.sessions.revoke_async(session_id=session.id)

        assert clerk.sessions.get(session_id=session.id).status is Status.REVOKED

    def test_unknown_session_is_not_found(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """Test that a token for an unknown session raises Clerk's not-found error."""

        with pytest.raises(ClerkErrors):
            clerk.sessions.create_token(session_id="sess_missing")

    def test_refresh_issues_a_new_token(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """Test that refreshing a session returns a fresh token."""

        user = clerk.users.create(email_address=["session@example.test"])
        session = clerk.sessions.create(request={"user_id": user.id})

        refreshed = clerk.sessions.refresh(
            session_id=session.id,
            expired_token="expired",
            refresh_token="refresh",
            request_origin="https://app.example.test",
        )

        assert jwt.decode(refreshed.jwt, mock_clerk.jwt_public_key, algorithms=["RS256"])["sid"] == session.id
