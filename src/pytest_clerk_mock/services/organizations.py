from __future__ import annotations

from datetime import datetime
from typing import Any, Final, Iterable, Mapping

from clerk_backend_api import models
from clerk_backend_api.types import UNSET, OptionalNullable

from pytest_clerk_mock.interfaces.organization_requests import MetadataDict
from pytest_clerk_mock.models.organization import (
    MockOrganization,
    MockOrganizationMembership,
    MockOrganizationsResponse,
)
from pytest_clerk_mock.utils import (
    build_commerce_credit_balance_response,
    build_commerce_credit_ledger_response,
    build_commerce_subscription,
    clerk_milliseconds,
    create_clerk_not_found_error,
    generate_clerk_id,
    get_request_value,
    resolve_optional_nullable,
    resolve_rfc3339_epoch_ms,
)

DEFAULT_MAX_ALLOWED_MEMBERSHIPS: Final[int] = 0
DEFAULT_CURRENCY: Final[str] = "usd"


def _resolve_metadata(
    metadata: OptionalNullable[MetadataDict] | None,
) -> dict[str, object] | None:
    """Convert request metadata into stored dict values."""

    resolved_metadata = resolve_optional_nullable(metadata) if metadata is not None else None
    if resolved_metadata is None:
        return None

    return dict(resolved_metadata)


def _build_organization_with_logo(
    organization: MockOrganization,
    *,
    image_url: str,
) -> models.OrganizationWithLogo:
    """Build an OrganizationWithLogo payload from a stored mock organization."""

    return models.OrganizationWithLogo.model_validate(
        {
            "object": "organization",
            "id": organization.id,
            "name": organization.name,
            "slug": organization.slug,
            "image_url": image_url,
            "has_image": bool(image_url),
            "max_allowed_memberships": organization.max_allowed_memberships,
            "admin_delete_enabled": False,
            "public_metadata": organization.public_metadata,
            "created_at": organization.created_at,
            "updated_at": organization.updated_at,
            "private_metadata": organization.private_metadata,
            "created_by": organization.created_by,
            "last_active_at": 0,
            "logo_url": image_url or None,
        }
    )


