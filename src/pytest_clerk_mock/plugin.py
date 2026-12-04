from collections.abc import Callable, Generator

import pytest

from pytest_clerk_mock.client import MockClerkClient
from pytest_clerk_mock.clock import RetryClock
from pytest_clerk_mock.models.auth import DEFAULT_ORG_ROLE

MockClerkFixture = Callable[[pytest.MonkeyPatch], Generator[MockClerkClient, None, None]]


def create_mock_clerk_fixture(
    default_user_id: str | None = "user_test_owner",
    default_org_id: str | None = "org_test_123",
    default_org_role: str = DEFAULT_ORG_ROLE,
    autouse: bool = False,
) -> MockClerkFixture:
    """Create a configured `mock_clerk` fixture."""

    @pytest.fixture(autouse=autouse)
    def custom_mock_clerk(monkeypatch: pytest.MonkeyPatch) -> Generator[MockClerkClient, None, None]:
        """Provide a mock Clerk client."""

        client = MockClerkClient(
            default_user_id=default_user_id,
            default_org_id=default_org_id,
            default_org_role=default_org_role,
        )

        clock = RetryClock(client.retry_waits)

        monkeypatch.setattr("clerk_backend_api.utils.retries.time", clock.time_module)
        monkeypatch.setattr("clerk_backend_api.utils.retries.asyncio", clock.asyncio_module)

        yield client

        client.reset()

    return custom_mock_clerk


mock_clerk = create_mock_clerk_fixture()
