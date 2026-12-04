from collections.abc import Callable

import httpx
import pytest
from clerk_backend_api.security import authenticate_request
from clerk_backend_api.security.types import AuthenticateRequestOptions, RequestState
from cryptography.hazmat.primitives.asymmetric import rsa

from pytest_clerk_mock import SESSION_TOKEN_AUTHORIZED_PARTY, MockClerkClient
from pytest_clerk_mock.tokens import RSA_KEY_SIZE, RSA_PUBLIC_EXPONENT

FOREIGN_SIGNING_KEY = rsa.generate_private_key(public_exponent=RSA_PUBLIC_EXPONENT, key_size=RSA_KEY_SIZE)

Authenticate = Callable[[], RequestState]


@pytest.fixture
def authenticate(mock_clerk: MockClerkClient) -> Authenticate:
    """Return a check that runs Clerk's verifier on a request signed by the mock's auth."""

    def _authenticate() -> RequestState:
        """Verify a request carrying the active identity's session token."""

        request = next(mock_clerk.auth.auth_flow(httpx.Request("GET", SESSION_TOKEN_AUTHORIZED_PARTY)))
        options = AuthenticateRequestOptions(
            jwt_key=mock_clerk.jwt_public_key,
            authorized_parties=[SESSION_TOKEN_AUTHORIZED_PARTY],
        )

        return authenticate_request(request, options)

    return _authenticate
