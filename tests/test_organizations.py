from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from clerk_backend_api import Clerk, models
from clerk_backend_api.models import Action, ClerkErrors

from pytest_clerk_mock import (
    MockClerkClient,
    MockOrganization,
)
from pytest_clerk_mock.models.errors import ClerkErrorCode
from pytest_clerk_mock.services import organizations as organizations_service
from pytest_clerk_mock.utils import clerk_milliseconds
from tests.models.metadata import MetadataMergeCase
from tests.test_cases import METADATA_MERGE_CASES

CREATED_AT_MS = 1773273600000
REASSIGNED_AT = datetime(2100, 1, 1, tzinfo=UTC)


def _assert_resource_not_found(exc: ClerkErrors, *, organization_id: str) -> None:
    """Assert ClerkErrors contains a resource_not_found organization error."""

    errors = exc.data.errors
    assert len(errors) == 1
    assert errors[0].code == ClerkErrorCode.RESOURCE_NOT_FOUND
    assert errors[0].message == f"Organization not found: {organization_id}"


class TestOrganizationAdd:
    """Tests for adding organizations."""

    def test_add_organization(self, mock_clerk: MockClerkClient) -> None:
        """Add creates organization with provided values."""

        org = mock_clerk.organizations.add("org_123", name="Test Org", slug="test-org")

        assert org.id == "org_123"
        assert org.name == "Test Org"
        assert org.slug == "test-org"

    def test_add_returns_mock_organization(self, mock_clerk: MockClerkClient) -> None:
        """Add returns a MockOrganization instance."""

        org = mock_clerk.organizations.add("org_type_test", name="Type Test")

        assert isinstance(org, MockOrganization)

    def test_add_with_defaults(self, mock_clerk: MockClerkClient) -> None:
        """Add uses empty strings for optional fields."""

        org = mock_clerk.organizations.add("org_defaults")

        assert org.id == "org_defaults"
        assert org.name == ""
        assert org.slug == ""


