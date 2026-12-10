from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from http import HTTPStatus
from typing import Any, Final, Iterable, List, Mapping

from clerk_backend_api import models
from clerk_backend_api.models import ClerkErrors
from clerk_backend_api.models.verifytotpop import CodeType
from clerk_backend_api.types import UNSET, OptionalNullable

from pytest_clerk_mock.models.errors import ClerkErrorCode
from pytest_clerk_mock.models.user import (
    MockEmailAddress,
    MockPhoneNumber,
    MockUser,
)
from pytest_clerk_mock.services.organization_memberships import MockOrganizationMembershipsClient
from pytest_clerk_mock.services.organizations import MockOrganizationsClient
from pytest_clerk_mock.services.sessions import MockSessionsClient
from pytest_clerk_mock.utils import (
    ASCENDING_PREFIX,
    DESCENDING_PREFIX,
    build_commerce_credit_balance_response,
    build_commerce_credit_ledger_response,
    build_commerce_subscription,
    clerk_milliseconds,
    create_clerk_error,
    create_clerk_not_found_error,
    generate_clerk_id,
    get_request_value,
    merge_clerk_metadata,
    resolve_optional_nullable,
    resolve_rfc3339_epoch_ms,
)

EMAIL_EXISTS_MESSAGE: Final[str] = "That email address is taken. Please try another."
EMAIL_EXISTS_RESPONSE_TEXT: Final[str] = "That email address is taken."
USER_ID_EXISTS_MESSAGE: Final[str] = "The mock already holds a user with ID {user_id}."
USER_LOCKED_MESSAGE: Final[str] = "This account is locked."
USER_MERGE_NOT_ALLOWED_MESSAGE: Final[str] = "These users cannot be merged."
RESET_CLIENT_TRUST_MESSAGE: Final[str] = (
    "reset_client_trust needs a password and sign_out_of_other_sessions set to true."
)

BIOMETRIC_CREDENTIAL_APP_IDENTIFIER: Final[str] = "app.clerk.mock"
DEFAULT_CURRENCY: Final[str] = "usd"
DEFAULT_GET_USER_LIST_REQUEST: Final[models.GetUserListRequest] = models.GetUserListRequest()
DEFAULT_GET_USERS_COUNT_REQUEST: Final[models.GetUsersCountRequest] = models.GetUsersCountRequest()
DEFAULT_USER_ORDER_BY: Final[str] = "-created_at"


class UserOrderField(StrEnum):
    """User fields Clerk's user list orders by."""

    CREATED_AT = "created_at"
    UPDATED_AT = "updated_at"
    EMAIL_ADDRESS = "email_address"
    WEB3_WALLET = "web3wallet"
    FIRST_NAME = "first_name"
    LAST_NAME = "last_name"
    PHONE_NUMBER = "phone_number"
    USERNAME = "username"
    LAST_ACTIVE_AT = "last_active_at"
    LAST_SIGN_IN_AT = "last_sign_in_at"


UserListRequest = (
    models.GetUserListRequest
    | models.GetUserListRequestTypedDict
    | models.GetUsersCountRequest
    | models.GetUsersCountRequestTypedDict
)


def user_order_value(user: MockUser, field: UserOrderField) -> int | str | None:
    """Return the value a user list ordering compares for one user."""

    match field:
        case UserOrderField.EMAIL_ADDRESS:
            return next(
                (
                    email.email_address
                    for email in user.email_addresses
                    if email.id == user.primary_email_address_id
                ),
                None,
            )
        case UserOrderField.PHONE_NUMBER:
            return next(
                (
                    phone.phone_number
                    for phone in user.phone_numbers
                    if phone.id == user.primary_phone_number_id
                ),
                None,
            )
        case UserOrderField.WEB3_WALLET:
            return next(
                (
                    wallet.get("web3_wallet")
                    for wallet in user.web3_wallets
                    if wallet.get("id") == user.primary_web3_wallet_id
                ),
                None,
            )
        case _:
            return getattr(user, field.value)


def order_users(users: list[MockUser], order_by: str | None) -> None:
    """Sort users in place by a Clerk `order_by` value, placing users without a value last ascending."""

    resolved_order_by = order_by or DEFAULT_USER_ORDER_BY
    field_name = resolved_order_by.removeprefix(DESCENDING_PREFIX).removeprefix(ASCENDING_PREFIX)

    field = next((field for field in UserOrderField if field.value == field_name), None)

    if field is None:
        return

    values = {user.id: user_order_value(user, field) for user in users}

    users.sort(
        key=lambda user: (values[user.id] is None, values[user.id]),
        reverse=resolved_order_by.startswith(DESCENDING_PREFIX),
    )


def create_email_exists_error() -> ClerkErrors:
    """Create the ClerkErrors exception Clerk returns for an email address another user holds."""

    return create_clerk_error(
        status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
        response_text=EMAIL_EXISTS_RESPONSE_TEXT,
        code=ClerkErrorCode.IDENTIFIER_EXISTS,
        message=EMAIL_EXISTS_MESSAGE,
    )


def create_user_locked_error() -> ClerkErrors:
    """Create the user_locked ClerkErrors exception for a locked user when lockout is honored."""

    return create_clerk_error(
        status_code=HTTPStatus.FORBIDDEN,
        response_text=USER_LOCKED_MESSAGE,
        code=ClerkErrorCode.USER_LOCKED,
        message=USER_LOCKED_MESSAGE,
    )


