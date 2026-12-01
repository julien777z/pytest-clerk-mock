from pytest_clerk_mock import create_mock_clerk_fixture

custom_defaults_clerk = create_mock_clerk_fixture(
    default_user_id="custom_user",
    default_org_id="custom_org",
    default_org_role="org:custom",
)
unauthenticated_clerk = create_mock_clerk_fixture(default_user_id=None)