class MockOrganizationsClient:
    """Mock implementation of Clerk's Organizations API."""

    def __init__(self) -> None:
        self._organizations: dict[str, MockOrganization] = {}
        self.stored_memberships: dict[tuple[str, str], MockOrganizationMembership] = {}

    def reset(self) -> None:
        """Clear all stored organizations and their memberships."""

        self._organizations.clear()
        self.remove_memberships()

    def find_membership(self, organization_id: str, user_id: str) -> MockOrganizationMembership | None:
        """Return the stored membership of a user in an organization."""

        return self.stored_memberships.get((organization_id, user_id))

    def list_memberships(
        self, organization_id: str | None = None, user_id: str | None = None
    ) -> list[MockOrganizationMembership]:
        """Return the stored memberships matching an organization and a user, oldest first."""

        return [
            membership
            for membership in self.stored_memberships.values()
            if (organization_id is None or membership.organization_id == organization_id)
            and (user_id is None or membership.user_id == user_id)
        ]

    def store_membership(self, membership: MockOrganizationMembership) -> None:
        """Store a membership, replacing the one the same user holds in the same organization."""

        self.stored_memberships[(membership.organization_id, membership.user_id)] = membership

    def remove_memberships(self, organization_id: str | None = None, user_id: str | None = None) -> None:
        """Remove the stored memberships matching an organization and a user."""

        for membership in self.list_memberships(organization_id, user_id):
            del self.stored_memberships[(membership.organization_id, membership.user_id)]

    def get_or_error(self, organization_id: str) -> MockOrganization:
        """Return a stored organization or raise the Clerk not-found error."""

        if organization_id not in self._organizations:
            raise create_clerk_not_found_error(resource="Organization", identifier=organization_id)

        return self._organizations[organization_id]

    def find(self, organization_id: str) -> MockOrganization | None:
        """Return a stored organization."""

        return self._organizations.get(organization_id)

    def add(
        self,
        org_id: str,
        name: str = "",
        slug: str = "",
    ) -> MockOrganization:
        """Register a mock organization."""

        org = self._store_organization(
            org_id=org_id,
            name=name,
            slug=slug,
        )

        return org

    def _store_organization(
        self,
        *,
        org_id: str,
        name: str = "",
        slug: str = "",
        created_by: str | None = None,
        public_metadata: dict[str, object] | None = None,
        private_metadata: dict[str, object] | None = None,
        max_allowed_memberships: int = DEFAULT_MAX_ALLOWED_MEMBERSHIPS,
        created_at: int | None = None,
    ) -> MockOrganization:
        """Persist a mock organization."""

        org = MockOrganization(
            id=org_id,
            name=name,
            slug=slug,
            created_by=created_by,
            public_metadata=public_metadata or {},
            private_metadata=private_metadata or {},
            max_allowed_memberships=max_allowed_memberships,
            created_at=created_at if created_at is not None else 0,
        )
        self._organizations[org_id] = org

        return org

    def create(
        self,
        *,
        request: (
            models.CreateOrganizationRequestBody | models.CreateOrganizationRequestBodyTypedDict | None
        ) = None,
    ) -> models.Organization:
        """Create a new organization using Clerk-style request payloads."""

        request_payload = request or {"name": ""}
        resolved_name = get_request_value(request_payload, "name")
        resolved_created_by = resolve_optional_nullable(
            get_request_value(request_payload, "created_by", UNSET)
        )
        resolved_slug = resolve_optional_nullable(get_request_value(request_payload, "slug", UNSET)) or ""
        resolved_public_metadata = _resolve_metadata(
            get_request_value(request_payload, "public_metadata", UNSET)
        )
        resolved_private_metadata = _resolve_metadata(
            get_request_value(request_payload, "private_metadata", UNSET)
        )
        resolved_created_at = resolve_rfc3339_epoch_ms(
            get_request_value(request_payload, "created_at", UNSET),
            field="created_at",
        )

        resolved_max_allowed_memberships = resolve_optional_nullable(
            get_request_value(request_payload, "max_allowed_memberships", UNSET)
        )

        return self._store_organization(
            org_id=generate_clerk_id("org"),
            name=resolved_name,
            slug=resolved_slug,
            created_by=resolved_created_by,
            public_metadata=resolved_public_metadata,
            private_metadata=resolved_private_metadata,
            max_allowed_memberships=(
                resolved_max_allowed_memberships
                if resolved_max_allowed_memberships is not None
                else DEFAULT_MAX_ALLOWED_MEMBERSHIPS
            ),
            created_at=resolved_created_at,
        )

    def get(
        self,
        *,
        organization_id: str,
        include_members_count: bool | None = None,
        include_missing_member_with_elevated_permissions: bool | None = None,
    ) -> models.Organization:
        """Get an organization by ID."""

        _ = include_members_count, include_missing_member_with_elevated_permissions

        return self.get_or_error(organization_id)

    def list(
        self,
        *,
        include_members_count: bool | None = None,
        include_missing_member_with_elevated_permissions: bool | None = None,
        query: str | None = None,
        user_id: Iterable[str] | None = None,
        organization_id: Iterable[str] | None = None,
        order_by: str | None = "-created_at",
        limit: int | None = 10,
        offset: int | None = 0,
    ) -> models.Organizations:
        """List organizations with Clerk-style filters."""

        user_id = list(user_id) if user_id is not None else None
        organization_id = list(organization_id) if organization_id is not None else None

        _ = include_members_count, include_missing_member_with_elevated_permissions, user_id
        organizations = list(self._organizations.values())

        if query:
            query_lower = query.lower()
            organizations = [
                organization
                for organization in organizations
                if query_lower in organization.name.lower()
                or query_lower in organization.slug.lower()
                or query_lower in organization.id.lower()
            ]

        if organization_id:
            organization_id_set = set(organization_id)
            organizations = [
                organization for organization in organizations if organization.id in organization_id_set
            ]

        resolved_order_by = order_by or "-created_at"
        reverse = resolved_order_by.startswith("-")
        sort_key = resolved_order_by.lstrip("-+")

        if sort_key == "created_at":
            organizations.sort(key=lambda organization: organization.created_at, reverse=reverse)
        elif sort_key == "updated_at":
            organizations.sort(key=lambda organization: organization.updated_at, reverse=reverse)
        elif sort_key == "name":
            organizations.sort(key=lambda organization: organization.name.lower(), reverse=reverse)

        total_count = len(organizations)
        resolved_offset = offset or 0
        resolved_limit = limit or 10
        organizations = organizations[resolved_offset : resolved_offset + resolved_limit]

        return MockOrganizationsResponse(data=organizations, total_count=total_count)

    def update(
        self,
        *,
        organization_id: str,
        name: OptionalNullable[str] = UNSET,
        slug: OptionalNullable[str] = UNSET,
        max_allowed_memberships: OptionalNullable[int] = UNSET,
        admin_delete_enabled: OptionalNullable[bool] = UNSET,
        self_serve_sso_enabled: OptionalNullable[bool] = UNSET,
        self_serve_directory_sync_enabled: OptionalNullable[bool] = UNSET,
        created_at: OptionalNullable[str] = UNSET,
        role_set_key: OptionalNullable[str] = UNSET,
        reassignment_mappings: OptionalNullable[Mapping[str, str]] = UNSET,
    ) -> models.Organization:
        """Update an organization by ID."""

        _ = created_at
        organization = self.get(
            organization_id=organization_id,
        )

        resolved_role_set_key = resolve_optional_nullable(role_set_key)
        update_data = {
            "name": resolve_optional_nullable(name),
            "slug": resolve_optional_nullable(slug),
            "max_allowed_memberships": resolve_optional_nullable(max_allowed_memberships),
            "admin_delete_enabled": resolve_optional_nullable(admin_delete_enabled),
            "self_serve_sso_enabled": resolve_optional_nullable(self_serve_sso_enabled),
            "self_serve_directory_sync_enabled": resolve_optional_nullable(self_serve_directory_sync_enabled),
            "role_set_key": resolved_role_set_key,
        }
        update_data = {key: value for key, value in update_data.items() if value is not None}
        updated_organization = organization.model_copy(update=update_data)
        self._organizations[organization_id] = updated_organization

        if resolved_role_set_key not in (None, organization.role_set_key):
            mappings = resolve_optional_nullable(reassignment_mappings) or {}
            reassigned_at = clerk_milliseconds(datetime.now())

            for membership in self.list_memberships(organization_id):
                if membership.role in mappings:
                    self.store_membership(
                        membership.model_copy(
                            update={"role": mappings[membership.role], "updated_at": reassigned_at}
                        )
                    )

        return updated_organization

    def delete(
        self,
        *,
        organization_id: str,
    ) -> models.DeletedObject:
        """Delete an organization by ID."""

        organization = self.get(
            organization_id=organization_id,
        )

        self._organizations.pop(organization_id)
        self.remove_memberships(organization_id=organization_id)

        return models.DeletedObject(
            object="organization",
            deleted=True,
            id=organization.id,
            slug=organization.slug,
        )

    def delete_logo(
        self,
        *,
        organization_id: str,
    ) -> models.Organization:
        """Delete an organization's logo."""

        organization = self.get_or_error(organization_id)
        updated_organization = organization.model_copy(update={"image_url": "", "has_image": False})
        self._organizations[organization_id] = updated_organization

        return updated_organization

    def get_billing_subscription(
        self,
        *,
        organization_id: str,
    ) -> models.CommerceSubscription:
        """Return a placeholder billing subscription for an organization."""

        self.get_or_error(organization_id)

        return build_commerce_subscription(payer_id=organization_id)

    def merge_metadata(
        self,
        *,
        organization_id: str,
        public_metadata: Mapping[str, Any] | None = None,
        private_metadata: Mapping[str, Any] | None = None,
    ) -> models.Organization:
        """Merge metadata into an organization."""

        organization = self.get_or_error(organization_id)
        updated_organization = organization.model_copy(
            update={
                "public_metadata": {**organization.public_metadata, **(public_metadata or {})},
                "private_metadata": {**organization.private_metadata, **(private_metadata or {})},
            }
        )
        self._organizations[organization_id] = updated_organization

        return updated_organization

    def upload_logo(
        self,
        *,
        organization_id: str,
        file: models.UploadOrganizationLogoFile | models.UploadOrganizationLogoFileTypedDict,
        uploader_user_id: str | None = None,
    ) -> models.OrganizationWithLogo:
        """Return an OrganizationWithLogo payload for the uploaded logo."""

        _ = uploader_user_id
        organization = self.get_or_error(organization_id)
        image_name = get_request_value(file, "name") or "organization-logo"
        image_url = f"https://img.clerk.mock/{organization_id}/{image_name}"
        self._organizations[organization_id] = organization.model_copy(
            update={"image_url": image_url, "has_image": True}
        )
        organization = self._organizations[organization_id]

        return _build_organization_with_logo(organization, image_url=image_url)

    def adjust_billing_credit_balance(
        self,
        *,
        organization_id: str,
        amount: int,
        action: models.Action,
        idempotency_key: str,
        currency: str | None = None,
        note: str | None = None,
    ) -> models.CommerceCreditLedgerResponse:
        """Adjust an organization's billing credit balance."""

        _ = action, idempotency_key, note
        self.get_or_error(organization_id)

        return build_commerce_credit_ledger_response(
            payer_id=organization_id,
            amount=amount,
            currency=currency or DEFAULT_CURRENCY,
        )

    def get_billing_credit_balance(
        self,
        *,
        organization_id: str,
    ) -> models.CommerceCreditBalanceResponse:
        """Return a placeholder billing credit balance for an organization."""

        self.get_or_error(organization_id)

        return build_commerce_credit_balance_response()

    def replace_metadata(
        self,
        *,
        organization_id: str,
        public_metadata: Mapping[str, Any] | None = None,
        private_metadata: Mapping[str, Any] | None = None,
    ) -> models.Organization:
        """Replace metadata on an organization."""

        organization = self.get_or_error(organization_id)
        update_data: dict[str, Any] = {}

        if public_metadata is not None:
            update_data["public_metadata"] = dict(public_metadata)

        if private_metadata is not None:
            update_data["private_metadata"] = dict(private_metadata)

        updated_organization = organization.model_copy(update=update_data)
        self._organizations[organization_id] = updated_organization

        return updated_organization
