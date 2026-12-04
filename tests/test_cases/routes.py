from datetime import UTC, datetime, timedelta
from typing import Final

import pytest
from _pytest.mark import ParameterSet
from clerk_backend_api import models

from pytest_clerk_mock.models.transport import ClerkRoute
from pytest_clerk_mock.transport import CLERK_ROUTES, SDK_SERVICES
from tests.fixtures.seed import SEED_PASSWORD
from tests.models.seed import ClerkSeed

SDK_ASYNC_METHOD_SUFFIX: Final[str] = "_async"
SDK_DEPRECATION_FILTER: Final[str] = "ignore:.*DEPRECATED.*:DeprecationWarning"
SESSION_EXTENSION: Final[timedelta] = timedelta(days=30)


def build_route_case(route: ClerkRoute) -> ParameterSet:
    """Return a route's test case, tolerating the warning of an operation the SDK deprecates."""

    deprecated = hasattr(getattr(SDK_SERVICES[route.service], route.operation), "__deprecated__")

    return pytest.param(
        route,
        id=f"{route.service}.{route.operation}",
        marks=pytest.mark.filterwarnings(SDK_DEPRECATION_FILTER) if deprecated else (),
    )


ROUTE_CASES: Final[tuple[ParameterSet, ...]] = tuple(build_route_case(route) for route in CLERK_ROUTES)


def route_arguments(seed: ClerkSeed, route: ClerkRoute) -> dict[str, object]:
    """Return SDK keyword arguments that call a route against the seeded records."""

    user = {"user_id": seed.user_id}
    organization = {"organization_id": seed.organization_id}
    membership = {**organization, **user}
    session = {"session_id": seed.session_id}
    biometric_credential_id = seed.biometric_credential_id
    email_address = {"email_address_id": seed.email_address_id}
    credit_adjustment = {"action": models.Action.INCREASE, "amount": 100, "idempotency_key": "adjustment"}
    logo = models.UploadOrganizationLogoFile(file_name="logo.png", content=b"logo", content_type="image/png")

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
        ("users", "bulk_ban"): {"user_ids": [seed.user_id]},
        ("users", "bulk_unban"): {"user_ids": [seed.user_id]},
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
        ("users", "revoke_trusted_device"): {**user, "trusted_device_id": biometric_credential_id},
        ("users", "list_biometric_credentials"): user,
        ("users", "revoke_biometric_credential"): {
            **user,
            "biometric_credential_id": biometric_credential_id,
        },
        ("users", "merge"): {**user, "from_user_id": seed.other_user_id},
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
            "user_id": seed.other_user_id,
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
                user_id=seed.user_id, email_address="second@example.test"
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
                user_id=seed.user_id, actor=models.CreateActorTokenActor(sub="user_actor")
            )
        },
        ("actor_tokens", "revoke"): {"actor_token_id": seed.actor_token_id},
        ("sessions", "list"): user,
        ("sessions", "create"): {"request": models.CreateSessionRequestBody(user_id=seed.user_id)},
        ("sessions", "get"): session,
        ("sessions", "refresh"): {
            **session,
            "expired_token": "expired",
            "refresh_token": "refresh",
            "request_origin": "https://app.example.test",
        },
        ("sessions", "revoke"): session,
        ("sessions", "update"): {**session, "expire_at": datetime.now(UTC) + SESSION_EXTENSION},
        ("sessions", "get_reverification"): {**session, "reverification_id": seed.reverification_id},
        ("sessions", "create_token"): session,
        ("sessions", "create_token_from_template"): {**session, "template_name": "template"},
        ("jwks", "get_jwks"): {},
        ("sign_in_tokens", "create"): {"request": models.CreateSignInTokenRequestBody(user_id=seed.user_id)},
        ("sign_in_tokens", "revoke"): {"sign_in_token_id": seed.sign_in_token_id},
        ("invitations", "create"): {
            "request": models.CreateInvitationRequestBody(email_address="invited@example.test")
        },
        ("invitations", "bulk_create"): {"request": [models.RequestBody(email_address="bulk@example.test")]},
        ("invitations", "list"): {"status": models.ListInvitationsQueryParamStatus.PENDING},
        ("invitations", "revoke"): {"invitation_id": seed.invitation_id},
        ("invitations", "delete"): {"invitation_id": seed.invitation_id},
    }

    return arguments[(route.service, route.operation)]
