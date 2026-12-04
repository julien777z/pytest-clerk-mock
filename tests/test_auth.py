from datetime import timedelta

import httpx
import jwt
import pytest
from clerk_backend_api import Clerk
from clerk_backend_api.models import ClerkErrors, GetUserListRequest
from clerk_backend_api.security import authenticate_request
from clerk_backend_api.security.types import (
    AuthenticateRequestOptions,
    AuthErrorReason,
    TokenVerificationErrorReason,
)
from cryptography.hazmat.primitives.asymmetric import rsa
from pytest_httpx import HTTPXMock

from pytest_clerk_mock import SESSION_TOKEN_AUTHORIZED_PARTY, AuthIdentity, MockClerkClient, MockClerkUser
from pytest_clerk_mock.models.auth import SessionTokenClaims
from pytest_clerk_mock.models.errors import ClerkErrorCode
from pytest_clerk_mock.tokens import SESSION_TOKEN_LIFETIME, session_signing_key, sign_session_token
from tests.conftest import FOREIGN_SIGNING_KEY, Authenticate


class TestSessionTokens:
    """Test that the mock's session tokens pass the real Clerk verifier."""

    def test_default_identity_is_signed_in(self, authenticate: Authenticate) -> None:
        """Test that the default identity's token verifies with its user and organization."""

        state = authenticate()

        assert state.is_signed_in is True
        assert state.payload["sub"] == "user_test_owner"
        assert state.payload["org_id"] == "org_test_123"
        assert state.payload["org_role"] == "admin"

    def test_token_carries_actor_and_organization_slug(
        self, mock_clerk: MockClerkClient, clerk: Clerk, authenticate: Authenticate
    ) -> None:
        """Test that an impersonated identity's token names the actor and the stored organization's slug."""

        organization = clerk.organizations.create(request={"name": "Acme", "slug": "acme"})

        mock_clerk.configure_auth("user_custom", organization.id, "org:member", actor="user_actor")

        state = authenticate()

        assert state.payload["act"] == {"sub": "user_actor"}
        assert state.payload["o"] == {"id": organization.id, "rol": "member", "slg": "acme"}
        assert state.payload["v"] == 2

    def test_token_without_organization_has_no_org_claim(
        self, mock_clerk: MockClerkClient, authenticate: Authenticate
    ) -> None:
        """Test that a user outside any organization gets no organization claim."""

        mock_clerk.configure_auth("user_custom")

        state = authenticate()

        assert state.is_signed_in is True
        assert "o" not in state.payload
        assert "act" not in state.payload

    @pytest.mark.parametrize(
        ("signing_key", "expires_in", "reason"),
        (
            (session_signing_key(), timedelta(minutes=-1), TokenVerificationErrorReason.TOKEN_EXPIRED),
            (
                FOREIGN_SIGNING_KEY,
                SESSION_TOKEN_LIFETIME,
                TokenVerificationErrorReason.TOKEN_INVALID_SIGNATURE,
            ),
        ),
        ids=("expired", "foreign_key"),
    )
    def test_invalid_token_is_signed_out(
        self,
        mock_clerk: MockClerkClient,
        signing_key: rsa.RSAPrivateKey,
        expires_in: timedelta,
        reason: TokenVerificationErrorReason,
    ) -> None:
        """Test that the real verifier refuses an expired or foreign-signed token."""

        claims = jwt.decode(
            mock_clerk.session_token(expires_in=expires_in), options={"verify_signature": False}
        )

        token = sign_session_token(SessionTokenClaims.model_validate(claims), signing_key)
        request = httpx.Request(
            "GET", SESSION_TOKEN_AUTHORIZED_PARTY, headers={"Authorization": f"Bearer {token}"}
        )

        state = authenticate_request(request, AuthenticateRequestOptions(jwt_key=mock_clerk.jwt_public_key))

        assert state.is_signed_in is False
        assert state.reason is reason

    def test_session_token_needs_a_user(self, mock_clerk: MockClerkClient) -> None:
        """Test that no token is issued while nobody is signed in."""

        mock_clerk.configure_auth(None)

        with pytest.raises(ValueError):
            mock_clerk.session_token()

    def test_jwks_route_verifies_tokens(self, mock_clerk: MockClerkClient, httpx_mock: HTTPXMock) -> None:
        """Test that the verifier fetching the JWKS through pytest-httpx accepts the mock's tokens."""

        mock_clerk.route(httpx_mock)

        request = httpx.Request(
            "GET",
            SESSION_TOKEN_AUTHORIZED_PARTY,
            headers={"Authorization": f"Bearer {mock_clerk.session_token()}"},
        )

        state = authenticate_request(request, AuthenticateRequestOptions(secret_key="sk_test_mock"))

        assert state.is_signed_in is True
        assert mock_clerk.requests[-1].url.path == "/v1/jwks"


