import pytest

from pytest_clerk_mock.client import MockClerkClient
from pytest_clerk_mock.transport import CLERK_ROUTES
from tests.contract_parity.utils import (
    EXPECTED_CLIENT_METHODS,
    EXPECTED_CLIENT_PROPERTIES,
    EXPORTED_MODEL_CONTRACTS,
    SERVICE_CONTRACTS,
    assert_model_fields_cover_real_model,
    discover_public_methods,
    discover_sdk_operations,
    domain_parameter_names,
)
from tests.fixtures.sdk import SDK_ASYNC_METHOD_SUFFIX


class TestSdkServiceContracts:
    """Assert that each mock service serves its Clerk SDK service's operations."""

    @pytest.mark.parametrize(("real_owner", "mock_owner", "helper_only_methods"), SERVICE_CONTRACTS)
    def test_mock_supports_every_sdk_operation(
        self,
        real_owner: type[object],
        mock_owner: type[object],
        helper_only_methods: frozenset[str],
    ) -> None:
        """Test that each mock service has a method for every SDK operation, and only documented helpers."""

        operations = set(discover_sdk_operations(real_owner))
        mock_method_names = set(discover_public_methods(mock_owner))

        assert operations - mock_method_names == set(), (
            f"{mock_owner.__name__} is missing SDK operations from {real_owner.__name__}: "
            f"{sorted(operations - mock_method_names)!r}"
        )

        assert mock_method_names - operations == set(helper_only_methods), (
            f"{mock_owner.__name__} has undocumented helper methods beyond the Clerk SDK: "
            f"{sorted(mock_method_names - operations)!r}"
        )

    @pytest.mark.parametrize(("real_owner", "mock_owner", "_helper_only_methods"), SERVICE_CONTRACTS)
    def test_mock_methods_take_the_sdk_domain_parameters(
        self,
        real_owner: type[object],
        mock_owner: type[object],
        _helper_only_methods: frozenset[str],
    ) -> None:
        """Test that each mock method takes its SDK operation's parameters, apart from request options."""

        mock_methods = discover_public_methods(mock_owner)

        for name, operation in sorted(discover_sdk_operations(real_owner).items()):
            assert domain_parameter_names(mock_methods[name]) == domain_parameter_names(
                operation
            ), f"{mock_owner.__name__}.{name} parameters differ from {real_owner.__name__}.{name}"


class TestMockModelContracts:
    """Assert that exported mock models cover the real Clerk models."""

    @pytest.mark.parametrize(
        ("real_model", "mock_model", "allowed_extra_fields"),
        EXPORTED_MODEL_CONTRACTS,
    )
    def test_exported_mock_models_cover_real_model_fields(
        self,
        real_model: type[object],
        mock_model: type[object],
        allowed_extra_fields: frozenset[str],
    ) -> None:
        """Test that exported mock models include the real Clerk model fields."""

        assert_model_fields_cover_real_model(
            real_model,
            mock_model,
            allowed_extra_fields=allowed_extra_fields,
        )


class TestMockClerkClientContract:
    """Assert the public top-level MockClerkClient surface."""

    def test_service_properties_match_expected_types(self) -> None:
        """Test that the top-level service properties are attached with stable types."""

        client = MockClerkClient()

        for property_name, expected_type in EXPECTED_CLIENT_PROPERTIES.items():
            assert isinstance(getattr(client, property_name), expected_type)

    def test_public_client_methods_match_expected_surface(self) -> None:
        """Test that top-level mock client helpers stay stable and explicit."""

        client_method_names = set(discover_public_methods(MockClerkClient))

        assert client_method_names == set(EXPECTED_CLIENT_METHODS)


class TestRouteContracts:
    """Assert that every mocked SDK operation is served over HTTP."""

    @pytest.mark.parametrize(("service", "mock_owner"), EXPECTED_CLIENT_PROPERTIES.items())
    def test_every_mocked_operation_has_a_route(self, service: str, mock_owner: type[object]) -> None:
        """Test that each SDK operation, and its `_async` method, is served by one route."""

        real_owner = next(real for real, mock, _ in SERVICE_CONTRACTS if mock is mock_owner)
        operations = set(discover_sdk_operations(real_owner))
        async_operations = {
            name.removesuffix(SDK_ASYNC_METHOD_SUFFIX)
            for name in discover_public_methods(real_owner)
            if name.endswith(SDK_ASYNC_METHOD_SUFFIX)
        }

        routed = {route.operation for route in CLERK_ROUTES if route.service == service}

        assert operations == routed, (
            f"{real_owner.__name__} operations without a route: {sorted(operations - routed)!r}; "
            f"routes without an operation: {sorted(routed - operations)!r}"
        )

        assert async_operations == routed
