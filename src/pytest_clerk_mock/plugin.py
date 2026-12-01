from collections.abc import Callable, Generator

import pytest

from pytest_clerk_mock.client import MockClerkClient

MockClerkFixture = Callable[[], Generator[MockClerkClient, None, None]]


def create_mock_clerk_fixture(
    default_user_id: str | None = "user_test_owner",
    default_org_id: str | None = "org_test_123",
    default_org_role: str = "org:admin",
    autouse: bool = False,
) -> MockClerkFixture:
    """Create a configured `mock_clerk` fixture."""

    @pytest.fixture(autouse=autouse)
    def custom_mock_clerk() -> Generator[MockClerkClient, None, None]:
        """Provide a mock Clerk client whose transport serves the Clerk Backend API."""

        client = MockClerkClient(
            default_user_id=default_user_id,
            default_org_id=default_org_id,
            default_org_role=default_org_role,
        )

        yield client

        client.reset()

    return custom_mock_clerk


mock_clerk = create_mock_clerk_fixture()
