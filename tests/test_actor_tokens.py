from http import HTTPStatus

import pytest
from clerk_backend_api import Clerk
from clerk_backend_api.models import (
    ActorTokenStatus,
    ClerkErrors,
    CreateActorTokenActor,
    CreateActorTokenRequestBody,
    SDKError,
)

from pytest_clerk_mock.client import MockClerkClient


class TestActorTokens:
    """Test that actor tokens let one user act as another until revoked."""

    async def test_token_is_issued_pending(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """Test that a new token is pending, names its subject and carries a sign-in URL."""

        subject = clerk.users.create(email_address=["subject@example.test"])

        issued = await clerk.actor_tokens.create_async(
            request=CreateActorTokenRequestBody(
                user_id=subject.id, actor=CreateActorTokenActor(sub="user_actor_example")
            )
        )

        assert issued.status is ActorTokenStatus.PENDING
        assert issued.user_id == subject.id
        assert issued.token is not None
        assert issued.url is not None and issued.token in issued.url
        assert [token.token for token in mock_clerk.actor_tokens.issued] == [issued.token]

    async def test_revoked_token_reports_revoked(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """Test that revoking a token marks it revoked."""

        subject = clerk.users.create(email_address=["subject@example.test"])
        issued = clerk.actor_tokens.create(
            request=CreateActorTokenRequestBody(
                user_id=subject.id, actor=CreateActorTokenActor(sub="user_actor")
            )
        )

        revoked = await clerk.actor_tokens.revoke_async(actor_token_id=issued.id)

        assert revoked.status is ActorTokenStatus.REVOKED

    def test_unknown_subject_is_refused(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """Test that a token for a user the mock does not hold is refused with Clerk's not-found status."""

        with pytest.raises(SDKError) as error:
            clerk.actor_tokens.create(
                request=CreateActorTokenRequestBody(
                    user_id="user_missing", actor=CreateActorTokenActor(sub="user_actor")
                )
            )

        assert error.value.status_code == HTTPStatus.NOT_FOUND

    def test_reset_forgets_tokens(self, mock_clerk: MockClerkClient, clerk: Clerk) -> None:
        """Test that a reset client cannot revoke a token issued before it."""

        subject = clerk.users.create(email_address=["subject@example.test"])
        issued = clerk.actor_tokens.create(
            request=CreateActorTokenRequestBody(
                user_id=subject.id, actor=CreateActorTokenActor(sub="user_actor")
            )
        )

        mock_clerk.actor_tokens.reset()

        with pytest.raises(ClerkErrors):
            clerk.actor_tokens.revoke(actor_token_id=issued.id)
