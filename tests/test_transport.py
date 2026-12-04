import time
from datetime import timedelta
from http import HTTPStatus

import httpx
import pytest
from clerk_backend_api import Clerk, models
from clerk_backend_api.utils import BackoffStrategy, RetryConfig
from pytest_httpx import HTTPXMock

from pytest_clerk_mock import MockClerkClient, UnroutedClerkRequestError
from pytest_clerk_mock.models.errors import ClerkErrorCode
from pytest_clerk_mock.models.transport import ClerkRoute
from pytest_clerk_mock.transport import CLERK_ROUTES
from tests.fixtures.sdk import SDK_ASYNC_METHOD_SUFFIX
from tests.fixtures.seed import SEED_EMAIL
from tests.models.seed import ClerkSeed
from tests.test_cases import expect_sdk_deprecation, route_arguments

USER_LIST_PATH = "/v1/users"
USER_PATH = "/v1/users/{user_id}"
FAULT_ERROR = models.ClerkError(code=ClerkErrorCode.MOCK_ERROR, message="Fault", long_message="Mocked fault.")
RETRY_WITHIN_TEN_SECONDS = RetryConfig("backoff", BackoffStrategy(500, 5000, 1.5, 10000), True)
REAL_TIME_BUDGET = timedelta(seconds=1)
SERVICE_BUG_MESSAGE = "service bug"


class TestRoutes:
    """Test that every mocked Clerk operation round-trips through the real SDK."""

    @pytest.mark.parametrize("route", CLERK_ROUTES, ids=lambda route: f"{route.service}.{route.operation}")
    def test_sync_route_round_trips(
        self, mock_clerk: MockClerkClient, clerk_seed: ClerkSeed, route: ClerkRoute
    ) -> None:
        """Test that the SDK's synchronous call is served and its response parses."""

        operation = getattr(getattr(mock_clerk.sdk(), route.service), route.operation)

        with expect_sdk_deprecation(route):
            operation(**route_arguments(clerk_seed, route))

        assert mock_clerk.requests[-1].method == route.method
        assert route.pattern.fullmatch(mock_clerk.requests[-1].url.path) is not None

    @pytest.mark.parametrize("route", CLERK_ROUTES, ids=lambda route: f"{route.service}.{route.operation}")
    async def test_async_route_round_trips(
        self, mock_clerk: MockClerkClient, clerk_seed: ClerkSeed, route: ClerkRoute
    ) -> None:
        """Test that the SDK's asynchronous call is served and its response parses."""

        operation = getattr(
            getattr(mock_clerk.sdk(), route.service), route.operation + SDK_ASYNC_METHOD_SUFFIX
        )

        with expect_sdk_deprecation(route):
            await operation(**route_arguments(clerk_seed, route))

        assert mock_clerk.requests[-1].method == route.method
        assert route.pattern.fullmatch(mock_clerk.requests[-1].url.path) is not None

    def test_state_reads_back_through_sdk(self, mock_clerk: MockClerkClient, clerk_seed: ClerkSeed) -> None:
        """Test that a write through the SDK is what a later SDK read returns."""

        sdk = mock_clerk.sdk()

        sdk.users.update(user_id=clerk_seed.user_id, first_name="Updated")
        users = sdk.users.list(request=models.GetUserListRequest(email_address=[SEED_EMAIL]))

        assert [user.id for user in users] == [clerk_seed.user_id]
        assert users[0].first_name == "Updated"

    def test_path_is_percent_decoded_once(self, mock_clerk: MockClerkClient) -> None:
        """Test that an ID holding a literal `%41` is read back from its once-escaped path."""

        user = mock_clerk.users.add("user_%41")

        assert mock_clerk.sdk().users.get(user_id="user_%2541").id == user.id

    async def test_route_serves_default_clients(
        self, mock_clerk: MockClerkClient, clerk_seed: ClerkSeed, httpx_mock: HTTPXMock
    ) -> None:
        """Test that a Clerk built with its own httpx clients is served through pytest-httpx."""

        mock_clerk.route(httpx_mock)

        sdk = Clerk(bearer_auth="sk_test_mock")

        assert sdk.users.get(user_id=clerk_seed.user_id).id == clerk_seed.user_id
        assert (await sdk.users.get_async(user_id=clerk_seed.user_id)).id == clerk_seed.user_id

    def test_unrouted_request_is_not_retried(self, mock_clerk: MockClerkClient) -> None:
        """Test that a request no route serves raises once, naming its method and path."""

        with pytest.raises(UnroutedClerkRequestError, match="GET /v1/domains"):
            mock_clerk.sdk(retry_config=RETRY_WITHIN_TEN_SECONDS).domains.list()

        assert len(mock_clerk.requests) == 1


