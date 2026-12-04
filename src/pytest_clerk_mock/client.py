from __future__ import annotations

from collections.abc import Generator, Sequence
from contextlib import contextmanager
from datetime import timedelta
from http import HTTPStatus
from typing import TYPE_CHECKING, Final

import httpx
from clerk_backend_api import Clerk, models
from clerk_backend_api.types import UNSET
from clerk_backend_api.types.basemodel import Unset
from clerk_backend_api.utils import RetryConfig

from pytest_clerk_mock.models.auth import DEFAULT_ORG_ROLE, AuthIdentity, MockClerkUser
from pytest_clerk_mock.models.organization import (
    MockOrganization,
    MockOrganizationMembership,
    MockOrganizationMembershipsResponse,
)
from pytest_clerk_mock.models.transport import ClerkFault
from pytest_clerk_mock.services.actor_tokens import MockActorTokensClient
from pytest_clerk_mock.services.email_addresses import MockEmailAddressesClient
from pytest_clerk_mock.services.invitations import MockInvitationsClient
from pytest_clerk_mock.services.jwks import MockJwksClient
from pytest_clerk_mock.services.organization_memberships import (
    MockOrganizationMembershipsClient,
)
from pytest_clerk_mock.services.organizations import MockOrganizationsClient
from pytest_clerk_mock.services.sessions import MockSessionsClient
from pytest_clerk_mock.services.sign_in_tokens import MockSignInTokensClient
from pytest_clerk_mock.services.users import MockUsersClient
from pytest_clerk_mock.tokens import (
    SESSION_TOKEN_LIFETIME,
    SessionTokenAuth,
    build_session_token_claims,
    session_public_key_pem,
    session_signing_key,
    sign_session_token,
)
from pytest_clerk_mock.transport import CLERK_API_HOST_PATTERN, ClerkMockTransport, compile_clerk_path
from pytest_clerk_mock.utils import generate_clerk_id

if TYPE_CHECKING:
    from pytest_httpx import HTTPXMock

NO_SIGNED_IN_USER_MESSAGE: Final[str] = "A session token needs a user; none is signed in."


