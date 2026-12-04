from typing import Any

from clerk_backend_api import models
from pydantic import BaseModel, Field


class MockOrganization(BaseModel):
    """Represents a Clerk Organization."""

    object: str = "organization"
    id: str
    name: str = ""
    slug: str = ""
    image_url: str = ""
    has_image: bool = False
    created_by: str | None = None
    public_metadata: dict[str, Any] = Field(default_factory=dict)
    private_metadata: dict[str, Any] = Field(default_factory=dict)
    max_allowed_memberships: int = 0
    admin_delete_enabled: bool = False
    self_serve_sso_enabled: bool = False
    self_serve_directory_sync_enabled: bool = False
    created_at: int = 0
    updated_at: int = 0
    members_count: int | None = None
    missing_member_with_elevated_permissions: bool | None = None
    pending_invitations_count: int | None = None
    last_active_at: int | None = None
    role_set_key: str | None = None


class MockOrganizationMembership(BaseModel):
    """Represents a user's membership in an organization."""

    object: str = "organization_membership"
    id: str
    role: str = "org:member"
    role_name: str = ""
    permissions: list[str] = Field(default_factory=list)
    organization: MockOrganization | None = None
    organization_id: str
    user_id: str
    public_user_data: models.OrganizationMembershipPublicUserData | None = None
    public_metadata: dict | None = None
    private_metadata: dict | None = None
    created_at: int = 0
    updated_at: int = 0


class MockOrganizationMembershipsResponse(BaseModel):
    """Response from get_organization_memberships_async."""

    data: list[MockOrganizationMembership] = Field(default_factory=list)
    total_count: int = 0


class MockOrganizationsResponse(BaseModel):
    """Response from organizations.list."""

    data: list[MockOrganization] = Field(default_factory=list)
    total_count: int = 0
