import pytest
from clerk_backend_api import models
from pydantic import BaseModel

from pytest_clerk_mock import MockClerkClient

SEED_EMAIL = "seed@example.test"
OTHER_SEED_EMAIL = "other-seed@example.test"
SEED_PASSWORD = "seed-password-1"


class ClerkSeed(BaseModel):
    """Identifiers of the records a seeded mock Clerk holds."""

    user_id: str
    other_user_id: str
    organization_id: str
    session_id: str
    email_address_id: str
    actor_token_id: str
    sign_in_token_id: str
    invitation_id: str


@pytest.fixture
def clerk_seed(mock_clerk: MockClerkClient) -> ClerkSeed:
    """Seed the mock with a record of each kind the routes act on."""

    user = mock_clerk.users.create(email_address=[SEED_EMAIL], password=SEED_PASSWORD)
    other_user = mock_clerk.users.create(email_address=[OTHER_SEED_EMAIL])
    organization = mock_clerk.organizations.create(
        request=models.CreateOrganizationRequestBody(name="Seed", created_by=user.id)
    )

    mock_clerk.organization_memberships.create(
        organization_id=organization.id, user_id=user.id, role="org:admin"
    )

    session = mock_clerk.sessions.create(request=models.CreateSessionRequestBody(user_id=user.id))
    actor_token = mock_clerk.actor_tokens.create(
        request=models.CreateActorTokenRequestBody(
            user_id=user.id, actor=models.CreateActorTokenActor(sub="user_actor")
        )
    )

    sign_in_token = mock_clerk.sign_in_tokens.create(
        request=models.CreateSignInTokenRequestBody(user_id=user.id)
    )

    invitation = mock_clerk.invitations.create(
        request=models.CreateInvitationRequestBody(email_address="pending@example.test")
    )

    return ClerkSeed(
        user_id=user.id,
        other_user_id=other_user.id,
        organization_id=organization.id,
        session_id=session.id,
        email_address_id=user.email_addresses[0].id,
        actor_token_id=actor_token.id,
        sign_in_token_id=sign_in_token.id,
        invitation_id=invitation.id,
    )