class MockClerkClient:
    """Mock implementation of Clerk's SDK client."""

    def __init__(
        self,
        default_user_id: str | None = "user_test_owner",
        default_org_id: str | None = "org_test_123",
        default_org_role: str = DEFAULT_ORG_ROLE,
    ) -> None:
        self._users = MockUsersClient()
        self._organizations = MockOrganizationsClient()
        self._organization_memberships = MockOrganizationMembershipsClient(self._organizations, self._users)
        self._email_addresses = MockEmailAddressesClient(self._users)
        self._actor_tokens = MockActorTokensClient(self._users)
        self._sessions = MockSessionsClient(self._users)
        self._jwks = MockJwksClient()
        self._sign_in_tokens = MockSignInTokensClient(self._users)
        self._invitations = MockInvitationsClient()
        self._memberships: dict[str, list[MockOrganizationMembership]] = {}
        self.identity = AuthIdentity(
            user_id=default_user_id,
            org_id=None if default_user_id is None else default_org_id,
            org_role=default_org_role,
        )

        self.requests: list[httpx.Request] = []
        self.faults: list[ClerkFault] = []
        self.retry_waits: list[float] = []
        self.transport = ClerkMockTransport(self)
        self.auth = SessionTokenAuth(self)

    @property
    def users(self) -> MockUsersClient:
        """Access the Users API."""

        return self._users

    @property
    def organizations(self) -> MockOrganizationsClient:
        """Access the Organizations API."""

        return self._organizations

    @property
    def organization_memberships(self) -> MockOrganizationMembershipsClient:
        """Access the OrganizationMemberships API."""

        return self._organization_memberships

    @property
    def email_addresses(self) -> MockEmailAddressesClient:
        """Access the EmailAddresses API."""

        return self._email_addresses

    @property
    def actor_tokens(self) -> MockActorTokensClient:
        """Access the ActorTokens API."""

        return self._actor_tokens

    @property
    def sessions(self) -> MockSessionsClient:
        """Access the Sessions API."""

        return self._sessions

    @property
    def jwks(self) -> MockJwksClient:
        """Access the JWKS API."""

        return self._jwks

    @property
    def sign_in_tokens(self) -> MockSignInTokensClient:
        """Access the SignInTokens API."""

        return self._sign_in_tokens

    @property
    def invitations(self) -> MockInvitationsClient:
        """Access the Invitations API."""

        return self._invitations

    @property
    def jwt_public_key(self) -> str:
        """Return the PEM public key that verifies the mock's session tokens."""

        return session_public_key_pem()

    def reset(self) -> None:
        """Reset all mock services."""

        self._users.reset()
        self._actor_tokens.reset()
        self._sessions.reset()
        self._organizations.reset()
        self._organization_memberships.reset()
        self._sign_in_tokens.reset()
        self._invitations.reset()
        self.identity = AuthIdentity()
        self._memberships.clear()
        self.requests.clear()
        self.faults.clear()
        self.retry_waits.clear()

    def sdk(self, retry_config: RetryConfig | None = None) -> Clerk:
        """Return a real Clerk SDK whose HTTP clients send every request to the transport."""

        return Clerk(
            client=httpx.Client(transport=self.transport),
            async_client=httpx.AsyncClient(transport=self.transport),
            retry_config=retry_config,
        )

    def route(self, httpx_mock: HTTPXMock) -> None:
        """Serve Clerk API requests that pytest-httpx intercepts from the transport."""

        httpx_mock.add_callback(
            self.transport.handle_request,
            url=CLERK_API_HOST_PATTERN,
            is_optional=True,
            is_reusable=True,
        )

    def fail(
        self,
        method: str,
        path: str,
        status: HTTPStatus,
        errors: Sequence[models.ClerkError],
        headers: dict[str, str] | None = None,
        times: int | None = None,
    ) -> None:
        """Answer matching requests with a Clerk error body, until cleared or for `times` requests."""

        self.faults.append(
            ClerkFault(
                method=method,
                pattern=compile_clerk_path(path),
                status=status,
                errors=list(errors),
                headers=headers or {},
                remaining=times,
            )
        )

    def fail_connection(
        self,
        method: str,
        path: str,
        exception: type[httpx.TransportError] = httpx.ConnectError,
        times: int | None = None,
    ) -> None:
        """Raise an httpx transport error for matching requests, until cleared or for `times` requests."""

        self.faults.append(
            ClerkFault(
                method=method,
                pattern=compile_clerk_path(path),
                exception=exception,
                remaining=times,
            )
        )

    def clear_faults(self) -> None:
        """Serve every request from the mock services again."""

        self.faults.clear()

    def session_token(
        self,
        user_id: str | Unset = UNSET,
        org_id: str | None | Unset = UNSET,
        org_role: str | Unset = UNSET,
        actor: str | None | Unset = UNSET,
        session_id: str | None = None,
        expires_in: timedelta = SESSION_TOKEN_LIFETIME,
    ) -> str:
        """Return an RS256 Clerk session token, for the active identity unless told otherwise."""

        resolved_user_id = self.identity.user_id if isinstance(user_id, Unset) else user_id

        if resolved_user_id is None:
            raise ValueError(NO_SIGNED_IN_USER_MESSAGE)

        resolved_org_id = self.identity.org_id if isinstance(org_id, Unset) else org_id
        organization = (
            None if resolved_org_id is None else self._organizations._organizations.get(resolved_org_id)
        )

        claims = build_session_token_claims(
            user_id=resolved_user_id,
            session_id=session_id or generate_clerk_id("sess"),
            org_id=resolved_org_id,
            org_role=self.identity.org_role if isinstance(org_role, Unset) else org_role,
            org_slug=None if organization is None else organization.slug,
            actor=self.identity.actor if isinstance(actor, Unset) else actor,
            expires_in=expires_in,
        )

        return sign_session_token(claims, session_signing_key())

    def configure_auth(
        self,
        user_id: str | None,
        org_id: str | None = None,
        org_role: str = DEFAULT_ORG_ROLE,
        actor: str | None = None,
    ) -> None:
        """Configure the active authentication state."""

        self.identity = AuthIdentity(user_id=user_id, org_id=org_id, org_role=org_role, actor=actor)

    def configure_auth_from_user(
        self,
        user: MockClerkUser,
        org_id: str | None = None,
        org_role: str = DEFAULT_ORG_ROLE,
        actor: str | None = None,
    ) -> None:
        """Configure authentication state from a predefined mock user."""

        self.configure_auth(user.value, org_id, org_role, actor)

    @contextmanager
    def as_user(
        self,
        user_id: str | None,
        org_id: str | None = None,
        org_role: str = DEFAULT_ORG_ROLE,
        actor: str | None = None,
    ) -> Generator[None, None, None]:
        """Temporarily switch authentication state to another user."""

        previous = self.identity
        self.configure_auth(user_id, org_id, org_role, actor)

        try:
            yield
        finally:
            self.identity = previous

    @contextmanager
    def as_clerk_user(
        self,
        user: MockClerkUser,
        org_id: str | None = None,
        org_role: str = DEFAULT_ORG_ROLE,
        actor: str | None = None,
    ) -> Generator[None, None, None]:
        """Temporarily switch authentication state to a predefined mock user."""

        with self.as_user(user.value, org_id, org_role, actor):
            yield

    def add_organization_membership(
        self,
        user_id: str,
        org_id: str,
        role: str = "org:member",
        org_name: str = "",
    ) -> MockOrganizationMembership:
        """Add an organization membership for a user."""

        membership = MockOrganizationMembership(
            id=generate_clerk_id("orgmem"),
            role=role,
            organization=MockOrganization(id=org_id, name=org_name),
        )

        if user_id not in self._memberships:
            self._memberships[user_id] = []

        self._memberships[user_id].append(membership)

        return membership

    async def _get_organization_memberships_async(
        self,
        user_id: str,
    ) -> MockOrganizationMembershipsResponse:
        """Get organization memberships for a user (internal async method)."""

        memberships = self._memberships.get(user_id, [])

        return MockOrganizationMembershipsResponse(
            data=memberships,
            total_count=len(memberships),
        )
