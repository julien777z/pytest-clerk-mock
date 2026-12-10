from datetime import UTC, datetime, timedelta
from http import HTTPStatus

import pytest
from clerk_backend_api import Clerk
from clerk_backend_api.models import (
    Action,
    BiometricCredentialStatus,
    ClerkErrors,
    CreateOrganizationRequestBody,
    CreateSessionRequestBody,
    GetUserListRequest,
    GetUsersCountRequest,
    SDKError,
    Status,
    User,
    VerificationAdminVerificationStatus,
    VerificationStrategy,
)
from clerk_backend_api.types import UNSET, OptionalNullable

from pytest_clerk_mock.client import MockClerkClient
from pytest_clerk_mock.models.errors import ClerkErrorCode
from tests.fixtures.sdk import SDK_DEPRECATION_MESSAGE
from tests.models.metadata import MetadataMergeCase
from tests.test_cases import METADATA_MERGE_CASES

SIGNED_UP_DAYS_AGO = timedelta(days=3)
INVALID_LEGAL_ACCEPTED_AT_VALUES = (
    "2012-10-20",
    "2012-10-20T07:15:20",
    "2012-10-20 07:15:20Z",
    "2012-13-20T07:15:20Z",
    "not-a-timestamp",
)


def assert_invalid_format(exc: ClerkErrors) -> None:
    """Assert ClerkErrors contains a single form_param_format_invalid error."""

    errors = exc.data.errors
    assert len(errors) == 1
    assert errors[0].code == ClerkErrorCode.INVALID_FORMAT


def _assert_resource_not_found(exc: ClerkErrors, *, user_id: str | None = None) -> None:
    """Assert ClerkErrors contains a single resource_not_found error."""

    errors = exc.data.errors
    assert len(errors) == 1
    assert errors[0].code == ClerkErrorCode.RESOURCE_NOT_FOUND

    if user_id is not None:
        assert errors[0].message == f"User not found: {user_id}"


