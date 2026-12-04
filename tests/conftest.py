from collections.abc import Callable

import httpx
import pytest
from clerk_backend_api import Clerk, models
from clerk_backend_api.security import authenticate_request
from clerk_backend_api.security.types import AuthenticateRequestOptions, RequestState
from cryptography.hazmat.primitives.asymmetric import rsa
from pydantic import BaseModel

from pytest_clerk_mock import SESSION_TOKEN_AUTHORIZED_PARTY, MockClerkClient, create_mock_clerk_fixture
from pytest_clerk_mock.models.transport import ClerkRoute

SEED_EMAIL = "seed@example.test"
OTHER_SEED_EMAIL = "other-seed@example.test"
SEED_PASSWORD = "seed-password-1"
FOREIGN_SIGNING_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)

Authenticate = Callable[[], RequestState]

custom_defaults_clerk = create_mock_clerk_fixture(
    default_user_id="custom_user",
    default_org_id="custom_org",
    default_org_role="org:custom",
)

unauthenticated_clerk = create_mock_clerk_fixture(default_user_id=None)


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

    def arguments_for(self, route: ClerkRoute) -> dict[str, object]:
        """Return SDK keyword arguments that call a route against the seeded records."""

        user = {"user_id": self.user_id}
        organization = {"organization_id": self.organization_id}
        membership = {**organization, **user}
        session = {"session_id": self.session_id}
        email_address = {"email_address_id": self.email_address_id}
        credit_adjustment = {"action": models.Action.INCREASE, "amount": 100, "idempotency_key": "adjustment"}
        logo = models.UploadOrganizationLogoFile(
            file_name="logo.png", content=b"logo", content_type="image/png"
        )

        image = models.File(file_name="image.png", content=b"image", content_type="image/png")
        arguments: dict[tuple[str, str], dict[str, object]] = {
            ("users", "list"): {},
            ("users", "create"): {"email_address": ["created@example.test"]},
            ("users", "count"): {},
            ("users", "get"): user,
            ("users", "update"): {**user, "first_name": "Updated"},
            ("users", "delete"): user,
            ("users", "ban"): user,
            ("users", "unban"): user,
            ("users", "bulk_ban"): {"user_ids": [self.user_id]},
            ("users", "bulk_unban"): {"user_ids": [self.user_id]},
            ("users", "lock"): user,
            ("users", "unlock"): user,
            ("users", "set_profile_image"): {**user, "file": image},
            ("users", "delete_profile_image"): user,
            ("users", "update_metadata"): {**user, "public_metadata": {"plan": "pro"}},
            ("users", "replace_metadata"): {**user, "public_metadata": {"plan": "pro"}},
            ("users", "get_billing_subscription"): user,
            ("users", "get_billing_credit_balance"): user,
            ("users", "adjust_billing_credit_balance"): {**user, **credit_adjustment},
            ("users", "get_o_auth_access_token"): {**user, "provider": "oauth_google"},
            ("users", "get_organization_memberships"): user,
            ("users", "get_organization_invitations"): user,
            ("users", "remove_password"): user,
            ("users", "verify_password"): {**user, "password": SEED_PASSWORD},
            ("users", "verify_totp"): {**user, "code": "123456"},
            ("users", "disable_mfa"): user,
            ("users", "delete_backup_codes"): user,
            ("users", "delete_passkey"): {**user, "passkey_identification_id": "passkey_seed"},
            ("users", "list_trusted_devices"): user,
            ("users", "revoke_trusted_device"): {**user, "trusted_device_id": "device_seed"},
            ("users", "delete_web3_wallet"): {**user, "web3_wallet_identification_id": "wallet_seed"},
            ("users", "delete_totp"): user,
            ("users", "delete_external_account"): {**user, "external_account_id": "account_seed"},
            ("users", "set_password_compromised"): user,
            ("users", "unset_password_compromised"): user,
            ("users", "get_instance_organization_memberships"): {},
            ("organizations", "list"): {},
            ("organizations", "create"): {"request": models.CreateOrganizationRequestBody(name="Created")},
            ("organizations", "get"): organization,
            ("organizations", "update"): {**organization, "name": "Renamed"},
            ("organizations", "delete"): organization,
            ("organizations", "merge_metadata"): {**organization, "public_metadata": {"tier": "gold"}},
            ("organizations", "replace_metadata"): {**organization, "public_metadata": {"tier": "gold"}},
            ("organizations", "upload_logo"): {**organization, "file": logo},
            ("organizations", "delete_logo"): organization,
            ("organizations", "get_billing_subscription"): organization,
            ("organizations", "get_billing_credit_balance"): organization,
            ("organizations", "adjust_billing_credit_balance"): {**organization, **credit_adjustment},
            ("organization_memberships", "create"): {
                **organization,
                "user_id": self.other_user_id,
                "role": "org:member",
            },
            ("organization_memberships", "list"): organization,
            ("organization_memberships", "update"): {**membership, "role": "org:member"},
            ("organization_memberships", "delete"): membership,
            ("organization_memberships", "update_metadata"): {
                **membership,
                "public_metadata": {"team": "core"},
            },
            ("email_addresses", "create"): {
                "request": models.CreateEmailAddressRequestBody(
                    user_id=self.user_id, email_address="second@example.test"
                )
            },
            ("email_addresses", "get"): email_address,
            ("email_addresses", "delete"): email_address,
            ("email_addresses", "update"): {**email_address, "verified": True},
            ("email_addresses", "prepare_verification"): email_address,
            ("email_addresses", "attempt_verification"): {
                **email_address,
                "verification_id": "verification_seed",
                "code": "123456",
            },
            ("email_addresses", "replace_for_user"): {**user, "email_address": "replaced@example.test"},
            ("actor_tokens", "create"): {
                "request": models.CreateActorTokenRequestBody(
                    user_id=self.user_id, actor=models.CreateActorTokenActor(sub="user_actor")
                )
            },
            ("actor_tokens", "revoke"): {"actor_token_id": self.actor_token_id},
            ("sessions", "list"): user,
            ("sessions", "create"): {"request": user},
            ("sessions", "get"): session,
            ("sessions", "refresh"): {
                **session,
                "expired_token": "expired",
                "refresh_token": "refresh",
                "request_origin": "https://app.example.test",
            },
            ("sessions", "revoke"): session,
            ("sessions", "create_token"): session,
            ("sessions", "create_token_from_template"): {**session, "template_name": "template"},
            ("jwks", "get_jwks"): {},
            ("sign_in_tokens", "create"): {"request": user},
            ("sign_in_tokens", "revoke"): {"sign_in_token_id": self.sign_in_token_id},
            ("invitations", "create"): {
                "request": models.CreateInvitationRequestBody(email_address="invited@example.test")
            },
            ("invitations", "bulk_create"): {
                "request": [models.RequestBody(email_address="bulk@example.test")]
            },
            ("invitations", "list"): {"status": models.ListInvitationsQueryParamStatus.PENDING},
            ("invitations", "revoke"): {"invitation_id": self.invitation_id},
        }

        return arguments[(route.service, route.operation)]


@pytest.fixture
def clerk_seed(mock_clerk: MockClerkClient) -> ClerkSeed:
    """Seed the mock with a user in an organization, a session and an actor token."""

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


@pytest.fixture
def authenticate(mock_clerk: MockClerkClient) -> Authenticate:
    """Return a check that runs Clerk's verifier on a request signed by the mock's auth."""

    def _authenticate() -> RequestState:
        """Verify a request carrying the active identity's session token."""

        request = next(mock_clerk.auth.auth_flow(httpx.Request("GET", SESSION_TOKEN_AUTHORIZED_PARTY)))
        options = AuthenticateRequestOptions(
            jwt_key=mock_clerk.jwt_public_key,
            authorized_parties=[SESSION_TOKEN_AUTHORIZED_PARTY],
        )

        return authenticate_request(request, options)

    return _authenticate


@pytest.fixture
def clerk(mock_clerk: MockClerkClient) -> Clerk:
    """Provide a real Clerk SDK served by the mock's transport."""

    return mock_clerk.sdk()
