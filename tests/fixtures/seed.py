import pytest
from clerk_backend_api import models

from pytest_clerk_mock import MockClerkClient
from tests.models.seed import ClerkSeed

SEED_EMAIL = "seed@example.test"
OTHER_SEED_EMAIL = "other-seed@example.test"
SEED_PASSWORD = "seed-password-1"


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
    reverification = mock_clerk.sessions.add_reverification(session.id)
    biometric_credential = mock_clerk.users.add_biometric_credential(user.id)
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
        reverification_id=reverification.id,
        biometric_credential_id=biometric_credential.id,
        email_address_id=user.email_addresses[0].id,
        actor_token_id=actor_token.id,
        sign_in_token_id=sign_in_token.id,
        invitation_id=invitation.id,
    )


@pytest.fixture
def users_for_ordering(mock_clerk: MockClerkClient) -> None:
    """Store users whose orderable fields each sort them differently, the last holding no optional values."""

    mock_clerk.users.add(
        "user_a",
        created_at="2020-01-01T00:00:00Z",
        first_name="Carol",
        last_name="Adams",
        username="bravo",
        email_address=["c@example.test"],
        phone_number=["+15550000002"],
    )

    mock_clerk.users.add(
        "user_b",
        created_at="2021-01-01T00:00:00Z",
        first_name="Alice",
        last_name="Clark",
        username="charlie",
        email_address=["b@example.test"],
        phone_number=["+15550000001"],
    )

    mock_clerk.users.add(
        "user_c",
        created_at="2022-01-01T00:00:00Z",
        first_name="Bob",
        last_name="Baker",
        username="alpha",
        email_address=["a@example.test"],
        phone_number=["+15550000003"],
    )

    mock_clerk.users.add("user_d", created_at="2023-01-01T00:00:00Z")