class TestErrors:
    """Test that failures reach the SDK as Clerk's HTTP responses."""

    def test_service_error_raises_sdk_error(self, mock_clerk: MockClerkClient) -> None:
        """Test that a not-found user becomes the SDK's own Clerk error."""

        with pytest.raises(models.ClerkErrors) as error:
            mock_clerk.sdk().users.update(user_id="user_missing", first_name="Missing")

        assert error.value.raw_response.status_code == HTTPStatus.NOT_FOUND
        assert error.value.data.errors[0].code == ClerkErrorCode.RESOURCE_NOT_FOUND

    def test_fail_serves_error_until_cleared(
        self, mock_clerk: MockClerkClient, clerk_seed: ClerkSeed
    ) -> None:
        """Test that a fault without a count answers every matching request until cleared."""

        sdk = mock_clerk.sdk()

        mock_clerk.fail("GET", USER_PATH, HTTPStatus.BAD_REQUEST, [FAULT_ERROR])

        for _ in range(2):
            with pytest.raises(models.ClerkErrors) as error:
                sdk.users.get(user_id=clerk_seed.user_id)

            assert error.value.data.errors == [FAULT_ERROR]

        mock_clerk.clear_faults()

        assert sdk.users.get(user_id=clerk_seed.user_id).id == clerk_seed.user_id

    async def test_fail_once_is_retried_to_success(
        self, mock_clerk: MockClerkClient, clerk_seed: ClerkSeed
    ) -> None:
        """Test that a single 5XX is resent after the wait its Retry-After header asks for."""

        mock_clerk.fail(
            "GET",
            USER_LIST_PATH,
            HTTPStatus.SERVICE_UNAVAILABLE,
            [FAULT_ERROR],
            {"Retry-After": "3"},
            times=1,
        )

        users = await mock_clerk.sdk(retry_config=RETRY_WITHIN_TEN_SECONDS).users.list_async()

        assert {user.id for user in users} == {clerk_seed.user_id, clerk_seed.other_user_id}
        assert len(mock_clerk.requests) == 2
        assert mock_clerk.faults == []
        assert mock_clerk.retry_waits == [3.0]

    @pytest.mark.parametrize("asynchronous", (False, True), ids=("sync", "async"))
    async def test_persistent_failure_exhausts_retries_without_waiting(
        self, mock_clerk: MockClerkClient, asynchronous: bool
    ) -> None:
        """Test that a 5XX on every attempt exhausts the retry window in virtual time and raises."""

        users = mock_clerk.sdk(retry_config=RETRY_WITHIN_TEN_SECONDS).users
        started = time.monotonic()

        mock_clerk.fail("GET", USER_LIST_PATH, HTTPStatus.INTERNAL_SERVER_ERROR, [FAULT_ERROR])

        with pytest.raises(models.SDKError):
            if asynchronous:
                await users.list_async()
            else:
                users.list()

        assert timedelta(seconds=time.monotonic() - started) < REAL_TIME_BUDGET
        assert sum(mock_clerk.retry_waits) > RETRY_WITHIN_TEN_SECONDS.backoff.max_elapsed_time / 1000
        assert len(mock_clerk.requests) == len(mock_clerk.retry_waits) + 1

    @pytest.mark.parametrize("asynchronous", (False, True), ids=("sync", "async"))
    async def test_service_bug_reaches_the_test_unretried(
        self, mock_clerk: MockClerkClient, monkeypatch: pytest.MonkeyPatch, asynchronous: bool
    ) -> None:
        """Test that an exception a service raises reaches the caller as itself, sent once, not as a 5XX."""

        def raise_service_bug(**_: object) -> None:
            """Stand in for a service method with a programming error."""

            raise TypeError(SERVICE_BUG_MESSAGE)

        users = mock_clerk.sdk(retry_config=RETRY_WITHIN_TEN_SECONDS).users

        monkeypatch.setattr(mock_clerk.users, "list", raise_service_bug)

        with pytest.raises(TypeError, match=SERVICE_BUG_MESSAGE):
            if asynchronous:
                await users.list_async()
            else:
                users.list()

        assert len(mock_clerk.requests) == 1
        assert mock_clerk.retry_waits == []

    def test_fail_connection_raises_transport_error(
        self, mock_clerk: MockClerkClient, clerk_seed: ClerkSeed
    ) -> None:
        """Test that a connection fault raises the httpx error the SDK lets through."""

        mock_clerk.fail_connection("GET", USER_PATH, times=1)

        with pytest.raises(httpx.ConnectError):
            mock_clerk.sdk().users.get(user_id=clerk_seed.user_id)

        assert mock_clerk.sdk().users.get(user_id=clerk_seed.user_id).id == clerk_seed.user_id


class TestRequests:
    """Test that the mock records what the SDK sent."""

    def test_requests_hold_the_built_request(
        self, mock_clerk: MockClerkClient, clerk_seed: ClerkSeed
    ) -> None:
        """Test that a recorded request carries the method, path and body the SDK built."""

        mock_clerk.sdk().users.update(user_id=clerk_seed.user_id, last_name="Recorded")

        request = mock_clerk.requests[-1]

        assert request.method == "PATCH"
        assert request.url.path == USER_PATH.format(user_id=clerk_seed.user_id)
        assert b'"last_name":"Recorded"' in request.content
