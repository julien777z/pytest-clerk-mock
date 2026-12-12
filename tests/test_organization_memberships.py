from http import HTTPStatus

import pytest
from clerk_backend_api import Clerk
from clerk_backend_api.models import ClerkErrors

from pytest_clerk_mock import MockClerkClient
from pytest_clerk_mock.models.errors import ClerkErrorCode
from tests.models.metadata import MetadataMergeCase
from tests.test_cases import METADATA_MERGE_CASES


class TestOrganizationMembershipsCreate:
    """Tests for creating organization memberships."""

    def test_create_membership(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """Create membership returns membership with provided values."""

        mock_clerk.organizations.add("org_123")
        mock_clerk.users.add("user_456")

        membership = clerk.organization_memberships.create(
            organization_id="org_123",
            user_id="user_456",
            role="org:member",
        )

        assert membership.id.startswith("orgmem_")
        assert membership.organization.id == "org_123"
        assert membership.public_user_data.user_id == "user_456"
        assert membership.role == "org:member"

    @pytest.mark.parametrize(
        ("organization_id", "user_id"),
        (("org_missing", "user_456"), ("org_123", "user_missing")),
        ids=("unknown_organization", "unknown_user"),
    )
    def test_create_for_unknown_record_is_not_found(
        self, mock_clerk: MockClerkClient, clerk: Clerk, organization_id: str, user_id: str
    ) -> None:
        """A membership naming an organization or a user the mock does not hold is Clerk's 404."""

        mock_clerk.organizations.add("org_123")
        mock_clerk.users.add("user_456")

        with pytest.raises(ClerkErrors) as error:
            clerk.organization_memberships.create(
                organization_id=organization_id, user_id=user_id, role="org:member"
            )

        assert error.value.raw_response.status_code == HTTPStatus.NOT_FOUND
        assert error.value.data.errors[0].code == ClerkErrorCode.RESOURCE_NOT_FOUND

    def test_membership_shows_the_organization_and_member_as_they_stand(
        self, mock_clerk: MockClerkClient, clerk: Clerk
    ) -> None:
        """A membership read after a rename shows the new organization name and the member's details."""

        mock_clerk.organizations.add("org_123", name="Before")
        mock_clerk.users.add("user_456", email_address=["member@example.test"], first_name="Member")

        clerk.organization_memberships.create(
            organization_id="org_123", user_id="user_456", role="org:member"
        )

        clerk.organizations.update(organization_id="org_123", name="After")

        membership = clerk.organization_memberships.list(organization_id="org_123").data[0]

        assert membership.organization.name == "After"
        assert membership.public_user_data.first_name == "Member"
        assert membership.public_user_data.identifier == "member@example.test"

    def test_create_membership_with_metadata(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """Create membership with metadata stores metadata correctly."""

        mock_clerk.organizations.add("org_123")
        mock_clerk.users.add("user_456")

        membership = clerk.organization_memberships.create(
            organization_id="org_123",
            user_id="user_456",
            role="org:admin",
            public_metadata={"department": "engineering"},
            private_metadata={"salary_band": "L5"},
        )

        assert membership.public_metadata == {"department": "engineering"}
        assert membership.private_metadata == {"salary_band": "L5"}

    def test_create_membership_with_custom_role(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """Create membership with custom role."""

        mock_clerk.organizations.add("org_123")
        mock_clerk.users.add("user_456")

        membership = clerk.organization_memberships.create(
            organization_id="org_123",
            user_id="user_456",
            role="org:billing_admin",
        )

        assert membership.role == "org:billing_admin"

    async def test_create_async(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """Async create works like sync version."""

        mock_clerk.organizations.add("org_async")
        mock_clerk.users.add("user_async")

        membership = await clerk.organization_memberships.create_async(
            organization_id="org_async",
            user_id="user_async",
            role="org:member",
        )

        assert membership.id.startswith("orgmem_")
        assert membership.organization.id == "org_async"
        assert membership.public_user_data.user_id == "user_async"


class TestOrganizationMembershipsUpdateMetadata:
    """Tests for merging organization membership metadata."""

    @pytest.mark.parametrize("field", ["public_metadata", "private_metadata"])
    @pytest.mark.parametrize("case", METADATA_MERGE_CASES, ids=lambda case: case.name)
    def test_update_metadata_deep_merges(
        self, mock_clerk: MockClerkClient, clerk: Clerk, field: str, case: MetadataMergeCase
    ) -> None:
        """Updating membership metadata deep-merges it and deletes keys set to null."""

        mock_clerk.organizations.add("org_123")
        mock_clerk.users.add("user_456")

        clerk.organization_memberships.create(
            organization_id="org_123", user_id="user_456", role="org:member", **{field: case.stored}
        )

        updated = clerk.organization_memberships.update_metadata(
            organization_id="org_123", user_id="user_456", **{field: case.update}
        )

        stored = clerk.organization_memberships.list(organization_id="org_123").data[0]

        assert getattr(updated, field) == case.expected
        assert getattr(stored, field) == case.expected


class TestOrganizationMembershipsDelete:
    """Tests for deleting organization memberships."""

    def test_delete_membership(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """Delete removes membership and returns it."""

        mock_clerk.organizations.add("org_123")
        mock_clerk.users.add("user_456")

        clerk.organization_memberships.create(
            organization_id="org_123",
            user_id="user_456",
            role="org:member",
        )

        deleted = clerk.organization_memberships.delete(
            organization_id="org_123",
            user_id="user_456",
        )

        assert deleted is not None
        assert deleted.organization.id == "org_123"
        assert deleted.public_user_data.user_id == "user_456"

    def test_delete_nonexistent_raises(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """Delete nonexistent membership raises ClerkErrors."""

        with pytest.raises(ClerkErrors):
            clerk.organization_memberships.delete(
                organization_id="org_nonexistent",
                user_id="user_nonexistent",
            )

    async def test_delete_async(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """Async delete works like sync version."""

        mock_clerk.organizations.add("org_async")
        mock_clerk.users.add("user_async")

        await clerk.organization_memberships.create_async(
            organization_id="org_async",
            user_id="user_async",
            role="org:member",
        )

        deleted = await clerk.organization_memberships.delete_async(
            organization_id="org_async",
            user_id="user_async",
        )

        assert deleted is not None
        assert deleted.organization.id == "org_async"


class TestOrganizationMembershipsList:
    """Tests for listing organization memberships."""

    def test_list_filters_by_organization_and_user(
        self,
        mock_clerk: MockClerkClient,
        clerk: Clerk,
    ) -> None:
        """List returns memberships matching organization and user filters."""

        mock_clerk.organizations.add("org_1")

        for member_id in ("user_1", "user_2"):
            mock_clerk.users.add(member_id)

        mock_clerk.organizations.add("org_2")

        clerk.organization_memberships.create(
            organization_id="org_1",
            user_id="user_1",
            role="org:member",
        )

        clerk.organization_memberships.create(
            organization_id="org_1",
            user_id="user_2",
            role="org:admin",
        )

        clerk.organization_memberships.create(
            organization_id="org_2",
            user_id="user_1",
            role="org:member",
        )

        memberships = clerk.organization_memberships.list(
            organization_id="org_1",
            user_id=["user_2"],
            limit=10,
            offset=0,
        )

        assert memberships.total_count == 1
        assert len(memberships.data) == 1
        assert memberships.data[0].organization.id == "org_1"
        assert memberships.data[0].public_user_data.user_id == "user_2"
        assert memberships.data[0].role == "org:admin"

    def test_list_applies_pagination(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """List applies offset and limit while preserving total_count."""

        mock_clerk.organizations.add("org_page")

        for member_id in ("user_1", "user_2", "user_3"):
            mock_clerk.users.add(member_id)

        clerk.organization_memberships.create(
            organization_id="org_page",
            user_id="user_1",
            role="org:member",
        )

        clerk.organization_memberships.create(
            organization_id="org_page",
            user_id="user_2",
            role="org:member",
        )

        clerk.organization_memberships.create(
            organization_id="org_page",
            user_id="user_3",
            role="org:member",
        )

        memberships = clerk.organization_memberships.list(
            organization_id="org_page",
            limit=1,
            offset=1,
        )

        assert memberships.total_count == 3
        assert len(memberships.data) == 1
        assert memberships.data[0].organization.id == "org_page"
        assert memberships.data[0].public_user_data.user_id == "user_2"

    def test_list_supports_user_id_include_exclude(
        self,
        mock_clerk: MockClerkClient,
        clerk: Clerk,
    ) -> None:
        """List supports include and exclude semantics for user_id."""

        mock_clerk.organizations.add("org_filter")

        for member_id in ("user_1", "user_2", "user_3"):
            mock_clerk.users.add(member_id)

        clerk.organization_memberships.create(
            organization_id="org_filter",
            user_id="user_1",
            role="org:member",
        )

        clerk.organization_memberships.create(
            organization_id="org_filter",
            user_id="user_2",
            role="org:member",
        )

        clerk.organization_memberships.create(
            organization_id="org_filter",
            user_id="user_3",
            role="org:member",
        )

        memberships = clerk.organization_memberships.list(
            organization_id="org_filter",
            user_id=["+user_1", "+user_2", "-user_2"],
            limit=10,
            offset=0,
        )

        assert memberships.total_count == 1
        assert len(memberships.data) == 1
        assert memberships.data[0].public_user_data.user_id == "user_1"

    def test_list_user_id_filter_handles_one_shot_iterable(
        self,
        mock_clerk: MockClerkClient,
        clerk: Clerk,
    ) -> None:
        """List materializes a one-shot user_id iterable before its multiple filter passes."""

        mock_clerk.organizations.add("org_gen")

        for member_id in ("user_1", "user_2", "user_3", "user_4"):
            mock_clerk.users.add(member_id)

        for user_id in ("user_1", "user_2", "user_3", "user_4"):
            clerk.organization_memberships.create(
                organization_id="org_gen",
                user_id=user_id,
                role="org:member",
            )

        user_id_generator = (value for value in ("user_1", "+user_2", "-user_3"))
        memberships = clerk.organization_memberships.list(
            organization_id="org_gen",
            user_id=user_id_generator,
            limit=10,
            offset=0,
        )

        returned_user_ids = {membership.public_user_data.user_id for membership in memberships.data}

        assert memberships.total_count == 2
        assert returned_user_ids == {"user_1", "user_2"}

    def test_list_user_id_empty_generator_leaves_results_unfiltered(
        self,
        mock_clerk: MockClerkClient,
        clerk: Clerk,
    ) -> None:
        """An empty user_id generator leaves memberships unfiltered instead of returning none."""

        mock_clerk.organizations.add("org_empty_uid")

        for member_id in ("user_1", "user_2"):
            mock_clerk.users.add(member_id)

        for user_id in ("user_1", "user_2"):
            clerk.organization_memberships.create(
                organization_id="org_empty_uid",
                user_id=user_id,
                role="org:member",
            )

        memberships = clerk.organization_memberships.list(
            organization_id="org_empty_uid",
            user_id=(value for value in ()),
            limit=10,
            offset=0,
        )

        assert memberships.total_count == 2
        assert {membership.public_user_data.user_id for membership in memberships.data} == {
            "user_1",
            "user_2",
        }

    def test_list_role_empty_generator_leaves_results_unfiltered(
        self,
        mock_clerk: MockClerkClient,
        clerk: Clerk,
    ) -> None:
        """An empty role generator leaves memberships unfiltered instead of returning none."""

        mock_clerk.organizations.add("org_empty_role")

        for member_id in ("user_1", "user_2"):
            mock_clerk.users.add(member_id)

        clerk.organization_memberships.create(
            organization_id="org_empty_role",
            user_id="user_1",
            role="org:member",
        )

        clerk.organization_memberships.create(
            organization_id="org_empty_role",
            user_id="user_2",
            role="org:admin",
        )

        memberships = clerk.organization_memberships.list(
            organization_id="org_empty_role",
            role=(value for value in ()),
            limit=10,
            offset=0,
        )

        assert memberships.total_count == 2

    def test_list_role_nonempty_generator_filters_correctly(
        self,
        mock_clerk: MockClerkClient,
        clerk: Clerk,
    ) -> None:
        """A one-shot role generator filters memberships correctly."""

        mock_clerk.organizations.add("org_gen_role")

        for member_id in ("user_1", "user_2"):
            mock_clerk.users.add(member_id)

        clerk.organization_memberships.create(
            organization_id="org_gen_role",
            user_id="user_1",
            role="org:member",
        )

        clerk.organization_memberships.create(
            organization_id="org_gen_role",
            user_id="user_2",
            role="org:admin",
        )

        memberships = clerk.organization_memberships.list(
            organization_id="org_gen_role",
            role=(value for value in ("org:admin",)),
            limit=10,
            offset=0,
        )

        assert memberships.total_count == 1
        assert memberships.data[0].public_user_data.user_id == "user_2"
        assert memberships.data[0].role == "org:admin"

    def test_list_filters_by_role(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """List supports filtering by role."""

        mock_clerk.organizations.add("org_roles")

        for member_id in ("user_1", "user_2"):
            mock_clerk.users.add(member_id)

        clerk.organization_memberships.create(
            organization_id="org_roles",
            user_id="user_1",
            role="org:member",
        )

        clerk.organization_memberships.create(
            organization_id="org_roles",
            user_id="user_2",
            role="org:admin",
        )

        memberships = clerk.organization_memberships.list(
            organization_id="org_roles",
            role=["org:admin"],
            limit=10,
            offset=0,
        )

        assert memberships.total_count == 1
        assert len(memberships.data) == 1
        assert memberships.data[0].public_user_data.user_id == "user_2"
        assert memberships.data[0].role == "org:admin"

    async def test_list_async(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """Async list returns memberships matching filters."""

        mock_clerk.organizations.add("org_async")

        for member_id in ("user_1", "user_2"):
            mock_clerk.users.add(member_id)

        mock_clerk.organizations.add("org_other")

        await clerk.organization_memberships.create_async(
            organization_id="org_async",
            user_id="user_1",
            role="org:member",
        )

        await clerk.organization_memberships.create_async(
            organization_id="org_async",
            user_id="user_2",
            role="org:admin",
        )

        await clerk.organization_memberships.create_async(
            organization_id="org_other",
            user_id="user_1",
            role="org:member",
        )

        memberships = await clerk.organization_memberships.list_async(
            organization_id="org_async",
            user_id=["user_1"],
            limit=1,
            offset=0,
        )

        assert memberships.total_count == 1
        assert len(memberships.data) == 1
        assert memberships.data[0].organization.id == "org_async"
        assert memberships.data[0].public_user_data.user_id == "user_1"

    async def test_list_async_accepts_extended_clerk_parameters(
        self,
        mock_clerk: MockClerkClient,
        clerk: Clerk,
    ) -> None:
        """Async list accepts Clerk SDK optional parameters without failing."""

        mock_clerk.organizations.add("org_extended")

        for member_id in ("user_a", "user_b"):
            mock_clerk.users.add(member_id)

        await clerk.organization_memberships.create_async(
            organization_id="org_extended",
            user_id="user_a",
            role="org:member",
        )

        await clerk.organization_memberships.create_async(
            organization_id="org_extended",
            user_id="user_b",
            role="org:admin",
        )

        memberships = await clerk.organization_memberships.list_async(
            organization_id="org_extended",
            order_by="-created_at",
            user_id=["user_a", "user_b"],
            email_address=["hello@example.com"],
            phone_number=["+15551234567"],
            username=["cool_user"],
            web3_wallet=["0xabc"],
            role=["org:member", "org:admin"],
            query="user",
            email_address_query="hello",
            phone_number_query="555",
            username_query="cool",
            name_query="hello",
            last_active_at_before=9_999_999_999_999,
            last_active_at_after=0,
            created_at_before=9_999_999_999_999,
            created_at_after=0,
            limit=10,
            offset=0,
            retries=None,
            server_url="https://api.clerk.com/v1",
            timeout_ms=3_000,
            http_headers={"x-test-header": "1"},
        )

        assert memberships.total_count == 0
        assert memberships.data == []


class TestFixtureIsolation:
    """Tests that fixture resets between tests."""

    def test_fixture_isolation_first(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """First test creates a membership."""

        mock_clerk.organizations.add("org_isolation")
        mock_clerk.users.add("user_isolation")

        clerk.organization_memberships.create(
            organization_id="org_isolation",
            user_id="user_isolation",
            role="org:member",
        )

        deleted = clerk.organization_memberships.delete(
            organization_id="org_isolation",
            user_id="user_isolation",
        )

        assert deleted is not None

    def test_fixture_isolation_second(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """Second test sees empty store."""

        with pytest.raises(ClerkErrors):
            clerk.organization_memberships.delete(
                organization_id="org_isolation",
                user_id="user_isolation",
            )
