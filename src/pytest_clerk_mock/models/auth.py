from datetime import datetime
from enum import Enum
from typing import Final

from pydantic import BaseModel, ConfigDict, Field

DEFAULT_ORG_ROLE: Final[str] = "org:admin"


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


class SessionTokenOrganization(BaseModel):
    """The `o` claim of a Clerk v2 session token."""

    id: str
    rol: str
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
