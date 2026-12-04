from pydantic import BaseModel


class ClerkSeed(BaseModel):
    """Identifiers of the records a seeded mock Clerk holds."""

    user_id: str
    other_user_id: str
    organization_id: str
    session_id: str
    reverification_id: str
    biometric_credential_id: str
    email_address_id: str
    actor_token_id: str
    sign_in_token_id: str
    invitation_id: str
