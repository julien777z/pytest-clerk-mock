from datetime import datetime
from enum import StrEnum
from typing import Self

from clerk_backend_api import models
from pydantic import BaseModel, ConfigDict, Field

from pytest_clerk_mock.utils import clerk_milliseconds


class UserOrderField(StrEnum):
    """User fields Clerk's user list orders by."""

    CREATED_AT = "created_at"
    UPDATED_AT = "updated_at"
    EMAIL_ADDRESS = "email_address"
    WEB3_WALLET = "web3wallet"
    FIRST_NAME = "first_name"
    LAST_NAME = "last_name"
    PHONE_NUMBER = "phone_number"
    USERNAME = "username"
    LAST_ACTIVE_AT = "last_active_at"
    LAST_SIGN_IN_AT = "last_sign_in_at"


class MockVerification(BaseModel):
    """Represents a Clerk one-time-code verification object."""

    object: str = "verification_otp"
    status: str = "verified"
    strategy: str
    attempts: int | None = None
    expire_at: int | None = None


class MockEmailAddress(BaseModel):
    """Represents a Clerk email address object."""

    model_config = ConfigDict(populate_by_name=True)

    object: str = "email_address"
    id: str
    email_address: str
    reserved: bool = False
    verification: MockVerification | None = None
    linked_to: list[dict] = Field(default_factory=list)
    matches_sso_connection: bool | None = None
    created_at: int = Field(default_factory=lambda: clerk_milliseconds(datetime.now()))
    updated_at: int = Field(default_factory=lambda: clerk_milliseconds(datetime.now()))

    @classmethod
    def create(cls, email: str, email_id: str, *, verified: bool = True) -> Self:
        """Create an email address the Backend API adds, verified by the admin unless told otherwise."""

        verification = (
            MockVerification(object="verification_admin", strategy="admin")
            if verified
            else MockVerification(status="unverified", strategy="email_code")
        )

        return cls(id=email_id, email_address=email, verification=verification, linked_to=[])


class MockPhoneNumber(BaseModel):
    """Represents a Clerk phone number object."""

    model_config = ConfigDict(populate_by_name=True)

    object: str = "phone_number"
    id: str
    phone_number: str
    reserved: bool = False
    verification: MockVerification | None = None
    linked_to: list[dict] = Field(default_factory=list)
    created_at: int = Field(default_factory=lambda: clerk_milliseconds(datetime.now()))
    updated_at: int = Field(default_factory=lambda: clerk_milliseconds(datetime.now()))

    @classmethod
    def create(cls, phone: str, phone_id: str) -> Self:
        """Create a verified phone number."""

        return cls(
            id=phone_id,
            phone_number=phone,
            verification=MockVerification(strategy="phone_code"),
            linked_to=[],
        )


class MockUser(BaseModel):
    """Represents a Clerk User object."""

    model_config = ConfigDict(populate_by_name=True)

    object: str = "user"
    id: str
    external_id: str | None = None
    primary_email_address_id: str | None = None
    primary_phone_number_id: str | None = None
    primary_web3_wallet_id: str | None = None
    username: str | None = None
    first_name: str | None = None
    last_name: str | None = None
    locale: str | None = None
    timezone: str | None = None
    profile_image_url: str = ""
    image_url: str = ""
    has_image: bool = False
    public_metadata: dict = Field(default_factory=dict)
    private_metadata: dict = Field(default_factory=dict)
    unsafe_metadata: dict = Field(default_factory=dict)
    email_addresses: list[MockEmailAddress] = Field(default_factory=list)
    phone_numbers: list[MockPhoneNumber] = Field(default_factory=list)
    web3_wallets: list[dict] = Field(default_factory=list)
    passkeys: list[dict] = Field(default_factory=list)
    password_enabled: bool = False
    two_factor_enabled: bool = False
    totp_enabled: bool = False
    backup_code_enabled: bool = False
    external_accounts: list[dict] = Field(default_factory=list)
    enterprise_accounts: list[dict] = Field(default_factory=list)
    saml_accounts: list[dict] = Field(default_factory=list)
    organization_memberships: list[dict] = Field(default_factory=list)
    last_sign_in_at: int | None = None
    banned: bool = False
    locked: bool = False
    lockout_expires_in_seconds: int | None = None
    verification_attempts_remaining: int | None = None
    created_at: int = Field(default_factory=lambda: clerk_milliseconds(datetime.now()))
    updated_at: int = Field(default_factory=lambda: clerk_milliseconds(datetime.now()))
    delete_self_enabled: bool = True
    create_organization_enabled: bool = True
    last_active_at: int | None = None
    create_organizations_limit: int | None = None
    legal_accepted_at: int | None = None
    password_last_updated_at: int | None = None
    mfa_disabled_at: int | None = None
    mfa_enabled_at: int | None = None
    bypass_client_trust: bool = False
    deprovisioned: bool | None = None
    scim: dict | None = None
    directories: list[models.SCIMUserMetadata] = Field(default_factory=list)
    directory: models.UserDirectory | None = None

    @property
    def primary_email_address(self) -> str | None:
        """Return the address of the user's primary email address, if it has one."""

        return next(
            (
                email.email_address
                for email in self.email_addresses
                if email.id == self.primary_email_address_id
            ),
            None,
        )

    @property
    def primary_phone_number(self) -> str | None:
        """Return the number of the user's primary phone number, if it has one."""

        return next(
            (phone.phone_number for phone in self.phone_numbers if phone.id == self.primary_phone_number_id),
            None,
        )

    @property
    def primary_web3_wallet(self) -> str | None:
        """Return the address of the user's primary Web3 wallet, if it has one."""

        return next(
            (
                wallet.get("web3_wallet")
                for wallet in self.web3_wallets
                if wallet.get("id") == self.primary_web3_wallet_id
            ),
            None,
        )

    def to_public_user_data(self) -> models.OrganizationMembershipPublicUserData:
        """Return the public data Clerk shows for this user as an organization member."""

        return models.OrganizationMembershipPublicUserData(
            user_id=self.id,
            first_name=self.first_name,
            last_name=self.last_name,
            profile_image_url=self.profile_image_url,
            image_url=self.image_url,
            has_image=self.has_image,
            identifier=self.primary_email_address,
            username=self.username,
            banned=self.banned,
            deprovisioned=self.deprovisioned,
        )


class MockListResponse(BaseModel):
    """Response wrapper for list operations, matching Clerk SDK structure."""

    data: list[MockUser] = Field(default_factory=list)