def _build_oauth_access_token(*, user_id: str, provider: str) -> models.OAuthAccessToken:
    """Build a minimal OAuthAccessToken payload."""

    return models.OAuthAccessToken.model_validate(
        {
            "object": "oauth_access_token",
            "external_account_id": generate_clerk_id("eacct"),
            "provider_user_id": user_id,
            "token": f"token_{generate_clerk_id()}",
            "expires_at": None,
            "provider": provider,
            "public_metadata": {},
            "label": None,
        }
    )


def _build_empty_organization_invitations() -> models.OrganizationInvitationsWithPublicOrganizationData:
    """Build an empty organization invitations response."""

    return models.OrganizationInvitationsWithPublicOrganizationData(
        data=[],
        total_count=0,
    )


class MockUsersClient:
    """Mock implementation of Clerk's Users API."""

    def __init__(self, organizations: MockOrganizationsClient) -> None:
        self._users: dict[str, MockUser] = {}
        self._emails: dict[str, str] = {}
        self._biometric_credentials: dict[str, dict[str, models.BiometricCredential]] = {}
        self._organizations = organizations
        self.organization_memberships = MockOrganizationMembershipsClient(organizations, self)
        self.sessions = MockSessionsClient(self, organizations, self.organization_memberships)

    def reset(self) -> None:
        """Clear all stored users and email mappings."""

        self._users.clear()
        self._emails.clear()
        self._biometric_credentials.clear()

    def get_user_or_error(self, user_id: str) -> MockUser:
        """Return a stored user or raise the Clerk not-found error."""

        if user_id not in self._users:
            raise create_clerk_not_found_error(resource="User", identifier=user_id)

        return self._users[user_id]

    def get_unlocked_user_or_error(self, user_id: str, *, honor_lockout: bool) -> MockUser:
        """Return a stored user, refusing a locked one when the request honors lockout."""

        user = self.get_user_or_error(user_id)

        if honor_lockout and user.locked:
            raise create_user_locked_error()

        return user

    def email_address_owner(self, email_address_id: str) -> MockUser:
        """Return the user holding an email address, or raise the Clerk not-found error."""

        owner = next(
            (
                user
                for user in self._users.values()
                if any(email.id == email_address_id for email in user.email_addresses)
            ),
            None,
        )

        if owner is None:
            raise create_clerk_not_found_error(resource="Email address", identifier=email_address_id)

        return owner

    def email_holder(self, email: str) -> str | None:
        """Return the ID of the user holding an email address."""

        return self._emails.get(email.lower())

    def set_email_addresses(
        self,
        user_id: str,
        email_addresses: list[MockEmailAddress],
        primary_email_address_id: str | None,
    ) -> MockUser:
        """Replace a user's email addresses and primary email address."""

        previous = self.get_user_or_error(user_id).email_addresses

        for email in previous:
            self._emails.pop(email.email_address.lower(), None)

        for email in email_addresses:
            self._emails[email.email_address.lower()] = user_id

        return self._update_user(
            user_id,
            email_addresses=email_addresses,
            primary_email_address_id=primary_email_address_id,
        )

    def _update_user(self, user_id: str, **updates: Any) -> MockUser:
        """Persist a partial user update and return the updated user."""

        user = self.get_user_or_error(user_id)
        updated_user = user.model_copy(update=updates)
        self._users[user_id] = updated_user

        return updated_user

    def _delete_identifiable_items(
        self,
        *,
        user_id: str,
        field_name: str,
        identifier: str,
    ) -> models.DeletedObject:
        """Delete an identifiable item from a user-owned list field."""

        user = self.get_user_or_error(user_id)
        items = getattr(user, field_name)
        filtered_items = [
            item
            for item in items
            if item.get("id") != identifier
            and item.get("external_account_id") != identifier
            and item.get("passkey_identification_id") != identifier
            and item.get("web3_wallet_identification_id") != identifier
        ]

        self._update_user(user_id, **{field_name: filtered_items})

        return models.DeletedObject(object=field_name, deleted=True, id=identifier)

    def add(
        self,
        user_id: str,
        *,
        external_id: OptionalNullable[str] = UNSET,
        first_name: OptionalNullable[str] = UNSET,
        last_name: OptionalNullable[str] = UNSET,
        locale: OptionalNullable[str] = UNSET,
        timezone: OptionalNullable[str] = UNSET,
        email_address: Iterable[str] | None = None,
        email_address_identification_status: Iterable[models.EmailAddressIdentificationStatus] | None = None,
        phone_number: Iterable[str] | None = None,
        phone_number_identification_status: Iterable[models.PhoneNumberIdentificationStatus] | None = None,
        web3_wallet: Iterable[str] | None = None,
        username: OptionalNullable[str] = UNSET,
        password: OptionalNullable[str] = UNSET,
        password_digest: OptionalNullable[str] = UNSET,
        password_hasher: str | None = None,
        skip_password_checks: OptionalNullable[bool] = UNSET,
        skip_password_requirement: OptionalNullable[bool] = UNSET,
        skip_restriction_checks: OptionalNullable[bool] = UNSET,
        totp_secret: OptionalNullable[str] = UNSET,
        backup_codes: Iterable[str] | None = None,
        public_metadata: Mapping[str, Any] | None = None,
        private_metadata: Mapping[str, Any] | None = None,
        unsafe_metadata: Mapping[str, Any] | None = None,
        delete_self_enabled: OptionalNullable[bool] = UNSET,
        legal_accepted_at: OptionalNullable[str] = UNSET,
        skip_legal_checks: OptionalNullable[bool] = UNSET,
        skip_user_requirement: OptionalNullable[bool] = UNSET,
        create_organization_enabled: OptionalNullable[bool] = UNSET,
        create_organizations_limit: OptionalNullable[int] = UNSET,
        created_at: OptionalNullable[str] = UNSET,
        bypass_client_trust: OptionalNullable[bool] = UNSET,
        banned: OptionalNullable[bool] = UNSET,
        locked: OptionalNullable[bool] = UNSET,
    ) -> models.User:
        """Store a user under a chosen ID."""

        _ = (
            email_address_identification_status,
            phone_number_identification_status,
            web3_wallet,
            password_digest,
            password_hasher,
            skip_password_checks,
            skip_password_requirement,
            skip_restriction_checks,
            totp_secret,
            backup_codes,
            skip_legal_checks,
            skip_user_requirement,
        )

        email_addresses = list(email_address or [])
        phone_numbers = list(phone_number or [])

        if user_id in self._users:
            raise ValueError(USER_ID_EXISTS_MESSAGE.format(user_id=user_id))

        if any(email.lower() in self._emails for email in email_addresses):
            raise create_email_exists_error()

        email_objects = [
            MockEmailAddress.create(email, generate_clerk_id("idn")) for email in email_addresses
        ]

        phone_objects = [MockPhoneNumber.create(phone, generate_clerk_id("idn")) for phone in phone_numbers]
        resolved_delete_self_enabled = resolve_optional_nullable(delete_self_enabled)
        resolved_create_organization_enabled = resolve_optional_nullable(create_organization_enabled)
        resolved_created_at = resolve_rfc3339_epoch_ms(created_at, field="created_at")
        stored_at = clerk_milliseconds(datetime.now())

        user = MockUser(
            id=user_id,
            external_id=resolve_optional_nullable(external_id),
            primary_email_address_id=email_objects[0].id if email_objects else None,
            primary_phone_number_id=phone_objects[0].id if phone_objects else None,
            username=resolve_optional_nullable(username),
            first_name=resolve_optional_nullable(first_name),
            last_name=resolve_optional_nullable(last_name),
            locale=resolve_optional_nullable(locale),
            timezone=resolve_optional_nullable(timezone),
            email_addresses=email_objects,
            phone_numbers=phone_objects,
            password_enabled=resolve_optional_nullable(password) is not None,
            public_metadata=public_metadata or {},
            private_metadata=private_metadata or {},
            unsafe_metadata=unsafe_metadata or {},
            delete_self_enabled=(
                True if resolved_delete_self_enabled is None else resolved_delete_self_enabled
            ),
            create_organization_enabled=(
                True if resolved_create_organization_enabled is None else resolved_create_organization_enabled
            ),
            create_organizations_limit=resolve_optional_nullable(create_organizations_limit),
            legal_accepted_at=resolve_rfc3339_epoch_ms(legal_accepted_at, field="legal_accepted_at"),
            bypass_client_trust=resolve_optional_nullable(bypass_client_trust) or False,
            banned=resolve_optional_nullable(banned) or False,
            locked=resolve_optional_nullable(locked) or False,
            created_at=stored_at if resolved_created_at is None else resolved_created_at,
            updated_at=stored_at,
        )

        self._users[user_id] = user
        self._emails.update((email.lower(), user_id) for email in email_addresses)

        return models.User.model_validate_json(user.model_dump_json(by_alias=True))

    def create(
        self,
        *,
        external_id: OptionalNullable[str] = UNSET,
        first_name: OptionalNullable[str] = UNSET,
        last_name: OptionalNullable[str] = UNSET,
        locale: OptionalNullable[str] = UNSET,
        timezone: OptionalNullable[str] = UNSET,
        email_address: Iterable[str] | None = None,
        email_address_identification_status: Iterable[models.EmailAddressIdentificationStatus] | None = None,
        phone_number: Iterable[str] | None = None,
        phone_number_identification_status: Iterable[models.PhoneNumberIdentificationStatus] | None = None,
        web3_wallet: Iterable[str] | None = None,
        username: OptionalNullable[str] = UNSET,
        password: OptionalNullable[str] = UNSET,
        password_digest: OptionalNullable[str] = UNSET,
        password_hasher: str | None = None,
        skip_password_checks: OptionalNullable[bool] = UNSET,
        skip_password_requirement: OptionalNullable[bool] = UNSET,
        skip_restriction_checks: OptionalNullable[bool] = UNSET,
        totp_secret: OptionalNullable[str] = UNSET,
        backup_codes: Iterable[str] | None = None,
        public_metadata: Mapping[str, Any] | None = None,
        private_metadata: Mapping[str, Any] | None = None,
        unsafe_metadata: Mapping[str, Any] | None = None,
        delete_self_enabled: OptionalNullable[bool] = UNSET,
        legal_accepted_at: OptionalNullable[str] = UNSET,
        skip_legal_checks: OptionalNullable[bool] = UNSET,
        skip_user_requirement: OptionalNullable[bool] = UNSET,
        create_organization_enabled: OptionalNullable[bool] = UNSET,
        create_organizations_limit: OptionalNullable[int] = UNSET,
        created_at: OptionalNullable[str] = UNSET,
        bypass_client_trust: OptionalNullable[bool] = UNSET,
        banned: OptionalNullable[bool] = UNSET,
        locked: OptionalNullable[bool] = UNSET,
    ) -> models.User:
        """Create a new user."""

        return self.add(
            generate_clerk_id("user"),
            external_id=external_id,
            first_name=first_name,
            last_name=last_name,
            locale=locale,
            timezone=timezone,
            email_address=email_address,
            email_address_identification_status=email_address_identification_status,
            phone_number=phone_number,
            phone_number_identification_status=phone_number_identification_status,
            web3_wallet=web3_wallet,
            username=username,
            password=password,
            password_digest=password_digest,
            password_hasher=password_hasher,
            skip_password_checks=skip_password_checks,
            skip_password_requirement=skip_password_requirement,
            skip_restriction_checks=skip_restriction_checks,
            totp_secret=totp_secret,
            backup_codes=backup_codes,
            public_metadata=public_metadata,
            private_metadata=private_metadata,
            unsafe_metadata=unsafe_metadata,
            delete_self_enabled=delete_self_enabled,
            legal_accepted_at=legal_accepted_at,
            skip_legal_checks=skip_legal_checks,
            skip_user_requirement=skip_user_requirement,
            create_organization_enabled=create_organization_enabled,
            create_organizations_limit=create_organizations_limit,
            created_at=created_at,
            bypass_client_trust=bypass_client_trust,
            banned=banned,
            locked=locked,
        )

    def get(
        self,
        *,
        user_id: str,
    ) -> models.User:
        """Get a user by ID."""

        return self.get_user_or_error(user_id)

    def list(
        self,
        *,
        request: (
            models.GetUserListRequest | models.GetUserListRequestTypedDict
        ) = DEFAULT_GET_USER_LIST_REQUEST,
    ) -> List[models.User]:
        """List users with optional filters."""

        users = self.matching_users(request)

        order_users(users, get_request_value(request, "order_by"))

        resolved_offset = get_request_value(request, "offset") or 0
        resolved_limit = get_request_value(request, "limit") or 10

        return users[resolved_offset : resolved_offset + resolved_limit]

    def matching_users(self, request: UserListRequest) -> List[MockUser]:
        """Return the stored users a user list or count request's filters match."""

        users = list(self._users.values())

        email_address = get_request_value(request, "email_address")
        phone_number = get_request_value(request, "phone_number")
        external_id = get_request_value(request, "external_id")
        username = get_request_value(request, "username")
        web3_wallet = get_request_value(request, "web3_wallet")
        user_id = get_request_value(request, "user_id")
        organization_id = get_request_value(request, "organization_id")
        query = get_request_value(request, "query")
        email_address_query = get_request_value(request, "email_address_query")
        phone_number_query = get_request_value(request, "phone_number_query")
        username_query = get_request_value(request, "username_query")
        name_query = get_request_value(request, "name_query")
        banned = get_request_value(request, "banned")
        last_active_at_before = get_request_value(request, "last_active_at_before")
        last_active_at_after = get_request_value(request, "last_active_at_after")
        last_active_at_since = get_request_value(request, "last_active_at_since")
        created_at_before = get_request_value(request, "created_at_before")
        created_at_after = get_request_value(request, "created_at_after")

        if email_address:
            email_set = {email.lower() for email in email_address}
            users = [
                user
                for user in users
                if any(email.email_address.lower() in email_set for email in user.email_addresses)
            ]

        if phone_number:
            phone_set = set(phone_number)
            users = [
                user for user in users if any(phone.phone_number in phone_set for phone in user.phone_numbers)
            ]

        if external_id:
            external_id_set = set(external_id)
            users = [user for user in users if user.external_id in external_id_set]

        if username:
            username_set = set(username)
            users = [user for user in users if user.username in username_set]

        if web3_wallet:
            wallet_set = set(web3_wallet)
            users = [
                user
                for user in users
                if any(wallet.get("web3_wallet") in wallet_set for wallet in user.web3_wallets)
            ]

        if user_id:
            user_id_set = set(user_id)
            users = [user for user in users if user.id in user_id_set]

        if organization_id:
            organization_id_set = set(organization_id)
            member_ids = {
                membership.user_id
                for membership in self._organizations.list_memberships()
                if membership.organization_id in organization_id_set
            }

            users = [user for user in users if user.id in member_ids]

        if query:
            query_lower = query.lower()
            users = [
                user
                for user in users
                if (user.first_name and query_lower in user.first_name.lower())
                or (user.last_name and query_lower in user.last_name.lower())
                or (user.username and query_lower in user.username.lower())
                or any(query_lower in email.email_address.lower() for email in user.email_addresses)
            ]

        if email_address_query:
            normalized_query = email_address_query.lower()
            users = [
                user
                for user in users
                if any(normalized_query in email.email_address.lower() for email in user.email_addresses)
            ]

        if phone_number_query:
            normalized_query = phone_number_query.lower()
            users = [
                user
                for user in users
                if any(normalized_query in phone.phone_number.lower() for phone in user.phone_numbers)
            ]

        if username_query:
            normalized_query = username_query.lower()
            users = [
                user
                for user in users
                if user.username is not None and normalized_query in user.username.lower()
            ]

        if name_query:
            normalized_query = name_query.lower()
            users = [
                user
                for user in users
                if (user.first_name and normalized_query in user.first_name.lower())
                or (user.last_name and normalized_query in user.last_name.lower())
            ]

        if banned is not None:
            users = [user for user in users if user.banned is banned]

        if last_active_at_before is not None:
            users = [
                user
                for user in users
                if user.last_active_at is not None and user.last_active_at < last_active_at_before
            ]

        if last_active_at_after is not None:
            users = [
                user
                for user in users
                if user.last_active_at is not None and user.last_active_at > last_active_at_after
            ]

        if last_active_at_since is not None:
            users = [
                user
                for user in users
                if user.last_active_at is not None and user.last_active_at >= last_active_at_since
            ]

        if created_at_before is not None:
            users = [user for user in users if user.created_at < created_at_before]

        if created_at_after is not None:
            users = [user for user in users if user.created_at > created_at_after]

        return users

    def update(
        self,
        *,
        user_id: str,
        external_id: OptionalNullable[str] = UNSET,
        first_name: OptionalNullable[str] = UNSET,
        last_name: OptionalNullable[str] = UNSET,
        locale: OptionalNullable[str] = UNSET,
        timezone: OptionalNullable[str] = UNSET,
        primary_email_address_id: OptionalNullable[str] = UNSET,
        notify_primary_email_address_changed: OptionalNullable[bool] = False,
        primary_phone_number_id: OptionalNullable[str] = UNSET,
        primary_web3_wallet_id: OptionalNullable[str] = UNSET,
        username: OptionalNullable[str] = UNSET,
        profile_image_id: OptionalNullable[str] = UNSET,
        password: OptionalNullable[str] = UNSET,
        password_digest: str | None = None,
        password_hasher: str | None = None,
        skip_password_checks: OptionalNullable[bool] = UNSET,
        sign_out_of_other_sessions: OptionalNullable[bool] = UNSET,
        reset_client_trust: OptionalNullable[bool] = UNSET,
        totp_secret: OptionalNullable[str] = UNSET,
        backup_codes: Iterable[str] | None = None,
        delete_self_enabled: OptionalNullable[bool] = UNSET,
        create_organization_enabled: OptionalNullable[bool] = UNSET,
        legal_accepted_at: OptionalNullable[str] = UNSET,
        skip_legal_checks: OptionalNullable[bool] = UNSET,
        create_organizations_limit: OptionalNullable[int] = UNSET,
        created_at: OptionalNullable[str] = UNSET,
        bypass_client_trust: OptionalNullable[bool] = UNSET,
    ) -> models.User:
        """Update a user by ID."""

        _ = (
            notify_primary_email_address_changed,
            primary_web3_wallet_id,
            profile_image_id,
            password_digest,
            password_hasher,
            skip_password_checks,
            totp_secret,
            backup_codes,
            skip_legal_checks,
            bypass_client_trust,
        )

        self.get_user_or_error(user_id)

        if resolve_optional_nullable(reset_client_trust) and (
            resolve_optional_nullable(password) is None
            or not resolve_optional_nullable(sign_out_of_other_sessions)
        ):
            raise create_clerk_error(
                status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
                response_text=RESET_CLIENT_TRUST_MESSAGE,
                code=ClerkErrorCode.INVALID_VALUE,
                message=RESET_CLIENT_TRUST_MESSAGE,
            )

        update_data = {
            "external_id": resolve_optional_nullable(external_id),
            "first_name": resolve_optional_nullable(first_name),
            "last_name": resolve_optional_nullable(last_name),
            "locale": resolve_optional_nullable(locale),
            "primary_email_address_id": resolve_optional_nullable(primary_email_address_id),
            "primary_phone_number_id": resolve_optional_nullable(primary_phone_number_id),
            "username": resolve_optional_nullable(username),
            "delete_self_enabled": resolve_optional_nullable(delete_self_enabled),
            "create_organization_enabled": resolve_optional_nullable(create_organization_enabled),
            "create_organizations_limit": resolve_optional_nullable(create_organizations_limit),
            "legal_accepted_at": resolve_rfc3339_epoch_ms(legal_accepted_at, field="legal_accepted_at"),
            "created_at": resolve_rfc3339_epoch_ms(created_at, field="created_at"),
            "bypass_client_trust": resolve_optional_nullable(bypass_client_trust),
        }
        update_data = {key: value for key, value in update_data.items() if value is not None}

        if timezone is not UNSET:
            update_data["timezone"] = timezone

        if resolve_optional_nullable(password) is not None:
            update_data["password_enabled"] = True

        updated = self._update_user(user_id, **update_data)

        if resolve_optional_nullable(sign_out_of_other_sessions):
            self.sessions.end_user_sessions(user_id, models.Status.REVOKED)

        return updated

    def delete(
        self,
        *,
        user_id: str,
    ) -> models.DeletedObject:
        """Delete a user by ID."""

        user = self.get_user_or_error(user_id)
        self._users.pop(user_id)

        for email in user.email_addresses:
            self._emails.pop(email.email_address.lower(), None)

        self._biometric_credentials.pop(user_id, None)
        self._organizations.remove_memberships(user_id=user_id)
        self.sessions.end_user_sessions(user_id, models.Status.REMOVED)

        return models.DeletedObject(object="user", deleted=True, id=user.id)

    def merge(
        self,
        *,
        user_id: str,
        from_user_id: str,
        dry_run: bool | None = False,
    ) -> models.MergeUserResponseBody:
        """Merge another user into a user, deleting the other user."""

        user = self.get_user_or_error(user_id)
        from_user = self.get_user_or_error(from_user_id)
        refusals = {
            "user_banned": user.banned,
            "from_user_banned": from_user.banned,
            "same_user": user_id == from_user_id,
        }

        reasons = [reason for reason, applies in refusals.items() if applies]

        if reasons:
            raise create_clerk_error(
                status_code=HTTPStatus.CONFLICT,
                response_text=USER_MERGE_NOT_ALLOWED_MESSAGE,
                code=ClerkErrorCode.USER_MERGE_NOT_ALLOWED,
                message=USER_MERGE_NOT_ALLOWED_MESSAGE,
                meta={"reasons": reasons},
            )

        merged = user.model_copy(
            update={
                "first_name": user.first_name or from_user.first_name,
                "last_name": user.last_name or from_user.last_name,
                "external_id": user.external_id or from_user.external_id,
                "has_image": user.has_image or from_user.has_image,
                "image_url": user.image_url if user.has_image else from_user.image_url,
                "profile_image_url": (
                    user.profile_image_url if user.has_image else from_user.profile_image_url
                ),
                "password_enabled": user.password_enabled or from_user.password_enabled,
                "totp_enabled": user.totp_enabled or from_user.totp_enabled,
                "backup_code_enabled": user.backup_code_enabled or from_user.backup_code_enabled,
                "two_factor_enabled": user.two_factor_enabled or from_user.two_factor_enabled,
                "email_addresses": [*user.email_addresses, *from_user.email_addresses],
                "phone_numbers": [*user.phone_numbers, *from_user.phone_numbers],
                "web3_wallets": [*user.web3_wallets, *from_user.web3_wallets],
                "passkeys": [*user.passkeys, *from_user.passkeys],
                "external_accounts": [*user.external_accounts, *from_user.external_accounts],
                "primary_email_address_id": user.primary_email_address_id
                or from_user.primary_email_address_id,
                "primary_phone_number_id": user.primary_phone_number_id or from_user.primary_phone_number_id,
                "primary_web3_wallet_id": user.primary_web3_wallet_id or from_user.primary_web3_wallet_id,
                "public_metadata": {**from_user.public_metadata, **user.public_metadata},
                "private_metadata": {**from_user.private_metadata, **user.private_metadata},
                "unsafe_metadata": {**from_user.unsafe_metadata, **user.unsafe_metadata},
                "updated_at": clerk_milliseconds(datetime.now()),
            }
        )

        if not dry_run:
            self.organization_memberships.move_user(from_user_id, user_id)
            self.sessions.end_user_sessions(from_user_id, models.Status.REVOKED)
            self._biometric_credentials.pop(from_user_id, None)
            self._users.pop(from_user_id)
            self._users[user_id] = merged
            self._emails.update((email.email_address.lower(), user_id) for email in from_user.email_addresses)

        return models.MergeUserResponseBody(
            user=models.User.model_validate_json(merged.model_dump_json(by_alias=True)),
            deleted_user=models.User.model_validate_json(from_user.model_dump_json(by_alias=True)),
        )

    def count(
        self,
        *,
        request: (
            models.GetUsersCountRequest | models.GetUsersCountRequestTypedDict
        ) = DEFAULT_GET_USERS_COUNT_REQUEST,
    ) -> models.TotalCount:
        """Count users matching the filters."""

        return models.TotalCount(
            object=models.TotalCountObject.TOTAL_COUNT,
            total_count=len(self.matching_users(request)),
        )

    def get_organization_memberships(
        self,
        *,
        user_id: str,
        limit: int | None = 10,
        offset: int | None = 0,
    ) -> models.OrganizationMemberships:
        """List the organization memberships of a user."""

        memberships = [
            self.organization_memberships.present(membership)
            for membership in self._organizations.list_memberships(user_id=user_id)
        ]

        return self.organization_memberships.page(memberships, limit, offset)

    def ban(
        self,
        *,
        user_id: str,
    ) -> models.User:
        """Ban a user."""

        return self._update_user(user_id, banned=True)

    def bulk_ban(
        self,
        *,
        user_ids: Iterable[str],
    ) -> List[models.User]:
        """Ban multiple users."""

        return [self.ban(user_id=user_id) for user_id in user_ids]

    def bulk_unban(
        self,
        *,
        user_ids: Iterable[str],
    ) -> List[models.User]:
        """Unban multiple users."""

        return [self.unban(user_id=user_id) for user_id in user_ids]

    def delete_backup_codes(
        self,
        *,
        user_id: str,
    ) -> models.DeleteBackupCodeResponseBody:
        """Delete a user's backup codes."""

        self._update_user(user_id, backup_code_enabled=False)

        return models.DeleteBackupCodeResponseBody(user_id=user_id)

    def delete_external_account(
        self,
        *,
        user_id: str,
        external_account_id: str,
    ) -> models.DeletedObject:
        """Delete an external account from a user."""

        return self._delete_identifiable_items(
            user_id=user_id,
            field_name="external_accounts",
            identifier=external_account_id,
        )

    def delete_passkey(
        self,
        *,
        user_id: str,
        passkey_identification_id: str,
    ) -> models.DeletedObject:
        """Delete a passkey from a user."""

        return self._delete_identifiable_items(
            user_id=user_id,
            field_name="passkeys",
            identifier=passkey_identification_id,
        )

    def delete_profile_image(
        self,
        *,
        user_id: str,
    ) -> models.User:
        """Delete a user's profile image."""

        return self._update_user(
            user_id,
            has_image=False,
            image_url="",
            profile_image_url="",
        )

    def delete_totp(
        self,
        *,
        user_id: str,
    ) -> models.DeleteTOTPResponseBody:
        """Delete a user's TOTP secret."""

        self._update_user(user_id, totp_enabled=False)

        return models.DeleteTOTPResponseBody(user_id=user_id)

    def delete_web3_wallet(
        self,
        *,
        user_id: str,
        web3_wallet_identification_id: str,
    ) -> models.DeletedObject:
        """Delete a web3 wallet from a user."""

        return self._delete_identifiable_items(
            user_id=user_id,
            field_name="web3_wallets",
            identifier=web3_wallet_identification_id,
        )

    def disable_mfa(
        self,
        *,
        user_id: str,
    ) -> models.DisableMFAResponseBody:
        """Disable MFA for a user."""

        self._update_user(
            user_id,
            two_factor_enabled=False,
            totp_enabled=False,
            backup_code_enabled=False,
        )

        return models.DisableMFAResponseBody(user_id=user_id)

    def get_billing_subscription(
        self,
        *,
        user_id: str,
    ) -> models.CommerceSubscription:
        """Return a placeholder billing subscription for a user."""

        self.get_user_or_error(user_id)

        return build_commerce_subscription(payer_id=user_id)

    def get_instance_organization_memberships(
        self,
        *,
        order_by: str | None = None,
        limit: int | None = 10,
        offset: int | None = 0,
    ) -> models.OrganizationMemberships:
        """List every organization membership of the instance."""

        _ = order_by

        memberships = [
            self.organization_memberships.present(membership)
            for membership in self._organizations.list_memberships()
        ]

        return self.organization_memberships.page(memberships, limit, offset)

    def get_o_auth_access_token(
        self,
        *,
        user_id: str,
        provider: str,
        paginated: bool | None = None,
        limit: int | None = 10,
        offset: int | None = 0,
    ) -> List[models.OAuthAccessToken]:
        """Return a placeholder OAuth access token."""

        self.get_user_or_error(user_id)

        return [_build_oauth_access_token(user_id=user_id, provider=provider)]

    def get_organization_invitations(
        self,
        *,
        user_id: str,
        limit: int | None = 10,
        offset: int | None = 0,
        status: models.UsersGetOrganizationInvitationsQueryParamStatus | None = None,
    ) -> models.OrganizationInvitationsWithPublicOrganizationData:
        """Return the organization invitations for a user."""

        self.get_user_or_error(user_id)

        return _build_empty_organization_invitations()

    def lock(
        self,
        *,
        user_id: str,
    ) -> models.User:
        """Lock a user."""

        return self._update_user(user_id, locked=True)

    def set_profile_image(
        self,
        *,
        user_id: str,
        file: models.File | models.FileTypedDict | None = None,
    ) -> models.User:
        """Set a user's profile image."""

        image_name = get_request_value(file or {}, "name") or "profile-image"
        image_url = f"https://img.clerk.mock/{user_id}/{image_name}"

        return self._update_user(
            user_id,
            has_image=True,
            image_url=image_url,
            profile_image_url=image_url,
        )

    def unban(
        self,
        *,
        user_id: str,
    ) -> models.User:
        """Unban a user."""

        return self._update_user(user_id, banned=False)

    def unlock(
        self,
        *,
        user_id: str,
    ) -> models.User:
        """Unlock a user."""

        return self._update_user(user_id, locked=False, lockout_expires_in_seconds=None)

    def update_metadata(
        self,
        *,
        user_id: str,
        public_metadata: Mapping[str, Any] | None = None,
        private_metadata: Mapping[str, Any] | None = None,
        unsafe_metadata: Mapping[str, Any] | None = None,
    ) -> models.User:
        """Merge metadata into a user."""

        user = self.get_user_or_error(user_id)

        return self._update_user(
            user_id,
            public_metadata=merge_clerk_metadata(user.public_metadata, public_metadata or {}),
            private_metadata=merge_clerk_metadata(user.private_metadata, private_metadata or {}),
            unsafe_metadata=merge_clerk_metadata(user.unsafe_metadata, unsafe_metadata or {}),
        )

    def verify_password(
        self,
        *,
        user_id: str,
        password: str,
        honor_lockout: bool | None = False,
    ) -> models.VerifyPasswordResponseBody:
        """Verify a password against the stored user state."""

        user = self.get_unlocked_user_or_error(user_id, honor_lockout=bool(honor_lockout))

        return models.VerifyPasswordResponseBody(
            verified=user.password_enabled and bool(password),
        )

    def verify_totp(
        self,
        *,
        user_id: str,
        code: str,
        honor_lockout: bool | None = False,
    ) -> models.VerifyTOTPResponseBody:
        """Verify a TOTP code against the stored user state."""

        user = self.get_unlocked_user_or_error(user_id, honor_lockout=bool(honor_lockout))

        return models.VerifyTOTPResponseBody(
            verified=user.totp_enabled and bool(code),
            code_type=CodeType.TOTP,
        )

    def list_trusted_devices(
        self,
        *,
        user_id: str,
    ) -> models.TrustedDeviceList:
        """List a user's trusted devices."""

        credentials = self.list_biometric_credentials(user_id=user_id)

        return models.TrustedDeviceList.model_validate(credentials.model_dump(by_alias=True))

    def list_biometric_credentials(
        self,
        *,
        user_id: str,
    ) -> models.BiometricCredentialList:
        """List a user's active biometric credentials."""

        self.get_user_or_error(user_id)

        credentials = list(self._biometric_credentials.get(user_id, {}).values())

        return models.BiometricCredentialList(data=credentials, total_count=len(credentials))

    def add_biometric_credential(
        self,
        user_id: str,
        platform: models.BiometricCredentialPlatform = models.BiometricCredentialPlatform.IOS,
        name: str | None = None,
    ) -> models.BiometricCredential:
        """Enroll an active biometric credential for a user."""

        self.get_user_or_error(user_id)

        enrolled_at = clerk_milliseconds(datetime.now())
        credential = models.BiometricCredential(
            object=models.BiometricCredentialObject.TRUSTED_DEVICE,
            id=generate_clerk_id("td"),
            platform=platform,
            app_identifier=BIOMETRIC_CREDENTIAL_APP_IDENTIFIER,
            name=name,
            algorithm=models.BiometricCredentialAlgorithm.ES256,
            status=models.BiometricCredentialStatus.ACTIVE,
            created_at=enrolled_at,
            updated_at=enrolled_at,
        )

        self._biometric_credentials.setdefault(user_id, {})[credential.id] = credential

        return credential

    def remove_password(
        self,
        *,
        user_id: str,
        sign_out_of_other_sessions: bool | None = False,
    ) -> models.User:
        """Remove a user's password."""

        updated = self._update_user(user_id, password_enabled=False)

        if sign_out_of_other_sessions:
            self.sessions.end_user_sessions(user_id, models.Status.REVOKED)

        return updated

    def revoke_trusted_device(
        self,
        *,
        user_id: str,
        trusted_device_id: str,
    ) -> models.TrustedDevice:
        """Revoke a user's trusted device."""

        revoked = self.revoke_biometric_credential(user_id=user_id, biometric_credential_id=trusted_device_id)

        return models.TrustedDevice.model_validate(revoked.model_dump(by_alias=True))

    def revoke_biometric_credential(
        self,
        *,
        user_id: str,
        biometric_credential_id: str,
    ) -> models.BiometricCredential:
        """Revoke a user's active biometric credential."""

        self.get_user_or_error(user_id)

        credential = self._biometric_credentials.get(user_id, {}).pop(biometric_credential_id, None)

        if credential is None:
            raise create_clerk_not_found_error(
                resource="Biometric credential", identifier=biometric_credential_id
            )

        revoked_at = clerk_milliseconds(datetime.now())

        return credential.model_copy(
            update={
                "status": models.BiometricCredentialStatus.REVOKED,
                "revoked_at": revoked_at,
                "updated_at": revoked_at,
            }
        )

    def adjust_billing_credit_balance(
        self,
        *,
        user_id: str,
        amount: int,
        action: models.Action,
        idempotency_key: str,
        currency: str | None = None,
        note: str | None = None,
    ) -> models.CommerceCreditLedgerResponse:
        """Adjust a user's billing credit balance."""

        self.get_user_or_error(user_id)

        return build_commerce_credit_ledger_response(
            payer_id=user_id,
            amount=amount,
            currency=currency or DEFAULT_CURRENCY,
        )

    def get_billing_credit_balance(
        self,
        *,
        user_id: str,
    ) -> models.CommerceCreditBalanceResponse:
        """Return a placeholder billing credit balance for a user."""

        self.get_user_or_error(user_id)

        return build_commerce_credit_balance_response()

    def replace_metadata(
        self,
        *,
        user_id: str,
        public_metadata: Mapping[str, Any] | None = None,
        private_metadata: Mapping[str, Any] | None = None,
        unsafe_metadata: Mapping[str, Any] | None = None,
    ) -> models.User:
        """Replace metadata on a user."""

        self.get_user_or_error(user_id)
        update_data: dict[str, Any] = {}

        if public_metadata is not None:
            update_data["public_metadata"] = dict(public_metadata)

        if private_metadata is not None:
            update_data["private_metadata"] = dict(private_metadata)

        if unsafe_metadata is not None:
            update_data["unsafe_metadata"] = dict(unsafe_metadata)

        return self._update_user(user_id, **update_data)

    def set_password_compromised(
        self,
        *,
        user_id: str,
        revoke_all_sessions: OptionalNullable[bool] = UNSET,
    ) -> models.User:
        """Mark a user's password as compromised."""

        user = self.get_user_or_error(user_id)

        if resolve_optional_nullable(revoke_all_sessions):
            self.sessions.end_user_sessions(user_id, models.Status.REVOKED)

        return user

    def unset_password_compromised(
        self,
        *,
        user_id: str,
    ) -> models.User:
        """Clear a user's compromised-password flag."""

        return self.get_user_or_error(user_id)
