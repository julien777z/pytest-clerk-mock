from typing import Final

import pytest
from clerk_backend_api import Clerk

from pytest_clerk_mock import MockClerkClient, create_mock_clerk_fixture

SDK_ASYNC_METHOD_SUFFIX: Final[str] = "_async"
SDK_DEPRECATION_FILTER: Final[str] = "ignore:.*DEPRECATED.*:DeprecationWarning"

custom_defaults_clerk = create_mock_clerk_fixture(
    default_user_id="custom_user",
    default_org_id="custom_org",
    default_org_role="org:custom",
)

unauthenticated_clerk = create_mock_clerk_fixture(default_user_id=None)


@pytest.fixture
def clerk(mock_clerk: MockClerkClient) -> Clerk:
    """Provide a real Clerk SDK served by the mock's transport."""

    return mock_clerk.sdk()
