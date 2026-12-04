from http import HTTPStatus

import pytest
from clerk_backend_api import Clerk
from clerk_backend_api.models import (
    ClerkErrors,
    CreateInvitationRequestBody,
    InvitationStatus,
    ListInvitationsQueryParamStatus,
    RequestBody,
)

from pytest_clerk_mock.client import MockClerkClient


class TestInvitations:
    """Test that invitations are sent, listed and revoked."""

    async def test_bulk_invitations_are_listed(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """Test that invitations sent one by one and in bulk all list as pending."""

        clerk.invitations.create(
            request=CreateInvitationRequestBody(
                email_address="first@example.test", public_metadata={"plan": "pro"}
            )
        )

        await clerk.invitations.bulk_create_async(
            request=[
                RequestBody(email_address="second@example.test"),
                RequestBody(email_address="third@example.test"),
            ]
        )

        pending = clerk.invitations.list(
            status=ListInvitationsQueryParamStatus.PENDING, order_by="created_at"
        )

        assert [invitation.email_address for invitation in pending] == [
            "first@example.test",
            "second@example.test",
            "third@example.test",
        ]

        assert mock_clerk.invitations.issued[0].public_metadata == {"plan": "pro"}

    def test_revoked_invitation_leaves_the_pending_list(self, clerk: Clerk) -> None:
        """Test that a revoked invitation is reported revoked and no longer pending."""

        invitation = clerk.invitations.create(
            request=CreateInvitationRequestBody(email_address="revoked@example.test")
        )

        revoked = clerk.invitations.revoke(invitation_id=invitation.id)

        assert revoked.status.value == InvitationStatus.REVOKED.value
        assert clerk.invitations.list(status=ListInvitationsQueryParamStatus.PENDING) == []
        assert clerk.invitations.list(query="revoked")[0].status is InvitationStatus.REVOKED

    def test_list_filters_by_email_address(self, clerk: Clerk) -> None:
        """Test that listing by email addresses returns only the invitations sent to them."""

        clerk.invitations.create(request=CreateInvitationRequestBody(email_address="first@example.test"))
        second = clerk.invitations.create(
            request=CreateInvitationRequestBody(email_address="second@example.test")
        )

        assert [
            invitation.id for invitation in clerk.invitations.list(email_address=["second@example.test"])
        ] == [second.id]

    def test_deleted_invitation_is_gone(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """Test that a revoked invitation can be deleted, after which it is no longer found."""

        invitation = clerk.invitations.create(
            request=CreateInvitationRequestBody(email_address="erased@example.test")
        )

        clerk.invitations.revoke(invitation_id=invitation.id)

        deleted = clerk.invitations.delete(invitation_id=invitation.id)

        assert deleted.deleted is True
        assert mock_clerk.invitations.issued == []

        with pytest.raises(ClerkErrors) as error:
            clerk.invitations.delete(invitation_id=invitation.id)

        assert error.value.raw_response.status_code == HTTPStatus.NOT_FOUND
