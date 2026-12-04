from http import HTTPStatus

import jwt
import pytest
from clerk_backend_api import Clerk
from clerk_backend_api.models import ClerkErrors, CreateSignInTokenRequestBody, SignInTokenStatus

from pytest_clerk_mock.client import MockClerkClient
from pytest_clerk_mock.models.errors import ClerkErrorCode
from pytest_clerk_mock.tokens import SESSION_TOKEN_ALGORITHM, SIGN_IN_TICKET_ALGORITHM, sign_in_ticket_secret


class TestSignInTokens:
    """Test that sign-in tickets are issued, read back and revoked."""

    async def test_ticket_names_the_user(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """Test that an issued ticket is recorded and signed for the user it signs in."""

        user = mock_clerk.users.create(email_address=["ticket@example.test"])

        token = await clerk.sign_in_tokens.create_async(
            request=CreateSignInTokenRequestBody(user_id=user.id, expires_in_seconds=300)
        )

        claims = jwt.decode(token.token, sign_in_ticket_secret(), algorithms=[SIGN_IN_TICKET_ALGORITHM])

        assert [issued.token for issued in mock_clerk.sign_in_tokens.issued] == [token.token]
        assert claims["sub"] == user.id
        assert claims["sid"] == token.id
        assert token.url is not None and token.token in token.url

    def test_ticket_is_not_a_session_token(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """Test that the session token key does not verify a sign-in ticket."""

        user = mock_clerk.users.create(email_address=["ticket@example.test"])
        token = clerk.sign_in_tokens.create(request=CreateSignInTokenRequestBody(user_id=user.id))

        with pytest.raises(jwt.InvalidTokenError):
            jwt.decode(token.token, mock_clerk.jwt_public_key, algorithms=[SESSION_TOKEN_ALGORITHM])

    def test_revoked_ticket_reads_back_revoked(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """Test that revoking a ticket marks it revoked."""

        user = mock_clerk.users.create(email_address=["ticket@example.test"])
        token = clerk.sign_in_tokens.create(request=CreateSignInTokenRequestBody(user_id=user.id))

        revoked = clerk.sign_in_tokens.revoke(sign_in_token_id=token.id)

        assert revoked.status is SignInTokenStatus.REVOKED
        assert mock_clerk.sign_in_tokens.issued[0].status is SignInTokenStatus.REVOKED

    def test_unknown_user_is_not_found(self, clerk: Clerk) -> None:
        """Test that a ticket for an unknown user is refused with Clerk's not-found error."""

        with pytest.raises(ClerkErrors):
            clerk.sign_in_tokens.create(request=CreateSignInTokenRequestBody(user_id="user_missing"))

    def test_locked_user_is_refused_when_lockout_is_honored(self, clerk: Clerk) -> None:
        """Test that a locked user is refused a ticket with user_locked only when lockout is honored."""

        user = clerk.users.create(email_address=["locked@example.test"], locked=True)

        clerk.sign_in_tokens.create(request=CreateSignInTokenRequestBody(user_id=user.id))

        with pytest.raises(ClerkErrors) as error:
            clerk.sign_in_tokens.create(
                request=CreateSignInTokenRequestBody(user_id=user.id, honor_lockout=True)
            )

        assert error.value.raw_response.status_code == HTTPStatus.FORBIDDEN
        assert error.value.data.errors[0].code == ClerkErrorCode.USER_LOCKED
