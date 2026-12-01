from typing import Any, Self

from pydantic import BaseModel, Field

from pytest_clerk_mock.models.user import MockUser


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
    created_at: int = 0
    updated_at: int = 0
    members_count: int | None = None
    missing_member_with_elevated_permissions: bool | None = None
    pending_invitations_count: int | None = None
    last_active_at: int | None = None
    role_set_key: str | None = None


class MockPublicUserData(BaseModel):
    """Public data of the user an organization membership belongs to."""

    user_id: str
    first_name: str | None = None
    last_name: str | None = None
    profile_image_url: str = ""
    image_url: str = ""
    has_image: bool = False
    identifier: str = ""
    username: str | None = None

    @classmethod
    def from_mock_user(cls, user_id: str, user: MockUser | None) -> Self:
        """Build the public data Clerk shows for a member, from the stored user when the mock holds it."""

        if user is None:
            return cls(user_id=user_id)

        return cls(
            user_id=user_id,
            first_name=user.first_name,
            last_name=user.last_name,
            profile_image_url=user.profile_image_url,
            image_url=user.image_url,
            has_image=user.has_image,
            identifier=user.email_addresses[0].email_address if user.email_addresses else "",
            username=user.username,
        )


class MockOrganizationMembership(BaseModel):
    """Represents a user's membership in an organization."""

    object: str = "organization_membership"
    id: str
    role: str = "org:member"
    role_name: str = ""
    permissions: list[str] = Field(default_factory=list)
    organization: MockOrganization | None = None
    organization_id: str | None = None
    user_id: str | None = None
    public_user_data: MockPublicUserData | None = None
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
