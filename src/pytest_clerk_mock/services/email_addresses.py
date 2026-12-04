from __future__ import annotations

from typing import Final, Mapping

from clerk_backend_api import models, utils
from clerk_backend_api.models.replaceuseremailaddressop import IdentificationStatus
from clerk_backend_api.types import UNSET, OptionalNullable

from pytest_clerk_mock.models.user import MockEmailAddress, MockVerification
from pytest_clerk_mock.services.users import MockUsersClient, create_email_exists_error
from pytest_clerk_mock.utils import (
    generate_clerk_id,
    get_request_value,
    resolve_optional_nullable,
)

VERIFIED_STATUS: Final[str] = "verified"


def build_verification_response(status: str) -> models.VerificationResponse:
    """Build an email address verification payload in the given status."""

    return models.VerificationResponse.model_validate(
        {"object": "verification", "status": status, "strategy": "email_code", "attempts": 0}
    )


class MockEmailAddressesClient:
    """Mock implementation of Clerk's EmailAddresses API, backed by the users the mock stores."""

    def __init__(self, users: MockUsersClient) -> None:
        self._users = users

    def get_address_or_error(self, email_address_id: str) -> MockEmailAddress:
        """Return a stored email address, or raise the Clerk not-found error."""

        owner = self._users.email_address_owner(email_address_id)

        return next(email for email in owner.email_addresses if email.id == email_address_id)

    def attach(self, *, user_id: str, email: str, verified: bool, primary: bool) -> MockEmailAddress:
        """Add an email address to a user, refusing one another user already holds."""

        owner = self._users.get_user_or_error(user_id)
        holder = self._users.email_holder(email)

        if holder is not None and holder != user_id:
            raise create_email_exists_error()

        address = MockEmailAddress.create(email, generate_clerk_id("idn"), verified=verified)
        keeps_primary = not primary and owner.primary_email_address_id is not None
        primary_email_address_id = owner.primary_email_address_id if keeps_primary else address.id

        self._users.set_email_addresses(user_id, [*owner.email_addresses, address], primary_email_address_id)

        return address

    def create(
        self,
        *,
        request: (
            models.CreateEmailAddressRequestBody | models.CreateEmailAddressRequestBodyTypedDict | None
        ) = None,
        retries: OptionalNullable[utils.RetryConfig] = UNSET,
        server_url: str | None = None,
        timeout_ms: int | None = None,
        http_headers: Mapping[str, str] | None = None,
    ) -> models.EmailAddress:
        """Add an email address to a user."""

        _ = retries, server_url, timeout_ms, http_headers

        return self.attach(
            user_id=get_request_value(request, "user_id"),
            email=get_request_value(request, "email_address"),
            verified=bool(resolve_optional_nullable(get_request_value(request, "verified", UNSET))),
            primary=bool(resolve_optional_nullable(get_request_value(request, "primary", UNSET))),
        )

    def get(
        self,
        *,
        email_address_id: str,
        retries: OptionalNullable[utils.RetryConfig] = UNSET,
        server_url: str | None = None,
        timeout_ms: int | None = None,
        http_headers: Mapping[str, str] | None = None,
    ) -> models.EmailAddress:
        """Get an email address by ID."""

        _ = retries, server_url, timeout_ms, http_headers

        return self.get_address_or_error(email_address_id)

    def delete(
        self,
        *,
        email_address_id: str,
        retries: OptionalNullable[utils.RetryConfig] = UNSET,
        server_url: str | None = None,
        timeout_ms: int | None = None,
        http_headers: Mapping[str, str] | None = None,
    ) -> models.DeletedObject:
        """Remove an email address from its user."""

        _ = retries, server_url, timeout_ms, http_headers

        owner = self._users.email_address_owner(email_address_id)
        remaining = [email for email in owner.email_addresses if email.id != email_address_id]
        primary = owner.primary_email_address_id

        self._users.set_email_addresses(
            owner.id,
            remaining,
            remaining[0].id if primary == email_address_id and remaining else primary,
        )

        return models.DeletedObject(object="email_address", deleted=True, id=email_address_id)

    def update(
        self,
        *,
        email_address_id: str,
        verified: OptionalNullable[bool] = UNSET,
        primary: OptionalNullable[bool] = UNSET,
        notify_primary_email_address_changed: OptionalNullable[bool] = False,
        retries: OptionalNullable[utils.RetryConfig] = UNSET,
        server_url: str | None = None,
        timeout_ms: int | None = None,
        http_headers: Mapping[str, str] | None = None,
    ) -> models.EmailAddress:
        """Change whether an email address is verified or primary."""

        _ = notify_primary_email_address_changed, retries, server_url, timeout_ms, http_headers

        owner = self._users.email_address_owner(email_address_id)
        resolved_verified = resolve_optional_nullable(verified)
        updated = [
            (
                email.model_copy(
                    update={
                        "verification": MockVerification(
                            status=VERIFIED_STATUS if resolved_verified else "unverified",
                            strategy="email_code",
                        )
                    }
                )
                if email.id == email_address_id and resolved_verified is not None
                else email
            )
            for email in owner.email_addresses
        ]

        self._users.set_email_addresses(
            owner.id,
            updated,
            email_address_id if resolve_optional_nullable(primary) else owner.primary_email_address_id,
        )

        return self.get_address_or_error(email_address_id)

    def replace_for_user(
        self,
        *,
        user_id: str,
        email_address: str,
        identification_status: IdentificationStatus | None = IdentificationStatus.VERIFIED,
        notify_primary_email_address_changed: OptionalNullable[bool] = False,
        retries: OptionalNullable[utils.RetryConfig] = UNSET,
        server_url: str | None = None,
        timeout_ms: int | None = None,
        http_headers: Mapping[str, str] | None = None,
    ) -> models.EmailAddress:
        """Replace a user's primary email address with a new one."""

        _ = notify_primary_email_address_changed, retries, server_url, timeout_ms, http_headers

        owner = self._users.get_user_or_error(user_id)
        previous = owner.primary_email_address_id
        address = self.attach(
            user_id=user_id,
            email=email_address,
            verified=identification_status is IdentificationStatus.VERIFIED,
            primary=True,
        )

        if previous is not None:
            self.delete(email_address_id=previous)

        return address

    def prepare_verification(
        self,
        *,
        email_address_id: str,
        retries: OptionalNullable[utils.RetryConfig] = UNSET,
        server_url: str | None = None,
        timeout_ms: int | None = None,
        http_headers: Mapping[str, str] | None = None,
    ) -> models.VerificationResponse:
        """Start verifying an email address."""

        _ = retries, server_url, timeout_ms, http_headers

        self.get_address_or_error(email_address_id)

        return build_verification_response("unverified")

    def attempt_verification(
        self,
        *,
        email_address_id: str,
        verification_id: str,
        code: str,
        retries: OptionalNullable[utils.RetryConfig] = UNSET,
        server_url: str | None = None,
        timeout_ms: int | None = None,
        http_headers: Mapping[str, str] | None = None,
    ) -> models.VerificationResponse:
        """Complete verifying an email address, accepting any code."""

        _ = verification_id, code, retries, server_url, timeout_ms, http_headers

        self.update(email_address_id=email_address_id, verified=True)

        return build_verification_response(VERIFIED_STATUS)

    async def create_async(
        self,
        *,
        request: (
            models.CreateEmailAddressRequestBody | models.CreateEmailAddressRequestBodyTypedDict | None
        ) = None,
        retries: OptionalNullable[utils.RetryConfig] = UNSET,
        server_url: str | None = None,
        timeout_ms: int | None = None,
        http_headers: Mapping[str, str] | None = None,
    ) -> models.EmailAddress:
        """Async version of create."""

        return self.create(
            request=request,
            retries=retries,
            server_url=server_url,
            timeout_ms=timeout_ms,
            http_headers=http_headers,
        )

    async def get_async(
        self,
        *,
        email_address_id: str,
        retries: OptionalNullable[utils.RetryConfig] = UNSET,
        server_url: str | None = None,
        timeout_ms: int | None = None,
        http_headers: Mapping[str, str] | None = None,
    ) -> models.EmailAddress:
        """Async version of get."""

        return self.get(
            email_address_id=email_address_id,
            retries=retries,
            server_url=server_url,
            timeout_ms=timeout_ms,
            http_headers=http_headers,
        )

    async def delete_async(
        self,
        *,
        email_address_id: str,
        retries: OptionalNullable[utils.RetryConfig] = UNSET,
        server_url: str | None = None,
        timeout_ms: int | None = None,
        http_headers: Mapping[str, str] | None = None,
    ) -> models.DeletedObject:
        """Async version of delete."""

        return self.delete(
            email_address_id=email_address_id,
            retries=retries,
            server_url=server_url,
            timeout_ms=timeout_ms,
            http_headers=http_headers,
        )

    async def update_async(
        self,
        *,
        email_address_id: str,
        verified: OptionalNullable[bool] = UNSET,
        primary: OptionalNullable[bool] = UNSET,
        notify_primary_email_address_changed: OptionalNullable[bool] = False,
        retries: OptionalNullable[utils.RetryConfig] = UNSET,
        server_url: str | None = None,
        timeout_ms: int | None = None,
        http_headers: Mapping[str, str] | None = None,
    ) -> models.EmailAddress:
        """Async version of update."""

        return self.update(
            email_address_id=email_address_id,
            verified=verified,
            primary=primary,
            notify_primary_email_address_changed=notify_primary_email_address_changed,
            retries=retries,
            server_url=server_url,
            timeout_ms=timeout_ms,
            http_headers=http_headers,
        )

    async def replace_for_user_async(
        self,
        *,
        user_id: str,
        email_address: str,
        identification_status: IdentificationStatus | None = IdentificationStatus.VERIFIED,
        notify_primary_email_address_changed: OptionalNullable[bool] = False,
        retries: OptionalNullable[utils.RetryConfig] = UNSET,
        server_url: str | None = None,
        timeout_ms: int | None = None,
        http_headers: Mapping[str, str] | None = None,
    ) -> models.EmailAddress:
        """Async version of replace_for_user."""

        return self.replace_for_user(
            user_id=user_id,
            email_address=email_address,
            identification_status=identification_status,
            notify_primary_email_address_changed=notify_primary_email_address_changed,
            retries=retries,
            server_url=server_url,
            timeout_ms=timeout_ms,
            http_headers=http_headers,
        )

    async def prepare_verification_async(
        self,
        *,
        email_address_id: str,
        retries: OptionalNullable[utils.RetryConfig] = UNSET,
        server_url: str | None = None,
        timeout_ms: int | None = None,
        http_headers: Mapping[str, str] | None = None,
    ) -> models.VerificationResponse:
        """Async version of prepare_verification."""

        return self.prepare_verification(
            email_address_id=email_address_id,
            retries=retries,
            server_url=server_url,
            timeout_ms=timeout_ms,
            http_headers=http_headers,
        )

    async def attempt_verification_async(
        self,
        *,
        email_address_id: str,
        verification_id: str,
        code: str,
        retries: OptionalNullable[utils.RetryConfig] = UNSET,
        server_url: str | None = None,
        timeout_ms: int | None = None,
        http_headers: Mapping[str, str] | None = None,
    ) -> models.VerificationResponse:
        """Async version of attempt_verification."""

        return self.attempt_verification(
            email_address_id=email_address_id,
            verification_id=verification_id,
            code=code,
            retries=retries,
            server_url=server_url,
            timeout_ms=timeout_ms,
            http_headers=http_headers,
        )
