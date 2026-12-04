from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Any, Iterable, Mapping

from clerk_backend_api import models, utils
from clerk_backend_api.types import UNSET, OptionalNullable

from pytest_clerk_mock.models.organization import (
    MockOrganizationMembership,
    MockOrganizationMembershipsResponse,
)
from pytest_clerk_mock.services.organizations import MockOrganizationsClient
from pytest_clerk_mock.utils import clerk_milliseconds, create_clerk_not_found_error, generate_clerk_id

if TYPE_CHECKING:
    from pytest_clerk_mock.services.users import MockUsersClient

DEFAULT_LIST_LIMIT = 10
MEMBERSHIP_KEY_TEMPLATE = "{organization_id}:{user_id}"


class MockOrganizationMembershipsClient:
    """Mock implementation of Clerk's OrganizationMemberships API."""

    def __init__(self, organizations: MockOrganizationsClient, users: MockUsersClient) -> None:
        self._organizations = organizations
        self._users = users
        self._memberships: dict[str, MockOrganizationMembership] = {}

    def reset(self) -> None:
        """Clear all stored memberships."""

        self._memberships.clear()

    def get_stored_or_error(self, organization_id: str, user_id: str) -> MockOrganizationMembership:
        """Return a stored membership, or raise the Clerk not-found error."""

        key = MEMBERSHIP_KEY_TEMPLATE.format(organization_id=organization_id, user_id=user_id)

        if key not in self._memberships:
            raise create_clerk_not_found_error(resource="Organization membership", identifier=key)

        return self._memberships[key]

    def present(self, membership: MockOrganizationMembership) -> MockOrganizationMembership:
        """Return a stored membership with its organization and member as they stand now."""

        return membership.model_copy(
            update={
                "organization": self._organizations.get_or_error(membership.organization_id),
                "public_user_data": self._users.get_user_or_error(membership.user_id).to_public_user_data(),
            }
        )

    def held(self) -> list[MockOrganizationMembership]:
        """Return every membership in an organization the mock still holds."""

        return [
            self.present(membership)
            for membership in self._memberships.values()
            if self._organizations.find(membership.organization_id) is not None
        ]

    def remove_user(self, user_id: str) -> None:
        """Remove every membership a user holds."""

        self._memberships = {
            key: membership for key, membership in self._memberships.items() if membership.user_id != user_id
        }

    def page(
        self, memberships: list[MockOrganizationMembership], limit: int | None, offset: int | None
    ) -> MockOrganizationMembershipsResponse:
        """Return one page of memberships and their total count."""

        start = offset or 0

        return MockOrganizationMembershipsResponse(
            data=memberships[start : start + (limit or DEFAULT_LIST_LIMIT)],
            total_count=len(memberships),
        )

    def create(
        self,
        *,
        organization_id: str,
        user_id: str,
        role: str,
        public_metadata: OptionalNullable[Mapping[str, Any]] = UNSET,
        private_metadata: OptionalNullable[Mapping[str, Any]] = UNSET,
        retries: OptionalNullable[utils.RetryConfig] = UNSET,
        server_url: str | None = None,
        timeout_ms: int | None = None,
        http_headers: Mapping[str, str] | None = None,
    ) -> models.OrganizationMembership:
        """Create a new organization membership."""

        _ = retries, server_url, timeout_ms, http_headers

        self._organizations.get_or_error(organization_id)
        self._users.get_user_or_error(user_id)

        created_at = clerk_milliseconds(datetime.now())
        membership = MockOrganizationMembership(
            id=generate_clerk_id("orgmem"),
            organization_id=organization_id,
            user_id=user_id,
            role=role,
            public_metadata={} if public_metadata is UNSET else public_metadata,
            private_metadata={} if private_metadata is UNSET else private_metadata,
            created_at=created_at,
            updated_at=created_at,
        )

        self._memberships[
            MEMBERSHIP_KEY_TEMPLATE.format(organization_id=organization_id, user_id=user_id)
        ] = membership

        return self.present(membership)

    async def create_async(
        self,
        *,
        organization_id: str,
        user_id: str,
        role: str,
        public_metadata: OptionalNullable[Mapping[str, Any]] = UNSET,
        private_metadata: OptionalNullable[Mapping[str, Any]] = UNSET,
        retries: OptionalNullable[utils.RetryConfig] = UNSET,
        server_url: str | None = None,
        timeout_ms: int | None = None,
        http_headers: Mapping[str, str] | None = None,
    ) -> models.OrganizationMembership:
        """Async version of create."""

        return self.create(
            organization_id=organization_id,
            user_id=user_id,
            role=role,
            public_metadata=public_metadata,
            private_metadata=private_metadata,
            retries=retries,
            server_url=server_url,
            timeout_ms=timeout_ms,
            http_headers=http_headers,
        )

    def get(
        self,
        *,
        organization_id: str,
        user_id: str,
    ) -> MockOrganizationMembership:
        """Get a membership by organization and user ID."""

        return self.present(self.get_stored_or_error(organization_id, user_id))

    def public_user_data_value(
        self,
        membership: MockOrganizationMembership,
        key: str,
    ) -> str | None:
        """Return a string field of a membership's public user data."""

        value = getattr(membership.public_user_data, key, None)

        return value if isinstance(value, str) else None

        value = membership.public_user_data.get(key)

        if isinstance(value, str):
            return value

        return None

    def _filter_by_exact_public_user_data(
        self,
        memberships: list[MockOrganizationMembership],
        *,
        key: str,
        values: list[str] | None,
        case_insensitive: bool = False,
    ) -> list[MockOrganizationMembership]:
        """Filter memberships by exact public user data values."""

        if not values:
            return memberships

        normalized_values = {value.lower() for value in values} if case_insensitive else set(values)
        filtered_memberships: list[MockOrganizationMembership] = []

        for membership in memberships:
            field_value = self.public_user_data_value(membership, key)
            if field_value is None:
                continue

            normalized_field_value = field_value.lower() if case_insensitive else field_value

            if normalized_field_value in normalized_values:
                filtered_memberships.append(membership)

        return filtered_memberships

    def _filter_by_partial_public_user_data(
        self,
        memberships: list[MockOrganizationMembership],
        *,
        key: str,
        query: str | None,
    ) -> list[MockOrganizationMembership]:
        """Filter memberships by case-insensitive partial public user data match."""

        if not query:
            return memberships

        normalized_query = query.lower()
        filtered_memberships: list[MockOrganizationMembership] = []

        for membership in memberships:
            field_value = self.public_user_data_value(membership, key)
            if field_value is None:
                continue

            if normalized_query in field_value.lower():
                filtered_memberships.append(membership)

        return filtered_memberships

    def _filter_by_name_query(
        self,
        memberships: list[MockOrganizationMembership],
        *,
        name_query: str | None,
    ) -> list[MockOrganizationMembership]:
        """Filter memberships by first or last name partial match."""

        if not name_query:
            return memberships

        normalized_query = name_query.lower()
        filtered_memberships: list[MockOrganizationMembership] = []

        for membership in memberships:
            first_name = self.public_user_data_value(
                membership,
                "first_name",
            )
            last_name = self.public_user_data_value(
                membership,
                "last_name",
            )
            first_name_matches = first_name is not None and normalized_query in first_name.lower()
            last_name_matches = last_name is not None and normalized_query in last_name.lower()

            if first_name_matches or last_name_matches:
                filtered_memberships.append(membership)

        return filtered_memberships

    def _filter_by_user_ids(
        self,
        memberships: list[MockOrganizationMembership],
        *,
        user_ids: Iterable[str] | None,
    ) -> list[MockOrganizationMembership]:
        """Filter memberships by Clerk include/exclude user_id semantics."""

        user_ids = list(user_ids) if user_ids is not None else None
        if not user_ids:
            return memberships

        include_user_ids = {
            membership_user_id[1:] for membership_user_id in user_ids if membership_user_id.startswith("+")
        }
        exclude_user_ids = {
            membership_user_id[1:] for membership_user_id in user_ids if membership_user_id.startswith("-")
        }
        exact_user_ids = {
            membership_user_id
            for membership_user_id in user_ids
            if not membership_user_id.startswith("+") and not membership_user_id.startswith("-")
        }
        filtered_memberships = memberships

        if include_user_ids or exact_user_ids:
            allowed_user_ids = include_user_ids | exact_user_ids
            filtered_memberships = [
                membership for membership in filtered_memberships if membership.user_id in allowed_user_ids
            ]

        return [
            membership for membership in filtered_memberships if membership.user_id not in exclude_user_ids
        ]

    def _apply_ordering(
        self,
        memberships: list[MockOrganizationMembership],
        *,
        order_by: str | None,
    ) -> None:
        """Sort memberships in place using Clerk-like order_by values."""

        if not order_by:
            return

        reverse = order_by.startswith("-")
        sort_key = order_by.lstrip("-+")

        if sort_key == "created_at":
            memberships.sort(
                key=lambda membership: membership.created_at,
                reverse=reverse,
            )

            return

        public_user_data_key = {
            "email_address": "identifier",
            "phone_number": "phone_number",
            "username": "username",
            "first_name": "first_name",
            "last_name": "last_name",
        }.get(sort_key)
        if public_user_data_key is None:
            return

        memberships.sort(
            key=lambda membership: (
                self.public_user_data_value(membership, public_user_data_key) or ""
            ).lower(),
            reverse=reverse,
        )

    def list(
        self,
        *,
        organization_id: str,
        order_by: str | None = None,
        user_id: Iterable[str] | None = None,
        email_address: Iterable[str] | None = None,
        phone_number: Iterable[str] | None = None,
        username: Iterable[str] | None = None,
        web3_wallet: Iterable[str] | None = None,
        role: Iterable[str] | None = None,
        query: str | None = None,
        email_address_query: str | None = None,
        phone_number_query: str | None = None,
        username_query: str | None = None,
        name_query: str | None = None,
        last_active_at_before: int | None = None,
        last_active_at_after: int | None = None,
        created_at_before: int | None = None,
        created_at_after: int | None = None,
        limit: int | None = DEFAULT_LIST_LIMIT,
        offset: int | None = 0,
        retries: OptionalNullable[utils.RetryConfig] = UNSET,
        server_url: str | None = None,
        timeout_ms: int | None = None,
        http_headers: Mapping[str, str] | None = None,
    ) -> models.OrganizationMemberships:
        """List memberships with Clerk-compatible filter parameters."""

        _ = retries, server_url, timeout_ms, http_headers
        user_id = list(user_id) if user_id is not None else None
        email_address = list(email_address) if email_address is not None else None
        phone_number = list(phone_number) if phone_number is not None else None
        username = list(username) if username is not None else None
        web3_wallet = list(web3_wallet) if web3_wallet is not None else None
        role = list(role) if role is not None else None

        memberships = [
            membership for membership in self.held() if membership.organization_id == organization_id
        ]
        memberships = self._filter_by_user_ids(memberships, user_ids=user_id)

        if role:
            role_set = set(role)
            memberships = [membership for membership in memberships if membership.role in role_set]

        if query:
            query_lower = query.lower()
            memberships = [
                membership
                for membership in memberships
                if query_lower in (membership.user_id or "").lower()
                or query_lower in membership.role.lower()
                or query_lower in (membership.organization_id or "").lower()
            ]

        for key, values, case_insensitive in (
            ("identifier", email_address, True),
            ("phone_number", phone_number, False),
            ("username", username, True),
            ("web3_wallet", web3_wallet, True),
        ):
            memberships = self._filter_by_exact_public_user_data(
                memberships,
                key=key,
                values=values,
                case_insensitive=case_insensitive,
            )
        for key, query_value in (
            ("identifier", email_address_query),
            ("phone_number", phone_number_query),
            ("username", username_query),
        ):
            memberships = self._filter_by_partial_public_user_data(
                memberships,
                key=key,
                query=query_value,
            )
        memberships = self._filter_by_name_query(
            memberships,
            name_query=name_query,
        )

        if last_active_at_before is not None:
            memberships = [
                membership for membership in memberships if membership.updated_at < last_active_at_before
            ]

        if last_active_at_after is not None:
            memberships = [
                membership for membership in memberships if membership.updated_at > last_active_at_after
            ]

        if created_at_before is not None:
            memberships = [
                membership for membership in memberships if membership.created_at < created_at_before
            ]

        if created_at_after is not None:
            memberships = [
                membership for membership in memberships if membership.created_at > created_at_after
            ]

        self._apply_ordering(memberships, order_by=order_by)

        return self.page(memberships, limit, offset)

    async def list_async(
        self,
        *,
        organization_id: str,
        order_by: str | None = None,
        user_id: Iterable[str] | None = None,
        email_address: Iterable[str] | None = None,
        phone_number: Iterable[str] | None = None,
        username: Iterable[str] | None = None,
        web3_wallet: Iterable[str] | None = None,
        role: Iterable[str] | None = None,
        query: str | None = None,
        email_address_query: str | None = None,
        phone_number_query: str | None = None,
        username_query: str | None = None,
        name_query: str | None = None,
        last_active_at_before: int | None = None,
        last_active_at_after: int | None = None,
        created_at_before: int | None = None,
        created_at_after: int | None = None,
        limit: int | None = DEFAULT_LIST_LIMIT,
        offset: int | None = 0,
        retries: OptionalNullable[utils.RetryConfig] = UNSET,
        server_url: str | None = None,
        timeout_ms: int | None = None,
        http_headers: Mapping[str, str] | None = None,
    ) -> models.OrganizationMemberships:
        """Async version of list."""

        _ = retries, server_url, timeout_ms, http_headers

        return self.list(
            organization_id=organization_id,
            order_by=order_by,
            user_id=user_id,
            email_address=email_address,
            phone_number=phone_number,
            username=username,
            web3_wallet=web3_wallet,
            role=role,
            query=query,
            email_address_query=email_address_query,
            phone_number_query=phone_number_query,
            username_query=username_query,
            name_query=name_query,
            last_active_at_before=last_active_at_before,
            last_active_at_after=last_active_at_after,
            created_at_before=created_at_before,
            created_at_after=created_at_after,
            limit=limit,
            offset=offset,
        )

    def update(
        self,
        *,
        organization_id: str,
        user_id: str,
        role: str,
        retries: OptionalNullable[utils.RetryConfig] = UNSET,
        server_url: str | None = None,
        timeout_ms: int | None = None,
        http_headers: Mapping[str, str] | None = None,
    ) -> models.OrganizationMembership:
        """Update a membership role."""

        _ = retries, server_url, timeout_ms, http_headers

        membership = self.get_stored_or_error(organization_id, user_id)
        updated = membership.model_copy(
            update={"role": role, "updated_at": clerk_milliseconds(datetime.now())}
        )

        self._memberships[
            MEMBERSHIP_KEY_TEMPLATE.format(organization_id=organization_id, user_id=user_id)
        ] = updated

        return self.present(updated)

    def update_metadata(
        self,
        *,
        organization_id: str,
        user_id: str,
        public_metadata: Mapping[str, Any] | None = None,
        private_metadata: Mapping[str, Any] | None = None,
        retries: OptionalNullable[utils.RetryConfig] = UNSET,
        server_url: str | None = None,
        timeout_ms: int | None = None,
        http_headers: Mapping[str, str] | None = None,
    ) -> models.OrganizationMembership:
        """Merge metadata into a membership."""

        _ = retries, server_url, timeout_ms, http_headers

        membership = self.get_stored_or_error(organization_id, user_id)
        updated = membership.model_copy(
            update={
                "public_metadata": {**(membership.public_metadata or {}), **(public_metadata or {})},
                "private_metadata": {
                    **(membership.private_metadata or {}),
                    **(private_metadata or {}),
                },
            }
        )
        self._memberships[
            MEMBERSHIP_KEY_TEMPLATE.format(organization_id=organization_id, user_id=user_id)
        ] = updated

        return self.present(updated)

    async def update_async(
        self,
        *,
        organization_id: str,
        user_id: str,
        role: str,
        retries: OptionalNullable[utils.RetryConfig] = UNSET,
        server_url: str | None = None,
        timeout_ms: int | None = None,
        http_headers: Mapping[str, str] | None = None,
    ) -> models.OrganizationMembership:
        """Async version of update."""

        return self.update(
            organization_id=organization_id,
            user_id=user_id,
            role=role,
            retries=retries,
            server_url=server_url,
            timeout_ms=timeout_ms,
            http_headers=http_headers,
        )

    async def update_metadata_async(
        self,
        *,
        organization_id: str,
        user_id: str,
        public_metadata: Mapping[str, Any] | None = None,
        private_metadata: Mapping[str, Any] | None = None,
        retries: OptionalNullable[utils.RetryConfig] = UNSET,
        server_url: str | None = None,
        timeout_ms: int | None = None,
        http_headers: Mapping[str, str] | None = None,
    ) -> models.OrganizationMembership:
        """Async version of update_metadata."""

        return self.update_metadata(
            organization_id=organization_id,
            user_id=user_id,
            public_metadata=public_metadata,
            private_metadata=private_metadata,
            retries=retries,
            server_url=server_url,
            timeout_ms=timeout_ms,
            http_headers=http_headers,
        )

    def delete(
        self,
        *,
        organization_id: str,
        user_id: str,
        retries: OptionalNullable[utils.RetryConfig] = UNSET,
        server_url: str | None = None,
        timeout_ms: int | None = None,
        http_headers: Mapping[str, str] | None = None,
    ) -> models.OrganizationMembership:
        """Delete a membership."""

        _ = retries, server_url, timeout_ms, http_headers

        deleted = self.present(self.get_stored_or_error(organization_id, user_id))

        self._memberships.pop(
            MEMBERSHIP_KEY_TEMPLATE.format(organization_id=organization_id, user_id=user_id)
        )

        return deleted

    async def delete_async(
        self,
        *,
        organization_id: str,
        user_id: str,
        retries: OptionalNullable[utils.RetryConfig] = UNSET,
        server_url: str | None = None,
        timeout_ms: int | None = None,
        http_headers: Mapping[str, str] | None = None,
    ) -> models.OrganizationMembership:
        """Async version of delete."""

        return self.delete(
            organization_id=organization_id,
            user_id=user_id,
            retries=retries,
            server_url=server_url,
            timeout_ms=timeout_ms,
            http_headers=http_headers,
        )
