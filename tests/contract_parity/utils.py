import inspect
from collections.abc import Callable
from typing import Final

from clerk_backend_api import models
from clerk_backend_api.actortokens import ActorTokens
from clerk_backend_api.emailaddresses import EmailAddresses
from clerk_backend_api.invitations import Invitations
from clerk_backend_api.jwks_sdk import JwksSDK
from clerk_backend_api.organizationmemberships_sdk import OrganizationMembershipsSDK
from clerk_backend_api.organizations_sdk import OrganizationsSDK
from clerk_backend_api.sessions import Sessions
from clerk_backend_api.signintokens import SignInTokens
from clerk_backend_api.users import Users

from pytest_clerk_mock.models.organization import MockOrganization, MockOrganizationMembership
from pytest_clerk_mock.models.user import MockEmailAddress, MockUser
from pytest_clerk_mock.services.actor_tokens import MockActorTokensClient
from pytest_clerk_mock.services.email_addresses import MockEmailAddressesClient
from pytest_clerk_mock.services.invitations import MockInvitationsClient
from pytest_clerk_mock.services.jwks import MockJwksClient
from pytest_clerk_mock.services.organization_memberships import MockOrganizationMembershipsClient
from pytest_clerk_mock.services.organizations import MockOrganizationsClient
from pytest_clerk_mock.services.sessions import MockSessionsClient
from pytest_clerk_mock.services.sign_in_tokens import MockSignInTokensClient
from pytest_clerk_mock.services.users import MockUsersClient
from tests.fixtures.sdk import SDK_ASYNC_METHOD_SUFFIX

SELF_PARAMETER_NAME: Final[str] = "self"
SDK_REQUEST_OPTIONS: Final[frozenset[str]] = frozenset(
    {"retries", "server_url", "timeout_ms", "http_headers"}
)
LOW_LEVEL_SDK_METHODS: Final[frozenset[str]] = frozenset({"do_request", "do_request_async"})
SERVICE_CONTRACTS: Final[tuple[tuple[type[object], type[object], frozenset[str]], ...]] = (
    (
        Users,
        MockUsersClient,
        frozenset(
            {
                "add",
                "add_biometric_credential",
                "email_address_owner",
                "email_holder",
                "get_unlocked_user_or_error",
                "get_user_or_error",
                "matching_users",
                "reset",
                "set_email_addresses",
            }
        ),
    ),
    (
        OrganizationsSDK,
        MockOrganizationsClient,
        frozenset(
            {
                "add",
                "find",
                "find_membership",
                "get_or_error",
                "list_memberships",
                "remove_memberships",
                "reset",
                "store_membership",
            }
        ),
    ),
    (
        OrganizationMembershipsSDK,
        MockOrganizationMembershipsClient,
        frozenset(
            {
                "get",
                "get_stored_or_error",
                "move_user",
                "page",
                "present",
                "public_user_data_value",
            }
        ),
    ),
    (EmailAddresses, MockEmailAddressesClient, frozenset({"attach", "get_address_or_error"})),
    (ActorTokens, MockActorTokensClient, frozenset({"reset"})),
    (
        Sessions,
        MockSessionsClient,
        frozenset(
            {"add_reverification", "end_user_sessions", "get_or_error", "issue_token", "reset", "set_status"}
        ),
    ),
    (JwksSDK, MockJwksClient, frozenset()),
    (SignInTokens, MockSignInTokensClient, frozenset({"reset"})),
    (Invitations, MockInvitationsClient, frozenset({"invite", "reset"})),
)
EXPECTED_CLIENT_PROPERTIES: Final[dict[str, type[object]]] = {
    "users": MockUsersClient,
    "organizations": MockOrganizationsClient,
    "organization_memberships": MockOrganizationMembershipsClient,
    "email_addresses": MockEmailAddressesClient,
    "actor_tokens": MockActorTokensClient,
    "sessions": MockSessionsClient,
    "jwks": MockJwksClient,
    "sign_in_tokens": MockSignInTokensClient,
    "invitations": MockInvitationsClient,
}
EXPECTED_CLIENT_METHODS: Final[frozenset[str]] = frozenset(
    {
        "as_clerk_user",
        "as_user",
        "clear_faults",
        "configure_auth",
        "configure_auth_from_user",
        "fail",
        "fail_connection",
        "reset",
        "route",
        "sdk",
        "session_token",
    }
)
EXPORTED_MODEL_CONTRACTS: Final[tuple[tuple[type[object], type[object], frozenset[str]], ...]] = (
    (models.User, MockUser, frozenset()),
    (models.EmailAddress, MockEmailAddress, frozenset()),
    (models.Organization, MockOrganization, frozenset()),
    (models.OrganizationMembership, MockOrganizationMembership, frozenset({"organization_id", "user_id"})),
)


def discover_public_methods(owner: type[object]) -> dict[str, Callable[..., object]]:
    """Return the public callable attributes of a class, apart from the SDK's raw request sender."""

    return {
        name: member
        for name, member in inspect.getmembers(owner, predicate=callable)
        if not name.startswith("_") and name not in LOW_LEVEL_SDK_METHODS
    }


def discover_sdk_operations(owner: type[object]) -> dict[str, Callable[..., object]]:
    """Return an SDK service's synchronous operations."""

    return {
        name: member
        for name, member in discover_public_methods(owner).items()
        if not name.endswith(SDK_ASYNC_METHOD_SUFFIX)
    }


def domain_parameter_names(operation: Callable[..., object]) -> list[str]:
    """Return an operation's parameter names, apart from `self` and the SDK's request options."""

    return [
        name
        for name in inspect.signature(operation).parameters
        if name != SELF_PARAMETER_NAME and name not in SDK_REQUEST_OPTIONS
    ]


def build_model_field_report(
    real_model: type[object],
    mock_model: type[object],
) -> dict[str, set[str]]:
    """Return a field coverage report for a real Clerk model and mock model."""

    real_fields = set(real_model.model_fields)
    mock_fields = set(mock_model.model_fields)

    return {
        "missing_fields": real_fields - mock_fields,
        "extra_fields": mock_fields - real_fields,
    }


def assert_model_fields_cover_real_model(
    real_model: type[object],
    mock_model: type[object],
    *,
    allowed_extra_fields: frozenset[str],
) -> None:
    """Assert that a mock model covers the real Clerk model fields."""

    field_report = build_model_field_report(real_model, mock_model)

    assert field_report["missing_fields"] == set(), (
        f"{mock_model.__name__} is missing Clerk fields from {real_model.__name__}: "
        f"{sorted(field_report['missing_fields'])!r}"
    )
    assert field_report["extra_fields"] <= set(allowed_extra_fields), (
        f"{mock_model.__name__} has unexpected extra fields compared with {real_model.__name__}: "
        f"{sorted(field_report['extra_fields'])!r}"
    )