class TestOrganizationCreate:
    """Tests for creating organizations."""

    def test_create_organization(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """Test that create generates an organization id and stores Clerk-style fields."""

        org = clerk.organizations.create(
            request=models.CreateOrganizationRequestBody(
                name="Created Org",
                created_by="user_creator",
                slug="created-org",
                public_metadata={"team": "platform"},
                private_metadata={"from_test": "e2e"},
                max_allowed_memberships=25,
            )
        )

        assert org.id.startswith("org_")
        assert org.name == "Created Org"
        assert org.created_by == "user_creator"
        assert org.slug == "created-org"
        assert org.public_metadata == {"team": "platform"}
        assert org.private_metadata == {"from_test": "e2e"}
        assert org.max_allowed_memberships == 25
        assert org.created_at == 0

    def test_create_organization_with_created_at(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """Test that create stores a provided created_at timestamp."""

        org = clerk.organizations.create(
            request=models.CreateOrganizationRequestBody(
                name="Created Org", created_at="2026-03-12T00:00:00Z"
            )
        )

        stored = clerk.organizations.get(organization_id=org.id)

        assert stored.created_at == CREATED_AT_MS

    def test_rejects_date_only_created_at(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """A created_at that is not an RFC3339 timestamp raises ClerkErrors and stores no organization."""

        with pytest.raises(ClerkErrors) as exc_info:
            clerk.organizations.create(
                request=models.CreateOrganizationRequestBody(name="Created Org", created_at="2026-03-12")
            )

        errors = exc_info.value.data.errors
        assert len(errors) == 1
        assert errors[0].code == ClerkErrorCode.INVALID_FORMAT
        assert clerk.organizations.list().total_count == 0

    async def test_create_async_with_request(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """Test that create_async accepts the Clerk-style request payload used in app tests."""

        org = await clerk.organizations.create_async(
            request=models.CreateOrganizationRequestBody(
                name="Async Org",
                created_by="user_async_creator",
                slug="async-org",
                public_metadata={"team": "backend"},
                private_metadata={"from_test": "e2e"},
            )
        )

        stored = clerk.organizations.get(organization_id=org.id)

        assert stored.id.startswith("org_")
        assert stored.name == "Async Org"
        assert stored.created_by == "user_async_creator"
        assert stored.slug == "async-org"
        assert stored.public_metadata == {"team": "backend"}
        assert stored.private_metadata == {"from_test": "e2e"}

    async def test_create_async_with_full_request_payload(
        self, mock_clerk: MockClerkClient, clerk: Clerk
    ) -> None:
        """Test that create_async accepts the full supported request payload."""

        org = await clerk.organizations.create_async(
            request=models.CreateOrganizationRequestBody(
                name="Request Org",
                created_by="user_request_creator",
                slug="request-org",
                public_metadata={"team": "platform"},
                private_metadata={"source": "object"},
                max_allowed_memberships=10,
                created_at="2026-03-12T00:00:00Z",
            )
        )

        stored = clerk.organizations.get(organization_id=org.id)

        assert stored.id.startswith("org_")
        assert stored.name == "Request Org"
        assert stored.created_by == "user_request_creator"
        assert stored.slug == "request-org"
        assert stored.public_metadata == {"team": "platform"}
        assert stored.private_metadata == {"source": "object"}
        assert stored.max_allowed_memberships == 10
        assert stored.created_at == CREATED_AT_MS


class TestOrganizationGet:
    """Tests for getting organizations."""

    def test_get_organization(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """Get returns the added organization."""

        mock_clerk.organizations.add("org_123", name="Test Org")

        retrieved = clerk.organizations.get(organization_id="org_123")

        assert retrieved.id == "org_123"
        assert retrieved.name == "Test Org"

    def test_get_not_found(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """Nonexistent organization raises ClerkErrors."""

        with pytest.raises(ClerkErrors) as exc_info:
            clerk.organizations.get(organization_id="org_nonexistent")

        _assert_resource_not_found(exc_info.value, organization_id="org_nonexistent")

    async def test_get_async(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """Async get returns added organization."""

        mock_clerk.organizations.add("org_async_test", name="Async Org")

        org = await clerk.organizations.get_async(organization_id="org_async_test")

        assert org.id == "org_async_test"
        assert org.name == "Async Org"


class TestOrganizationUpdate:
    """Tests for updating organizations."""

    def test_stores_admin_delete_enabled(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """Test that letting admins delete the organization is stored."""

        organization = clerk.organizations.create(request=models.CreateOrganizationRequestBody(name="Acme"))

        clerk.organizations.update(organization_id=organization.id, admin_delete_enabled=True)

        assert clerk.organizations.get(organization_id=organization.id).admin_delete_enabled is True

    def test_enables_self_serve_features(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """Test that the self-serve SSO and directory sync switches are stored."""

        organization = clerk.organizations.create(request=models.CreateOrganizationRequestBody(name="Acme"))

        updated = clerk.organizations.update(
            organization_id=organization.id,
            self_serve_sso_enabled=True,
            self_serve_directory_sync_enabled=True,
        )

        assert organization.self_serve_sso_enabled is False
        assert updated.self_serve_sso_enabled is True
        assert (
            clerk.organizations.get(organization_id=organization.id).self_serve_directory_sync_enabled is True
        )

    def test_role_set_change_reassigns_mapped_roles(
        self, mock_clerk: MockClerkClient, clerk: Clerk, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Test that a new role set moves members holding a mapped role to its destination role."""

        organization = clerk.organizations.create(request=models.CreateOrganizationRequestBody(name="Acme"))
        member = clerk.users.create(email_address=["member@example.test"])
        admin = clerk.users.create(email_address=["admin@example.test"])

        clerk.organization_memberships.create(
            organization_id=organization.id, user_id=member.id, role="org:member"
        )

        clerk.organization_memberships.create(
            organization_id=organization.id, user_id=admin.id, role="org:admin"
        )

        monkeypatch.setattr(organizations_service, "datetime", SimpleNamespace(now=lambda: REASSIGNED_AT))

        clerk.organizations.update(
            organization_id=organization.id,
            role_set_key="role_set_support",
            reassignment_mappings={"org:member": "org:viewer"},
        )

        memberships = {
            item.public_user_data.user_id: item
            for item in clerk.organization_memberships.list(organization_id=organization.id).data
        }

        assert {user_id: item.role for user_id, item in memberships.items()} == {
            member.id: "org:viewer",
            admin.id: "org:admin",
        }

        assert memberships[member.id].updated_at == clerk_milliseconds(REASSIGNED_AT)
        assert memberships[admin.id].updated_at == memberships[admin.id].created_at

    @pytest.mark.parametrize("field", ["public_metadata", "private_metadata"])
    @pytest.mark.parametrize("case", METADATA_MERGE_CASES, ids=lambda case: case.name)
    def test_merge_metadata_deep_merges(
        self, mock_clerk: MockClerkClient, clerk: Clerk, field: str, case: MetadataMergeCase
    ) -> None:
        """Test that merging metadata deep-merges it and deletes keys set to null."""

        organization = clerk.organizations.create(
            request=models.CreateOrganizationRequestBody(name="Acme", **{field: case.stored})
        )

        updated = clerk.organizations.merge_metadata(organization_id=organization.id, **{field: case.update})

        assert getattr(updated, field) == case.expected
        assert getattr(clerk.organizations.get(organization_id=organization.id), field) == case.expected


class TestOrganizationDelete:
    """Tests for deleting organizations."""

    def test_recreated_organization_has_no_memberships(
        self, mock_clerk: MockClerkClient, clerk: Clerk
    ) -> None:
        """Test that an organization recreated under a deleted one's ID brings back none of its members."""

        user = clerk.users.create(email_address=["member@example.test"])

        mock_clerk.organizations.add("org_recreated", name="Acme")
        clerk.organization_memberships.create(
            organization_id="org_recreated", user_id=user.id, role="org:member"
        )

        clerk.organizations.delete(organization_id="org_recreated")
        mock_clerk.organizations.add("org_recreated", name="Acme")

        memberships = clerk.organization_memberships.list(organization_id="org_recreated")

        assert memberships.total_count == 0
        assert clerk.users.get_organization_memberships(user_id=user.id).total_count == 0


class TestOrganizationReset:
    """Tests for resetting organizations."""

    def test_reset_clears_organizations(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """Reset removes all organizations."""

        mock_clerk.organizations.add("org_1", name="Org 1")
        mock_clerk.organizations.add("org_2", name="Org 2")

        mock_clerk.organizations.reset()

        with pytest.raises(ClerkErrors):
            clerk.organizations.get(organization_id="org_1")

        with pytest.raises(ClerkErrors):
            clerk.organizations.get(organization_id="org_2")

    def test_reset_clears_memberships(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """Test that reset removes the memberships of every organization."""

        mock_clerk.organizations.add("org_1")
        mock_clerk.users.add("user_1")

        clerk.organization_memberships.create(organization_id="org_1", user_id="user_1", role="org:member")

        mock_clerk.organizations.reset()
        mock_clerk.organizations.add("org_1")

        assert clerk.users.get_organization_memberships(user_id="user_1").total_count == 0
        assert clerk.organization_memberships.list(organization_id="org_1").total_count == 0


class TestOrganizationListIterableFilters:
    """Tests that list filters normalize one-shot iterables safely."""

    def test_list_organization_id_empty_generator_leaves_results_unfiltered(
        self,
        mock_clerk: MockClerkClient,
        clerk: Clerk,
    ) -> None:
        """An empty organization_id generator leaves organizations unfiltered."""

        mock_clerk.organizations.add("org_a", name="Org A")
        mock_clerk.organizations.add("org_b", name="Org B")

        result = clerk.organizations.list(
            organization_id=(value for value in ()),
            limit=10,
            offset=0,
        )

        assert result.total_count == 2
        assert {organization.id for organization in result.data} == {"org_a", "org_b"}

    def test_list_organization_id_nonempty_generator_filters_correctly(
        self,
        mock_clerk: MockClerkClient,
        clerk: Clerk,
    ) -> None:
        """A one-shot organization_id generator filters organizations correctly."""

        mock_clerk.organizations.add("org_a", name="Org A")
        mock_clerk.organizations.add("org_b", name="Org B")

        result = clerk.organizations.list(
            organization_id=(value for value in ("org_a",)),
            limit=10,
            offset=0,
        )

        assert result.total_count == 1
        assert result.data[0].id == "org_a"


class TestOrganizationBillingCredit:
    """Tests for organization billing-credit endpoints."""

    def test_adjust_billing_credit_balance_uses_ledger_discriminator(
        self,
        mock_clerk: MockClerkClient,
        clerk: Clerk,
    ) -> None:
        """Adjusting credit returns a ledger with the SDK object discriminator."""

        mock_clerk.organizations.add("org_credit", name="Credit Org")

        ledger = clerk.organizations.adjust_billing_credit_balance(
            organization_id="org_credit",
            amount=250,
            action=Action.INCREASE,
            idempotency_key="idem_org_1",
        )

        assert ledger.object == "commerce_credit_ledger"
        assert ledger.payer_id == "org_credit"
        assert ledger.amount.amount == 250

    def test_get_billing_credit_balance_uses_balance_discriminator(
        self,
        mock_clerk: MockClerkClient,
        clerk: Clerk,
    ) -> None:
        """Reading credit returns a balance with the SDK object discriminator."""

        mock_clerk.organizations.add("org_credit_2", name="Credit Org 2")

        balance = clerk.organizations.get_billing_credit_balance(
            organization_id="org_credit_2",
        )

        assert balance.object == "commerce_credit_balance"
