from enum import StrEnum


class ClerkErrorCode(StrEnum):
    """Error codes the mock returns in ClerkErrors payloads."""

    IDENTIFIER_EXISTS = "form_identifier_exists"
    INVALID_FORMAT = "form_param_format_invalid"
    INVALID_VALUE = "form_param_value_invalid"
    MOCK_ERROR = "mock_error"
    RESOURCE_NOT_FOUND = "resource_not_found"
    SESSION_NOT_UPDATABLE = "session_not_updatable"
    SIGNED_OUT = "signed_out"
    USER_LOCKED = "user_locked"
    USER_MERGE_NOT_ALLOWED = "user_merge_not_allowed"
