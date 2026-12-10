from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime, timedelta
from typing import Final, List

from clerk_backend_api import models
from clerk_backend_api.types import UNSET

from pytest_clerk_mock.utils import (
    ASCENDING_PREFIX,
    DESCENDING_PREFIX,
    SIGN_IN_TICKET_URL,
    clerk_milliseconds,
    create_clerk_not_found_error,
    generate_clerk_id,
    get_request_value,
    resolve_optional_nullable,
)

DEFAULT_INVITATION_LIFETIME: Final[timedelta] = timedelta(days=30)


class MockInvitationsClient:
    """Mock implementation of Clerk's Invitations API."""

    def __init__(self) -> None:
        self._invitations: dict[str, models.Invitation] = {}

    @property
    def issued(self) -> list[models.Invitation]:
        """Every invitation sent, oldest first."""

        return list(self._invitations.values())

    def reset(self) -> None:
        """Clear every invitation."""

        self._invitations.clear()

    def invite(
        self,
        request: (
            models.CreateInvitationRequestBody
            | models.CreateInvitationRequestBodyTypedDict
            | models.RequestBody
            | models.RequestBodyTypedDict
            | None
        ),
    ) -> models.Invitation:
        """Store a pending invitation for one email address."""

        created_at = datetime.now()
        lifetime = resolve_optional_nullable(get_request_value(request, "expires_in_days"))
        invitation_id = generate_clerk_id("inv")
        invitation = models.Invitation.model_validate(
            {
                "object": "invitation",
                "id": invitation_id,
                "email_address": get_request_value(request, "email_address"),
                "public_metadata": resolve_optional_nullable(
                    get_request_value(request, "public_metadata", UNSET)
                )
                or {},
                "status": "pending",
                "revoked": False,
                "url": SIGN_IN_TICKET_URL.format(token=invitation_id),
                "expires_at": clerk_milliseconds(
                    created_at
                    + (DEFAULT_INVITATION_LIFETIME if lifetime is None else timedelta(days=lifetime))
                ),
                "created_at": clerk_milliseconds(created_at),
                "updated_at": clerk_milliseconds(created_at),
            }
        )

        self._invitations[invitation.id] = invitation

        return invitation

    def create(
        self,
        *,
        request: (
            models.CreateInvitationRequestBody | models.CreateInvitationRequestBodyTypedDict | None
        ) = None,
    ) -> models.Invitation:
        """Invite an email address to sign up."""

        return self.invite(request)

    def bulk_create(
        self,
        *,
        request: Iterable[models.RequestBody] | Iterable[models.RequestBodyTypedDict] | None = None,
    ) -> List[models.Invitation]:
        """Invite several email addresses at once."""

        return [self.invite(item) for item in request or []]

    def list(
        self,
        *,
        status: models.ListInvitationsQueryParamStatus | None = None,
        query: str | None = None,
        email_address: Iterable[str] | None = None,
        order_by: str | None = "-created_at",
        paginated: bool | None = None,
        limit: int | None = 10,
        offset: int | None = 0,
    ) -> List[models.Invitation]:
        """List invitations matching a status and an email address search."""

        email_addresses = None if email_address is None else {address.lower() for address in email_address}
        sort_field = (
            (order_by or "-created_at").removeprefix(DESCENDING_PREFIX).removeprefix(ASCENDING_PREFIX)
        )

        matching = sorted(
            (
                invitation
                for invitation in self._invitations.values()
                if (status is None or invitation.status.value == status.value)
                and (email_addresses is None or invitation.email_address.lower() in email_addresses)
                and (query is None or query.lower() in invitation.email_address.lower())
            ),
            key=lambda invitation: getattr(invitation, sort_field),
            reverse=(order_by or "").startswith(DESCENDING_PREFIX),
        )

        start = offset or 0

        return matching[start : start + (limit or 10)]

    def revoke(
        self,
        *,
        invitation_id: str,
    ) -> models.InvitationRevoked:
        """Revoke a pending invitation."""

        if invitation_id not in self._invitations:
            raise create_clerk_not_found_error(resource="Invitation", identifier=invitation_id)

        revoked = self._invitations[invitation_id].model_copy(
            update={
                "status": models.InvitationStatus.REVOKED,
                "revoked": True,
                "updated_at": clerk_milliseconds(datetime.now()),
            }
        )

        self._invitations[invitation_id] = revoked

        return models.InvitationRevoked.model_validate(revoked.model_dump(by_alias=True))

    def delete(
        self,
        *,
        invitation_id: str,
    ) -> models.DeletedObject:
        """Delete an invitation of any status."""

        if self._invitations.pop(invitation_id, None) is None:
            raise create_clerk_not_found_error(resource="Invitation", identifier=invitation_id)

        return models.DeletedObject(object="invitation", id=invitation_id, deleted=True)