class TestConfigureAuth:
    """Test that the configured identity decides who the tokens sign in."""

    def test_configure_auth_changes_identity(
        self, mock_clerk: MockClerkClient, authenticate: Authenticate
    ) -> None:
        """Test that configure_auth changes the signed-in user, organization and role."""

        mock_clerk.configure_auth("user_custom", "org_custom", "org:member")

        state = authenticate()

        assert state.payload["sub"] == "user_custom"
        assert state.payload["org_id"] == "org_custom"
        assert state.payload["org_role"] == "member"

    @pytest.mark.parametrize("user", (MockClerkUser.TEAM_MEMBER, MockClerkUser.UNAUTHENTICATED))
    def test_configure_auth_from_user(
        self, mock_clerk: MockClerkClient, authenticate: Authenticate, user: MockClerkUser
    ) -> None:
        """Test that a predefined user signs in as itself, or not at all when unauthenticated."""

        mock_clerk.configure_auth_from_user(user, "org_456")

        state = authenticate()

        assert state.is_signed_in is (user.value is not None)
        assert state.payload is None or state.payload["sub"] == user.value

    def test_as_user_restores_identity(self, mock_clerk: MockClerkClient, authenticate: Authenticate) -> None:
        """Test that as_user switches the identity and restores it afterwards, even on error."""

        with pytest.raises(ValueError):
            with mock_clerk.as_user("user_temp", "org_temp"):
                assert authenticate().payload["sub"] == "user_temp"

                raise ValueError("leave the block")

        assert authenticate().payload["sub"] == "user_test_owner"

    def test_as_clerk_user_signs_out(self, mock_clerk: MockClerkClient, authenticate: Authenticate) -> None:
        """Test that switching to the unauthenticated user sends no token."""

        with mock_clerk.as_clerk_user(MockClerkUser.UNAUTHENTICATED):
            state = authenticate()

        assert state.is_signed_in is False
        assert state.reason is AuthErrorReason.SESSION_TOKEN_MISSING


class TestOrganizationMemberships:
    """Tests for organization membership functionality."""

    def test_add_organization_membership(self, mock_clerk: MockClerkClient) -> None:
        """add_organization_membership creates a membership."""

        membership = mock_clerk.add_organization_membership(
            user_id="user_123",
            org_id="org_456",
            role="org:admin",
            org_name="Test Org",
        )

        assert membership.id.startswith("orgmem_")
        assert membership.role == "org:admin"
        assert membership.organization is not None
        assert membership.organization.id == "org_456"
        assert membership.organization.name == "Test Org"

    async def test_get_organization_memberships_async(self, mock_clerk: MockClerkClient) -> None:
        """get_organization_memberships_async returns configured memberships."""

        mock_clerk.add_organization_membership(
            user_id="user_123",
            org_id="org_456",
            role="org:admin",
        )
        mock_clerk.add_organization_membership(
            user_id="user_123",
            org_id="org_789",
            role="org:member",
        )

        memberships = await mock_clerk._get_organization_memberships_async("user_123")

        assert len(memberships.data) == 2
        assert memberships.data[0].organization.id == "org_456"
        assert memberships.data[1].organization.id == "org_789"

    async def test_get_organization_memberships_empty(self, mock_clerk: MockClerkClient) -> None:
        """get_organization_memberships_async returns empty for unknown user."""

        memberships = await mock_clerk._get_organization_memberships_async("user_unknown")

        assert len(memberships.data) == 0
        assert memberships.total_count == 0