class TestUserCreate:
    """Tests for user creation."""

    def test_create_user_with_email(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """Create a user with email sets primary email."""

        user = clerk.users.create(
            email_address=["test@example.com"],
            first_name="John",
            last_name="Doe",
        )

        assert user.id.startswith("user_")
        assert user.first_name == "John"
        assert user.last_name == "Doe"
        assert len(user.email_addresses) == 1
        assert user.email_addresses[0].email_address == "test@example.com"
        assert user.email_addresses[0].verification.status == VerificationAdminVerificationStatus.VERIFIED
        assert user.email_addresses[0].verification.strategy == VerificationStrategy.ADMIN
        assert user.primary_email_address_id == user.email_addresses[0].id

    def test_create_user_with_multiple_emails(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """First email becomes primary when multiple provided."""

        user = clerk.users.create(
            email_address=["primary@example.com", "secondary@example.com"],
        )

        assert len(user.email_addresses) == 2
        assert user.primary_email_address_id == user.email_addresses[0].id

    def test_create_user_with_phone(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """Create a user with phone sets primary phone."""

        user = clerk.users.create(
            phone_number=["+15551234567"],
        )

        assert len(user.phone_numbers) == 1
        assert user.phone_numbers[0].phone_number == "+15551234567"
        assert user.primary_phone_number_id == user.phone_numbers[0].id

    def test_create_user_with_username(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """Create a user with username."""

        user = clerk.users.create(
            username="johndoe",
            first_name="John",
        )

        assert user.username == "johndoe"

    def test_create_user_with_password(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """Password sets password_enabled to True."""

        user = clerk.users.create(
            email_address=["test@example.com"],
            password="secretpassword123",
        )

        assert user.password_enabled is True

    def test_create_user_with_metadata(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """Create a user with all metadata types."""

        user = clerk.users.create(
            email_address=["test@example.com"],
            public_metadata={"role": "admin"},
            private_metadata={"internal_id": "123"},
            unsafe_metadata={"preferences": {"theme": "dark"}},
        )

        assert user.public_metadata == {"role": "admin"}
        assert user.private_metadata == {"internal_id": "123"}
        assert user.unsafe_metadata == {"preferences": {"theme": "dark"}}

    @pytest.mark.parametrize("enabled", [True, False])
    def test_keeps_self_service_flags(self, mock_clerk: MockClerkClient, clerk: Clerk, enabled: bool) -> None:
        """Test that the delete-self and create-organization flags read back as created."""

        user = clerk.users.create(delete_self_enabled=enabled, create_organization_enabled=enabled)
        stored = clerk.users.get(user_id=user.id)

        assert stored.delete_self_enabled is enabled
        assert stored.create_organization_enabled is enabled

    def test_create_user_with_external_id(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """Create a user with external ID."""

        user = clerk.users.create(
            email_address=["test@example.com"],
            external_id="ext_123",
        )

        assert user.external_id == "ext_123"

    def test_create_user_duplicate_email_raises(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """Duplicate email raises ClerkErrors with form_identifier_exists code."""

        clerk.users.create(email_address=["test@example.com"])

        with pytest.raises(ClerkErrors) as exc_info:
            clerk.users.create(email_address=["test@example.com"])

        errors = exc_info.value.data.errors
        assert len(errors) == 1
        assert errors[0].code == ClerkErrorCode.IDENTIFIER_EXISTS

    @pytest.mark.parametrize(
        ("legal_accepted_at", "expected"),
        [
            (UNSET, None),
            (None, None),
            ("2012-10-20T07:15:20.902Z", 1350717320902),
            ("2012-10-20T07:15:20Z", 1350717320000),
            ("2012-10-20T09:15:20.902+02:00", 1350717320902),
            ("2012-10-20T07:15:20.902999Z", 1350717320902),
        ],
    )
    def test_stores_legal_accepted_at_as_epoch_ms(
        self,
        mock_clerk: MockClerkClient,
        clerk: Clerk,
        legal_accepted_at: OptionalNullable[str],
        expected: int | None,
    ) -> None:
        """RFC3339 legal_accepted_at is stored as epoch milliseconds, like the Clerk User model."""

        user = clerk.users.create(
            email_address=["test@example.com"],
            legal_accepted_at=legal_accepted_at,
        )

        assert user.legal_accepted_at == expected
        assert clerk.users.get(user_id=user.id).legal_accepted_at == expected

    @pytest.mark.parametrize("legal_accepted_at", INVALID_LEGAL_ACCEPTED_AT_VALUES)
    def test_rejects_invalid_legal_accepted_at(
        self,
        mock_clerk: MockClerkClient,
        clerk: Clerk,
        legal_accepted_at: str,
    ) -> None:
        """A non-RFC3339 legal_accepted_at raises ClerkErrors and creates no user."""

        with pytest.raises(ClerkErrors) as exc_info:
            clerk.users.create(
                email_address=["test@example.com"],
                legal_accepted_at=legal_accepted_at,
            )

        assert_invalid_format(exc_info.value)

        assert clerk.users.count().total_count == 0
        assert clerk.users.create(email_address=["test@example.com"]).id.startswith("user_")

    def test_imported_user_keeps_its_sign_up_time(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """Test that a user created with a past created_at holds it and lists as created before now."""

        signed_up_at = datetime.now(UTC) - SIGNED_UP_DAYS_AGO
        signed_up_ms = int(signed_up_at.timestamp() * 1000)

        imported = clerk.users.create(
            email_address=["imported@example.test"], created_at=signed_up_at.isoformat()
        )

        clerk.users.create(email_address=["recent@example.test"])
        listed = clerk.users.list(request=GetUserListRequest(created_at_before=signed_up_ms + 1))

        assert imported.created_at == signed_up_ms
        assert [user.id for user in listed] == [imported.id]

    def test_create_user_with_timezone(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """Test that a user's IANA timezone is stored and read back."""

        user = clerk.users.create(email_address=["zone@example.test"], timezone="Europe/Paris")

        assert clerk.users.get(user_id=user.id).timezone == "Europe/Paris"

    def test_create_user_duplicate_email_case_insensitive(
        self, mock_clerk: MockClerkClient, clerk: Clerk
    ) -> None:
        """Email uniqueness check is case insensitive."""

        clerk.users.create(email_address=["test@example.com"])

        with pytest.raises(ClerkErrors):
            clerk.users.create(email_address=["TEST@EXAMPLE.COM"])


class TestUserAdd:
    """Tests for storing a user under a chosen ID."""

    def test_added_user_reads_back_through_the_sdk(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """An added user keeps its ID, a verified primary email and its legal acceptance time."""

        added = mock_clerk.users.add(
            "user_chosen",
            email_address=["chosen@example.test"],
            first_name="Chosen",
            legal_accepted_at="2012-10-20T07:15:20.902Z",
        )

        user = clerk.users.get(user_id="user_chosen")

        assert isinstance(added, User)
        assert user.first_name == "Chosen"
        assert user.primary_email_address_id == user.email_addresses[0].id
        assert user.email_addresses[0].verification.status == VerificationAdminVerificationStatus.VERIFIED
        assert user.legal_accepted_at == 1350717320902

    def test_added_user_keeps_its_created_at(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """Test that a user seeded with created_at reads back created at that time through the SDK."""

        mock_clerk.users.add("user_chosen", created_at="2012-10-20T07:15:20.902Z")

        assert clerk.users.get(user_id="user_chosen").created_at == 1350717320902

    def test_add_existing_id_raises(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """Adding a user under an ID already taken refuses the seeding call."""

        mock_clerk.users.add("user_chosen")

        with pytest.raises(ValueError, match="user_chosen"):
            mock_clerk.users.add("user_chosen")


class TestUserOrganizationMemberships:
    """Tests for reading a user's organization memberships."""

    async def test_memberships_read_from_the_memberships_service(
        self, mock_clerk: MockClerkClient, clerk: Clerk
    ) -> None:
        """A user's memberships, the instance's and the organization filter all read one store."""

        mock_clerk.users.add("user_member")
        mock_clerk.users.add("user_outsider")

        for organization_id, role in (("org_first", "org:admin"), ("org_second", "org:member")):
            mock_clerk.organizations.add(organization_id)
            mock_clerk.organization_memberships.create(
                organization_id=organization_id, user_id="user_member", role=role
            )

        memberships = await clerk.users.get_organization_memberships_async(user_id="user_member")
        members = clerk.users.list(request=GetUserListRequest(organization_id=["org_first"]))

        assert [(membership.organization.id, membership.role) for membership in memberships.data] == [
            ("org_first", "org:admin"),
            ("org_second", "org:member"),
        ]

        assert clerk.users.get_instance_organization_memberships().total_count == 2
        assert [user.id for user in members] == ["user_member"]

    def test_user_without_memberships_has_none(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """A user outside every organization has no memberships."""

        mock_clerk.users.add("user_alone")

        memberships = clerk.users.get_organization_memberships(user_id="user_alone")

        assert memberships.total_count == 0
        assert memberships.data == []

    def test_deleted_user_leaves_its_organizations(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """Deleting a user removes its memberships."""

        mock_clerk.users.add("user_leaving")
        mock_clerk.organizations.add("org_kept")
        mock_clerk.organization_memberships.create(
            organization_id="org_kept", user_id="user_leaving", role="org:member"
        )

        clerk.users.delete(user_id="user_leaving")

        assert clerk.organization_memberships.list(organization_id="org_kept").total_count == 0


class TestUserGet:
    """Tests for getting users by ID."""

    def test_get_user(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """Get user returns the created user."""

        created = clerk.users.create(
            email_address=["test@example.com"],
            first_name="John",
        )

        fetched = clerk.users.get(user_id=created.id)

        assert fetched.id == created.id
        assert fetched.first_name == "John"
        assert fetched.email_addresses[0].email_address == "test@example.com"

    def test_get_user_not_found(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """Nonexistent user raises ClerkErrors with resource_not_found code."""

        with pytest.raises(ClerkErrors) as exc_info:
            clerk.users.get(user_id="user_nonexistent")

        _assert_resource_not_found(exc_info.value, user_id="user_nonexistent")


class TestUserList:
    """Tests for listing users with filters."""

    def test_list_empty(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """Empty store returns empty list."""

        users = clerk.users.list()

        assert users == []

    def test_list_all_users(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """List without filters returns all users."""

        clerk.users.create(email_address=["user1@example.com"])
        clerk.users.create(email_address=["user2@example.com"])
        clerk.users.create(email_address=["user3@example.com"])

        users = clerk.users.list()

        assert len(users) == 3

    def test_list_filter_by_email(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """Filter by email returns matching users."""

        clerk.users.create(email_address=["user1@example.com"])
        user2 = clerk.users.create(email_address=["user2@example.com"])
        clerk.users.create(email_address=["user3@example.com"])

        users = clerk.users.list(request=GetUserListRequest(email_address=["user2@example.com"]))

        assert len(users) == 1
        assert users[0].id == user2.id

    def test_list_filter_by_external_id(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """Filter by external_id returns matching users."""

        clerk.users.create(email_address=["user1@example.com"], external_id="ext_1")
        user2 = clerk.users.create(email_address=["user2@example.com"], external_id="ext_2")

        users = clerk.users.list(request=GetUserListRequest(external_id=["ext_2"]))

        assert len(users) == 1
        assert users[0].id == user2.id

    def test_list_filter_by_username(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """Filter by username returns matching users."""

        clerk.users.create(username="alice")
        bob = clerk.users.create(username="bob")

        users = clerk.users.list(request=GetUserListRequest(username=["bob"]))

        assert len(users) == 1
        assert users[0].id == bob.id

    def test_list_filter_by_query(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """Query searches name and email fields."""

        clerk.users.create(email_address=["alice@example.com"], first_name="Alice")
        bob = clerk.users.create(email_address=["bob@example.com"], first_name="Bob")

        users = clerk.users.list(request=GetUserListRequest(query="bob"))

        assert len(users) == 1
        assert users[0].id == bob.id

    def test_list_with_limit(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """Limit restricts number of returned users."""

        for i in range(5):
            clerk.users.create(email_address=[f"user{i}@example.com"])

        users = clerk.users.list(request=GetUserListRequest(limit=2))

        assert len(users) == 2

    def test_list_with_offset(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """Offset skips the first N users."""

        for i in range(5):
            clerk.users.create(email_address=[f"user{i}@example.com"])

        users = clerk.users.list(request=GetUserListRequest(limit=10, offset=3))

        assert len(users) == 2

    @pytest.mark.usefixtures("users_for_ordering")
    @pytest.mark.parametrize("prefix", ["", "+", "-"])
    @pytest.mark.parametrize(
        ("field", "ascending"),
        [
            ("created_at", ["user_a", "user_b", "user_c", "user_d"]),
            ("first_name", ["user_b", "user_c", "user_a", "user_d"]),
            ("last_name", ["user_a", "user_c", "user_b", "user_d"]),
            ("username", ["user_c", "user_a", "user_b", "user_d"]),
            ("email_address", ["user_c", "user_b", "user_a", "user_d"]),
            ("phone_number", ["user_b", "user_a", "user_c", "user_d"]),
        ],
    )
    def test_list_orders_by_field(
        self, mock_clerk: MockClerkClient, clerk: Clerk, prefix: str, field: str, ascending: list[str]
    ) -> None:
        """Ordering is ascending without a prefix or with `+`, descending with `-`, nulls last ascending."""

        users = clerk.users.list(request=GetUserListRequest(order_by=f"{prefix}{field}"))

        expected = list(reversed(ascending)) if prefix == "-" else ascending

        assert [user.id for user in users] == expected

    @pytest.mark.usefixtures("users_for_ordering")
    def test_list_orders_newest_first_by_default(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """Without order_by, users list newest first."""

        users = clerk.users.list()

        assert [user.id for user in users] == ["user_d", "user_c", "user_b", "user_a"]


class TestUserUpdate:
    """Tests for updating users."""

    def test_update_first_name(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """Update persists first_name change."""

        user = clerk.users.create(
            email_address=["test@example.com"],
            first_name="John",
        )

        updated = clerk.users.update(user_id=user.id, first_name="Jane")

        assert updated.first_name == "Jane"
        assert clerk.users.get(user_id=user.id).first_name == "Jane"

    def test_update_multiple_fields(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """Multiple fields can be updated at once."""

        user = clerk.users.create(
            email_address=["test@example.com"],
            first_name="John",
            last_name="Doe",
        )

        updated = clerk.users.update(
            user_id=user.id,
            first_name="Jane",
            last_name="Smith",
            username="janesmith",
        )

        assert updated.first_name == "Jane"
        assert updated.last_name == "Smith"
        assert updated.username == "janesmith"

    @pytest.mark.parametrize("field", ["public_metadata", "private_metadata", "unsafe_metadata"])
    @pytest.mark.parametrize("case", METADATA_MERGE_CASES, ids=lambda case: case.name)
    def test_update_metadata_deep_merges(
        self, mock_clerk: MockClerkClient, clerk: Clerk, field: str, case: MetadataMergeCase
    ) -> None:
        """Updating metadata deep-merges it and deletes keys set to null."""

        user = clerk.users.create(email_address=["test@example.com"], **{field: case.stored})

        updated = clerk.users.update_metadata(user_id=user.id, **{field: case.update})

        assert getattr(updated, field) == case.expected
        assert getattr(clerk.users.get(user_id=user.id), field) == case.expected

    @pytest.mark.parametrize(
        ("initial", "legal_accepted_at", "expected"),
        [
            (None, "2012-10-20T07:15:20.902Z", 1350717320902),
            ("2012-10-20T07:15:20.902Z", "2013-01-01T00:00:00+01:00", 1356994800000),
            ("2012-10-20T07:15:20.902Z", UNSET, 1350717320902),
            ("2012-10-20T07:15:20.902Z", None, 1350717320902),
        ],
    )
    def test_replaces_or_keeps_legal_accepted_at(
        self,
        mock_clerk: MockClerkClient,
        clerk: Clerk,
        initial: str | None,
        legal_accepted_at: OptionalNullable[str],
        expected: int,
    ) -> None:
        """Update stores RFC3339 legal_accepted_at as epoch milliseconds and keeps it when omitted."""

        user = clerk.users.create(email_address=["test@example.com"], legal_accepted_at=initial)

        updated = clerk.users.update(user_id=user.id, legal_accepted_at=legal_accepted_at)

        assert updated.legal_accepted_at == expected
        assert clerk.users.get(user_id=user.id).legal_accepted_at == expected

    @pytest.mark.parametrize("legal_accepted_at", INVALID_LEGAL_ACCEPTED_AT_VALUES)
    def test_rejects_invalid_legal_accepted_at(
        self,
        mock_clerk: MockClerkClient,
        clerk: Clerk,
        legal_accepted_at: str,
    ) -> None:
        """A non-RFC3339 legal_accepted_at raises ClerkErrors and leaves the user unchanged."""

        user = clerk.users.create(
            email_address=["test@example.com"],
            first_name="John",
            legal_accepted_at="2012-10-20T07:15:20.902Z",
        )

        with pytest.raises(ClerkErrors) as exc_info:
            clerk.users.update(user_id=user.id, first_name="Jane", legal_accepted_at=legal_accepted_at)

        assert_invalid_format(exc_info.value)

        stored = clerk.users.get(user_id=user.id)
        assert stored.first_name == "John"
        assert stored.legal_accepted_at == 1350717320902

    @pytest.mark.parametrize(
        ("timezone", "expected"), [("America/New_York", "America/New_York"), (None, None)]
    )
    def test_sets_or_clears_timezone(
        self, mock_clerk: MockClerkClient, clerk: Clerk, timezone: str | None, expected: str | None
    ) -> None:
        """Test that update sets a timezone and an explicit null clears it."""

        user = clerk.users.create(email_address=["zone@example.test"], timezone="Europe/Paris")

        assert clerk.users.update(user_id=user.id, timezone=timezone).timezone == expected

    def test_replaces_created_at(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """Test that update stores a new RFC3339 created_at as epoch milliseconds."""

        user = clerk.users.create(email_address=["test@example.com"])

        updated = clerk.users.update(user_id=user.id, created_at="2012-10-20T07:15:20.902Z")

        assert updated.created_at == 1350717320902

    def test_reset_client_trust_needs_password_sign_out(
        self, mock_clerk: MockClerkClient, clerk: Clerk
    ) -> None:
        """Test that resetting client trust needs a new password that signs out the user's sessions."""

        user = clerk.users.create(email_address=["trust@example.test"])
        session = clerk.sessions.create(request=CreateSessionRequestBody(user_id=user.id))

        with pytest.raises(ClerkErrors) as exc_info:
            clerk.users.update(user_id=user.id, reset_client_trust=True)

        unchanged = clerk.sessions.get(session_id=session.id).status

        reset = clerk.users.update(
            user_id=user.id,
            password="new-password-1",
            sign_out_of_other_sessions=True,
            reset_client_trust=True,
        )

        assert exc_info.value.raw_response.status_code == HTTPStatus.UNPROCESSABLE_ENTITY
        assert unchanged is Status.ACTIVE
        assert reset.password_enabled is True
        assert clerk.sessions.get(session_id=session.id).status is Status.REVOKED

    @pytest.mark.parametrize(
        ("operation", "arguments"),
        [
            ("update", {"password": "new-password-1", "sign_out_of_other_sessions": True}),
            ("remove_password", {"sign_out_of_other_sessions": True}),
            ("set_password_compromised", {"revoke_all_sessions": True}),
        ],
    )
    def test_password_changes_can_revoke_active_sessions(
        self, mock_clerk: MockClerkClient, clerk: Clerk, operation: str, arguments: dict[str, object]
    ) -> None:
        """Test that a password change asked to sign out revokes active sessions and leaves ended ones."""

        user = clerk.users.create(email_address=["signout@example.test"], password="old-password-1")
        active = clerk.sessions.create(request=CreateSessionRequestBody(user_id=user.id))
        ended = clerk.sessions.create(request=CreateSessionRequestBody(user_id=user.id))

        mock_clerk.sessions.set_status(ended.id, Status.ENDED)

        getattr(clerk.users, operation)(user_id=user.id, **arguments)

        assert clerk.sessions.get(session_id=active.id).status is Status.REVOKED
        assert clerk.sessions.get(session_id=ended.id).status is Status.ENDED

    def test_update_user_not_found(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """Update nonexistent user raises ClerkErrors."""

        with pytest.raises(ClerkErrors) as exc_info:
            clerk.users.update(user_id="user_nonexistent", first_name="Test")

        _assert_resource_not_found(exc_info.value)


class TestUserDelete:
    """Tests for deleting users."""

    def test_delete_user(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """Delete removes user from store."""

        user = clerk.users.create(email_address=["test@example.com"])

        deleted = clerk.users.delete(user_id=user.id)

        assert deleted.id == user.id
        assert deleted.deleted is True

        with pytest.raises(ClerkErrors):
            clerk.users.get(user_id=user.id)

    def test_delete_user_clears_email(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """Delete frees email for reuse."""

        user = clerk.users.create(email_address=["test@example.com"])
        clerk.users.delete(user_id=user.id)

        new_user = clerk.users.create(email_address=["test@example.com"])

        assert new_user.id != user.id

    def test_delete_user_not_found(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """Delete nonexistent user raises ClerkErrors."""

        with pytest.raises(ClerkErrors) as exc_info:
            clerk.users.delete(user_id="user_nonexistent")

        _assert_resource_not_found(exc_info.value)


class TestUserCount:
    """Tests for counting users."""

    def test_count_all(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """Count returns total number of users."""

        for i in range(5):
            clerk.users.create(email_address=[f"user{i}@example.com"])

        count = clerk.users.count()

        assert count.total_count == 5

    def test_count_with_filter(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """Count respects filters."""

        clerk.users.create(email_address=["user1@example.com"], external_id="ext_1")
        clerk.users.create(email_address=["user2@example.com"], external_id="ext_1")
        clerk.users.create(email_address=["user3@example.com"], external_id="ext_2")

        count = clerk.users.count(request=GetUsersCountRequest(external_id=["ext_1"]))

        assert count.total_count == 2

    @pytest.mark.usefixtures("users_for_ordering")
    @pytest.mark.parametrize(
        "filters",
        [
            {},
            {"email_address": ["a@example.test", "c@example.test"]},
            {"phone_number": ["+15550000001"]},
            {"username": ["alpha", "bravo"]},
            {"user_id": ["user_a", "user_d"]},
            {"query": "ba"},
            {"name_query": "al"},
            {"email_address_query": "example"},
            {"created_at_after": 1609459200000},
        ],
    )
    def test_count_matches_list_filters(
        self, mock_clerk: MockClerkClient, clerk: Clerk, filters: dict[str, object]
    ) -> None:
        """Count applies the same filters as the user list."""

        listed = clerk.users.list(request=GetUserListRequest(limit=500, **filters))

        count = clerk.users.count(request=GetUsersCountRequest(**filters))

        assert count.total_count == len(listed)

    def test_count_exceeds_list_page_size(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """Count totals every matching user, beyond the list's default page size."""

        for i in range(12):
            clerk.users.create(email_address=[f"user{i}@example.com"])

        count = clerk.users.count()

        assert count.total_count == 12


class TestFixtureIsolation:
    """Tests that fixture resets between tests."""

    def test_fixture_isolation_first(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """First test creates a user."""

        clerk.users.create(email_address=["isolation@example.com"])
        users = clerk.users.list()

        assert len(users) == 1

    def test_fixture_isolation_second(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """Second test sees empty store."""

        users = clerk.users.list()

        assert len(users) == 0


class TestAsyncAPI:
    """Tests for async API methods."""

    async def test_create_async(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """Async create works like sync version."""

        user = await clerk.users.create_async(
            email_address=["async@example.com"],
            first_name="Async",
            last_name="User",
        )

        assert user.id.startswith("user_")
        assert user.first_name == "Async"
        assert user.email_addresses[0].email_address == "async@example.com"

    async def test_get_async(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """Async get returns created user."""

        created = await clerk.users.create_async(
            email_address=["test@example.com"],
            first_name="John",
        )

        fetched = await clerk.users.get_async(user_id=created.id)

        assert fetched.id == created.id
        assert fetched.first_name == "John"

    async def test_get_async_not_found(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """Async get raises ClerkErrors for nonexistent user."""

        with pytest.raises(ClerkErrors) as exc_info:
            await clerk.users.get_async(user_id="user_nonexistent")

        _assert_resource_not_found(exc_info.value)

    async def test_list_async(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """Async list returns a list of users."""

        await clerk.users.create_async(email_address=["user1@example.com"])
        await clerk.users.create_async(email_address=["user2@example.com"])

        response = await clerk.users.list_async()

        assert len(response) == 2

    async def test_list_async_with_filter(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """Async list respects filters via request object."""

        await clerk.users.create_async(email_address=["user1@example.com"])
        user2 = await clerk.users.create_async(email_address=["user2@example.com"])

        request = GetUserListRequest(email_address=["user2@example.com"])
        response = await clerk.users.list_async(request=request)

        assert len(response) == 1
        assert response[0].id == user2.id

    async def test_update_async(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """Async update persists changes."""

        user = await clerk.users.create_async(
            email_address=["test@example.com"],
            first_name="John",
        )

        updated = await clerk.users.update_async(user_id=user.id, first_name="Jane")

        assert updated.first_name == "Jane"

    async def test_create_and_update_store_legal_accepted_at(
        self, mock_clerk: MockClerkClient, clerk: Clerk
    ) -> None:
        """Async create and update pass legal_accepted_at through as epoch milliseconds."""

        user = await clerk.users.create_async(
            email_address=["test@example.com"],
            legal_accepted_at="2012-10-20T07:15:20.902Z",
        )

        assert user.legal_accepted_at == 1350717320902

        updated = await clerk.users.update_async(
            user_id=user.id,
            legal_accepted_at="2013-01-01T00:00:00+01:00",
        )

        assert updated.legal_accepted_at == 1356994800000

    async def test_update_async_not_found(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """Async update raises ClerkErrors for nonexistent user."""

        with pytest.raises(ClerkErrors) as exc_info:
            await clerk.users.update_async(user_id="user_nonexistent", first_name="Test")

        _assert_resource_not_found(exc_info.value)

    async def test_delete_async(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """Async delete removes user."""

        user = await clerk.users.create_async(email_address=["test@example.com"])

        deleted = await clerk.users.delete_async(user_id=user.id)

        assert deleted.id == user.id
        assert deleted.deleted is True

        with pytest.raises(ClerkErrors):
            await clerk.users.get_async(user_id=user.id)

    async def test_delete_async_not_found(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """Async delete raises ClerkErrors for nonexistent user."""

        with pytest.raises(ClerkErrors) as exc_info:
            await clerk.users.delete_async(user_id="user_nonexistent")

        _assert_resource_not_found(exc_info.value)

    async def test_count_async(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """Async count returns total."""

        for i in range(3):
            await clerk.users.create_async(email_address=[f"user{i}@example.com"])

        count = await clerk.users.count_async()

        assert count.total_count == 3

    async def test_count_async_with_filter(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """Async count respects filters."""

        await clerk.users.create_async(email_address=["user1@example.com"], external_id="ext_1")
        await clerk.users.create_async(email_address=["user2@example.com"], external_id="ext_2")

        count = await clerk.users.count_async(request=GetUsersCountRequest(external_id=["ext_1"]))

        assert count.total_count == 1


class TestUserCreateIterableInputs:
    """Tests that create normalizes one-shot iterable inputs safely."""

    def test_create_email_address_accepts_one_shot_iterable(
        self,
        mock_clerk: MockClerkClient,
        clerk: Clerk,
    ) -> None:
        """Create consumes a one-shot email_address iterable without exhausting it mid-pass."""

        user = clerk.users.create(
            email_address=(value for value in ("gen@example.com",)),
        )

        assert [email.email_address for email in user.email_addresses] == ["gen@example.com"]
        assert user.primary_email_address_id is not None

    def test_create_phone_number_accepts_one_shot_iterable(
        self,
        mock_clerk: MockClerkClient,
        clerk: Clerk,
    ) -> None:
        """Create consumes a one-shot phone_number iterable without exhausting it mid-pass."""

        user = clerk.users.create(
            phone_number=(value for value in ("+15555550123",)),
        )

        assert [phone.phone_number for phone in user.phone_numbers] == ["+15555550123"]
        assert user.primary_phone_number_id is not None


class TestUserBillingCredit:
    """Tests for user billing-credit endpoints."""

    def test_adjust_billing_credit_balance_uses_ledger_discriminator(
        self,
        mock_clerk: MockClerkClient,
        clerk: Clerk,
    ) -> None:
        """Adjusting credit returns a ledger with the SDK object discriminator."""

        user = clerk.users.create(email_address=["credit@example.com"])

        ledger = clerk.users.adjust_billing_credit_balance(
            user_id=user.id,
            amount=100,
            action=Action.INCREASE,
            idempotency_key="idem_user_1",
        )

        assert ledger.object == "commerce_credit_ledger"
        assert ledger.payer_id == user.id
        assert ledger.amount.amount == 100

    def test_get_billing_credit_balance_uses_balance_discriminator(
        self,
        mock_clerk: MockClerkClient,
        clerk: Clerk,
    ) -> None:
        """Reading credit returns a balance with the SDK object discriminator."""

        user = clerk.users.create(email_address=["credit2@example.com"])

        balance = clerk.users.get_billing_credit_balance(user_id=user.id)

        assert balance.object == "commerce_credit_balance"

    async def test_adjust_billing_credit_balance_async_uses_ledger_discriminator(
        self,
        mock_clerk: MockClerkClient,
        clerk: Clerk,
    ) -> None:
        """Async credit adjustment returns a ledger with the SDK object discriminator."""

        user = await clerk.users.create_async(email_address=["credit3@example.com"])

        ledger = await clerk.users.adjust_billing_credit_balance_async(
            user_id=user.id,
            amount=-50,
            action=Action.DECREASE,
            idempotency_key="idem_user_2",
        )

        assert ledger.object == "commerce_credit_ledger"
        assert ledger.payer_id == user.id


class TestUserLockout:
    """Tests for checks that honor a user's lockout."""

    @pytest.mark.parametrize(
        ("operation", "arguments"),
        [("verify_password", {"password": "locked-password-1"}), ("verify_totp", {"code": "123456"})],
    )
    def test_refused_when_lockout_is_honored(
        self, mock_clerk: MockClerkClient, clerk: Clerk, operation: str, arguments: dict[str, str]
    ) -> None:
        """Test that a locked user's check answers 403 user_locked only when it honors lockout."""

        user = clerk.users.create(
            email_address=["locked@example.test"], password="locked-password-1", locked=True
        )

        verify = getattr(clerk.users, operation)

        verify(user_id=user.id, honor_lockout=False, **arguments)

        with pytest.raises(SDKError) as exc_info:
            verify(user_id=user.id, honor_lockout=True, **arguments)

        assert exc_info.value.status_code == HTTPStatus.FORBIDDEN
        assert ClerkErrorCode.USER_LOCKED in exc_info.value.body


class TestUserMerge:
    """Tests for merging one user into another."""

    def test_moves_the_other_users_records(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """Test that a merge moves identifiers, memberships and missing fields, then deletes the user."""

        user = clerk.users.create(email_address=["kept@example.test"], public_metadata={"plan": "pro"})
        other = clerk.users.create(
            email_address=["merged@example.test"],
            first_name="Merged",
            public_metadata={"plan": "free", "team": "core"},
        )

        organization = clerk.organizations.create(request=CreateOrganizationRequestBody(name="Acme"))
        membership = clerk.organization_memberships.create(
            organization_id=organization.id, user_id=other.id, role="org:member"
        )

        session = clerk.sessions.create(request=CreateSessionRequestBody(user_id=other.id))

        result = clerk.users.merge(user_id=user.id, from_user_id=other.id)
        stored = clerk.users.get(user_id=user.id)
        memberships = clerk.users.get_organization_memberships(user_id=user.id)

        assert result.deleted_user.id == other.id
        assert [email.email_address for email in stored.email_addresses] == [
            "kept@example.test",
            "merged@example.test",
        ]

        assert stored.primary_email_address_id == user.primary_email_address_id
        assert stored.first_name == "Merged"
        assert stored.public_metadata == {"plan": "pro", "team": "core"}
        assert [item.id for item in memberships.data] == [membership.id]
        assert clerk.sessions.get(session_id=session.id).status is Status.REVOKED
        assert (
            clerk.users.list(request=GetUserListRequest(email_address=["merged@example.test"]))[0].id
            == user.id
        )

        with pytest.raises(ClerkErrors):
            clerk.users.get(user_id=other.id)

    def test_dry_run_changes_nothing(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """Test that a dry run returns the merged user and leaves both users as they were."""

        user = clerk.users.create(email_address=["kept@example.test"])
        other = clerk.users.create(email_address=["merged@example.test"])

        result = clerk.users.merge(user_id=user.id, from_user_id=other.id, dry_run=True)

        assert len(result.user.email_addresses) == 2
        assert len(clerk.users.get(user_id=user.id).email_addresses) == 1
        assert clerk.users.get(user_id=other.id).id == other.id

    def test_refusal_lists_every_reason(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """Test that merging a banned user into itself is refused with 409 naming each reason."""

        user = clerk.users.create(email_address=["banned@example.test"], banned=True)

        with pytest.raises(ClerkErrors) as exc_info:
            clerk.users.merge(user_id=user.id, from_user_id=user.id)

        error = exc_info.value.data.errors[0]

        assert exc_info.value.raw_response.status_code == HTTPStatus.CONFLICT
        assert error.code == ClerkErrorCode.USER_MERGE_NOT_ALLOWED
        assert error.meta == {"reasons": ["user_banned", "from_user_banned", "same_user"]}


class TestUserBiometricCredentials:
    """Tests for a user's biometric credentials, also served as trusted devices."""

    def test_revoked_credential_leaves_the_list(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """Test that an enrolled credential is listed until revoked and a second revoke is not found."""

        user = clerk.users.create(email_address=["device@example.test"])
        credential = mock_clerk.users.add_biometric_credential(user.id)

        listed = clerk.users.list_biometric_credentials(user_id=user.id)
        revoked = clerk.users.revoke_biometric_credential(
            user_id=user.id, biometric_credential_id=credential.id
        )

        assert [item.id for item in listed.data] == [credential.id]
        assert revoked.status is BiometricCredentialStatus.REVOKED
        assert revoked.revoked_at is not None
        assert clerk.users.list_biometric_credentials(user_id=user.id).total_count == 0

        with pytest.raises(ClerkErrors) as exc_info:
            clerk.users.revoke_biometric_credential(user_id=user.id, biometric_credential_id=credential.id)

        assert exc_info.value.raw_response.status_code == HTTPStatus.NOT_FOUND

    def test_trusted_devices_are_the_biometric_credentials(
        self, mock_clerk: MockClerkClient, clerk: Clerk
    ) -> None:
        """Test that the deprecated trusted-device operations list and revoke the same credentials."""

        user = clerk.users.create(email_address=["device@example.test"])
        credential = mock_clerk.users.add_biometric_credential(user.id)

        with pytest.warns(DeprecationWarning, match=SDK_DEPRECATION_MESSAGE):
            devices = clerk.users.list_trusted_devices(user_id=user.id)

        with pytest.warns(DeprecationWarning, match=SDK_DEPRECATION_MESSAGE):
            clerk.users.revoke_trusted_device(user_id=user.id, trusted_device_id=credential.id)

        assert [device.id for device in devices.data] == [credential.id]
        assert clerk.users.list_biometric_credentials(user_id=user.id).data == []
