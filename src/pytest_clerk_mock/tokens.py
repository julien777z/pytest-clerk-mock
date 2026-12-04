from __future__ import annotations

import json
import secrets
from collections.abc import Generator
from datetime import UTC, datetime, timedelta
from functools import cache
from typing import TYPE_CHECKING, Final

import httpx
import jwt
from clerk_backend_api import models
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from jwt.algorithms import RSAAlgorithm

from pytest_clerk_mock.models.auth import (
    SessionTokenActor,
    SessionTokenClaims,
    SessionTokenOrganization,
    SignInTicketClaims,
)

if TYPE_CHECKING:
    from pytest_clerk_mock.client import MockClerkClient

SESSION_TOKEN_ALGORITHM: Final[str] = "RS256"
SESSION_TOKEN_KEY_ID: Final[str] = "ins_pytest_clerk_mock"
SESSION_TOKEN_AUTHORIZED_PARTY: Final[str] = "http://localhost:3000"
SESSION_TOKEN_LIFETIME: Final[timedelta] = timedelta(seconds=60)
RSA_PUBLIC_EXPONENT: Final[int] = 65537
RSA_KEY_SIZE: Final[int] = 2048
ORGANIZATION_ROLE_PREFIX: Final[str] = "org:"
BEARER_TEMPLATE: Final[str] = "Bearer {token}"
SIGN_IN_TICKET_ALGORITHM: Final[str] = "HS256"
SIGN_IN_TICKET_SECRET_BYTES: Final[int] = 32


@cache
def session_signing_key() -> rsa.RSAPrivateKey:
    """Return the RSA key that signs session tokens for this test process."""

    return rsa.generate_private_key(public_exponent=RSA_PUBLIC_EXPONENT, key_size=RSA_KEY_SIZE)


def session_public_key_pem() -> str:
    """Return the session token public key as a PEM SubjectPublicKeyInfo."""

    return (
        session_signing_key()
        .public_key()
        .public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        .decode()
    )


def build_session_jwks() -> models.Jwks:
    """Return the JWKS Clerk serves for the session token public key."""

    jwk = json.loads(RSAAlgorithm.to_jwk(session_signing_key().public_key()))

    return models.Jwks.model_validate(
        {"keys": [{**jwk, "kid": SESSION_TOKEN_KEY_ID, "use": "sig", "alg": SESSION_TOKEN_ALGORITHM}]}
    )


def build_session_token_claims(
    *,
    user_id: str,
    session_id: str,
    org_id: str | None,
    org_role: str | None,
    org_slug: str | None,
    actor: str | None,
    expires_in: timedelta,
) -> SessionTokenClaims:
    """Build the claims of a session token issued now."""

    issued_at = datetime.now(UTC)
    organization = (
        None
        if org_id is None or org_role is None
        else SessionTokenOrganization(
            id=org_id, rol=org_role.removeprefix(ORGANIZATION_ROLE_PREFIX), slg=org_slug
        )
    )

    return SessionTokenClaims(
        sub=user_id,
        sid=session_id,
        o=organization,
        act=None if actor is None else SessionTokenActor(sub=actor),
        azp=SESSION_TOKEN_AUTHORIZED_PARTY,
        iat=issued_at,
        nbf=issued_at,
        exp=issued_at + expires_in,
    )


def sign_session_token(claims: SessionTokenClaims, signing_key: rsa.RSAPrivateKey) -> str:
    """Sign session token claims with RS256."""

    return jwt.encode(
        claims.model_dump(exclude_none=True),
        signing_key,
        algorithm=SESSION_TOKEN_ALGORITHM,
        headers={"kid": SESSION_TOKEN_KEY_ID},
    )


@cache
def sign_in_ticket_secret() -> bytes:
    """Return the secret that signs sign-in tickets for this test process."""

    return secrets.token_bytes(SIGN_IN_TICKET_SECRET_BYTES)


def sign_sign_in_ticket(claims: SignInTicketClaims) -> str:
    """Sign sign-in ticket claims with the process's ticket secret."""

    return jwt.encode(claims.model_dump(), sign_in_ticket_secret(), algorithm=SIGN_IN_TICKET_ALGORITHM)


class SessionTokenAuth(httpx.Auth):
    """Send a session token for the mock's active identity on every request."""

    def __init__(self, client: MockClerkClient) -> None:
        self.client = client

    def auth_flow(self, request: httpx.Request) -> Generator[httpx.Request, httpx.Response, None]:
        """Set the bearer token when a user is signed in."""

        if self.client.identity.user_id is not None:
            request.headers["Authorization"] = BEARER_TEMPLATE.format(token=self.client.session_token())

        yield request