class TestCreateMockClerkFixture:
    """Tests for fixtures built by create_mock_clerk_fixture."""

    def test_custom_defaults_configure_auth(self, custom_defaults_clerk: MockClerkClient) -> None:
        """A fixture built with custom defaults starts as the configured identity."""

        assert custom_defaults_clerk.identity == AuthIdentity(
            user_id="custom_user", org_id="custom_org", org_role="org:custom"
        )

    def test_no_default_user_is_unauthenticated(self, unauthenticated_clerk: MockClerkClient) -> None:
        """A fixture built without a default user starts unauthenticated."""

        assert unauthenticated_clerk.identity == AuthIdentity()


class TestMockClerkUserEnum:
    """Tests for MockClerkUser enum."""

    def test_team_owner_value(self) -> None:
        """TEAM_OWNER has expected value."""

        assert MockClerkUser.TEAM_OWNER.value == "user_test_owner"

    def test_team_member_value(self) -> None:
        """TEAM_MEMBER has expected value."""

        assert MockClerkUser.TEAM_MEMBER.value == "user_test_member"

    def test_guest_value(self) -> None:
        """GUEST has expected value."""

        assert MockClerkUser.GUEST.value == "user_test_guest"

    def test_unauthenticated_value(self) -> None:
        """UNAUTHENTICATED has None value."""

        assert MockClerkUser.UNAUTHENTICATED.value is None


class TestClerkErrorsOnDuplicateEmail:
    """Tests for ClerkErrors exception on duplicate email."""

    def test_duplicate_email_raises_clerk_errors(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """Duplicate email raises ClerkErrors by default."""

        clerk.users.create(email_address=["test@example.com"])

        with pytest.raises(ClerkErrors) as exc_info:
            clerk.users.create(email_address=["test@example.com"])

        errors = exc_info.value.data.errors
        assert len(errors) == 1
        assert errors[0].code == ClerkErrorCode.IDENTIFIER_EXISTS

    async def test_duplicate_email_raises_clerk_errors_async(
        self, mock_clerk: MockClerkClient, clerk: Clerk
    ) -> None:
        """Async create also raises ClerkErrors for duplicate email."""

        await clerk.users.create_async(email_address=["test@example.com"])

        with pytest.raises(ClerkErrors):
            await clerk.users.create_async(email_address=["test@example.com"])


class TestListAsyncResponse:
    """Tests for list_async response."""

    async def test_list_async_returns_list(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """list_async returns a list of users."""

        await clerk.users.create_async(email_address=["user1@example.com"])
        await clerk.users.create_async(email_address=["user2@example.com"])

        response = await clerk.users.list_async()

        assert isinstance(response, list)
        assert len(response) == 2
        assert response[0].email_addresses[0].email_address in [
            "user1@example.com",
            "user2@example.com",
        ]

    async def test_list_async_filter_by_email(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """list_async with email filter returns filtered list."""

        await clerk.users.create_async(email_address=["target@example.com"])
        await clerk.users.create_async(email_address=["other@example.com"])

        request = GetUserListRequest(email_address=["target@example.com"])
        response = await clerk.users.list_async(request=request)

        assert len(response) == 1
        assert response[0].email_addresses[0].email_address == "target@example.com"

    async def test_list_async_empty_response(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """list_async returns empty list for no results."""

        response = await clerk.users.list_async()

        assert response == []


class TestClientReset:
    """Tests for client reset functionality."""

    def test_reset_clears_auth_state(self, mock_clerk: MockClerkClient) -> None:
        """reset() clears authentication configuration."""

        mock_clerk.configure_auth("custom_user", "custom_org")
        mock_clerk.reset()

        assert mock_clerk.identity == AuthIdentity()

    def test_reset_clears_users(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """reset() clears all users."""

        clerk.users.create(email_address=["test@example.com"])
        mock_clerk.reset()

        users = clerk.users.list()

        assert len(users) == 0

    def test_reset_clears_memberships(self, mock_clerk: MockClerkClient) -> None:
        """reset() clears all organization memberships."""

        mock_clerk.add_organization_membership("user_123", "org_456")
        mock_clerk.reset()

        # Memberships are stored on client, not visible via users
        # This ensures the internal state is cleared
        assert mock_clerk._memberships == {}
