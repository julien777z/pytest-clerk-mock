from datetime import datetime
from enum import Enum
from typing import Annotated, Final

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

DEFAULT_ORG_ROLE: Final[str] = "org:admin"
ORGANIZATION_ROLE_PREFIX: Final[str] = "org:"


class MockClerkUser(Enum):
    """Predefined user types for common test scenarios."""

    TEAM_OWNER = "user_test_owner"
    TEAM_MEMBER = "user_test_member"
    GUEST = "user_test_guest"
    UNAUTHENTICATED = None


class AuthIdentity(BaseModel):
    """The identity a mock Clerk signs session tokens for."""

    model_config = ConfigDict(frozen=True)

    user_id: str | None = None
    org_id: str | None = None
    org_role: str = DEFAULT_ORG_ROLE
    actor: str | None = None


def strip_organization_role_prefix(role: str) -> str:
    """Return an organization role without its prefix, as Clerk v2 session tokens carry it."""

    return role.removeprefix(ORGANIZATION_ROLE_PREFIX)


class SessionTokenOrganization(BaseModel):
    """The `o` claim of a Clerk v2 session token."""

    id: str
    rol: Annotated[str, AfterValidator(strip_organization_role_prefix)]
    slg: str | None = None


class SessionTokenActor(BaseModel):
    """The `act` claim naming the user who impersonates the subject."""

    sub: str


class SessionTokenClaims(BaseModel):
    """Claims of a Clerk v2 session token."""

    sub: str
    sid: str
    v: int = Field(default=2, frozen=True)
    o: SessionTokenOrganization | None = None
    act: SessionTokenActor | None = None
    azp: str
    iat: datetime
    nbf: datetime
    exp: datetime


class SignInTicketClaims(BaseModel):
    """Claims of a sign-in ticket."""

    sid: str
    sub: str
    exp: datetime
