import re
import secrets
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from http import HTTPStatus
from typing import Any, Final, TypeVar

import httpx
from clerk_backend_api import models
from clerk_backend_api.models import ClerkErrors
from clerk_backend_api.models.clerkerror import ClerkError
from clerk_backend_api.models.clerkerrors import ClerkErrorsData
from clerk_backend_api.models.commercecreditbalanceresponse import Balance
from clerk_backend_api.types import UNSET, OptionalNullable

from pytest_clerk_mock.models.errors import ClerkErrorCode

RFC3339_TIMESTAMP_PATTERN: Final[re.Pattern[str]] = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(\.[0-9]+)?(Z|[+-][0-9]{2}:[0-9]{2})"
)

SIGN_IN_TICKET_URL: Final[str] = "https://accounts.example.test/sign-in?__clerk_ticket={token}"
NOT_FOUND_RESPONSE_TEMPLATE: Final[str] = "{resource} not found."
NOT_FOUND_MESSAGE_TEMPLATE: Final[str] = "{resource} not found: {identifier}"
UNIX_EPOCH: Final[datetime] = datetime(1970, 1, 1, tzinfo=UTC)
DESCENDING_PREFIX: Final[str] = "-"
ASCENDING_PREFIX: Final[str] = "+"

RequestValueT = TypeVar("RequestValueT")


def generate_clerk_id(prefix: str | None = None) -> str:
    """Generate a random Clerk-style identifier."""

    identifier = secrets.token_hex(12)

    if prefix is None:
        return identifier

    return f"{prefix}_{identifier}"


def create_clerk_error(
    *,
    status_code: HTTPStatus,
    code: str,
    message: str,
    response_text: str,
    body: str | None = None,
    meta: dict[str, object] | None = None,
) -> ClerkErrors:
    """Create a ClerkErrors exception with one error payload."""

    response = httpx.Response(status_code=status_code, text=response_text)

    return ClerkErrors(
        data=ClerkErrorsData(
            errors=[
                ClerkError(
                    code=code,
                    message=message,
                    long_message=message,
                    meta=meta,
                )
            ]
        ),
        raw_response=response,
        body=body or response_text,
    )


def create_clerk_not_found_error(*, resource: str, identifier: str) -> ClerkErrors:
    """Create the ClerkErrors exception Clerk returns for a resource it does not hold."""

    return create_clerk_error(
        status_code=HTTPStatus.NOT_FOUND,
        code=ClerkErrorCode.RESOURCE_NOT_FOUND,
        message=NOT_FOUND_MESSAGE_TEMPLATE.format(resource=resource, identifier=identifier),
        response_text=NOT_FOUND_RESPONSE_TEMPLATE.format(resource=resource),
    )


def clerk_milliseconds(moment: datetime) -> int:
    """Return a moment as Clerk's millisecond timestamp."""

    return int(moment.timestamp() * 1000)


def build_commerce_subscription(*, payer_id: str) -> models.CommerceSubscription:
    """Build a minimal CommerceSubscription payload."""

    return models.CommerceSubscription.model_validate(
        {
            "object": "commerce_subscription",
            "id": generate_clerk_id("sub"),
            "instance_id": generate_clerk_id("inst"),
            "status": "active",
            "payer_id": payer_id,
            "created_at": 0,
            "updated_at": 0,
            "active_at": 0,
            "past_due_at": None,
            "subscription_items": [
                {
                    "object": "commerce_subscription_item",
                    "id": generate_clerk_id("subitem"),
                    "instance_id": generate_clerk_id("inst"),
                    "status": "active",
                    "plan_id": None,
                    "plan_period": "month",
                    "payer_id": payer_id,
                    "is_free_trial": False,
                    "period_start": 0,
                    "period_end": None,
                    "canceled_at": None,
                    "past_due_at": None,
                    "ended_at": None,
                }
            ],
        }
    )


def build_commerce_credit_ledger_response(
    *,
    payer_id: str,
    amount: int,
    currency: str,
) -> models.CommerceCreditLedgerResponse:
    """Build a minimal CommerceCreditLedgerResponse payload."""

    return models.CommerceCreditLedgerResponse(
        object="commerce_credit_ledger",
        id=generate_clerk_id("credit"),
        payer_id=payer_id,
        amount=models.CommerceMoneyResponse(
            amount=amount,
            amount_formatted=f"{amount / 100:.2f}",
            currency=currency,
            currency_symbol="$",
        ),
        source_type="adjustment",
        source_id=generate_clerk_id("src"),
        created_at=datetime.now(UTC),
    )


def build_commerce_credit_balance_response(
    *,
    currency: str = "usd",
) -> models.CommerceCreditBalanceResponse:
    """Build a minimal CommerceCreditBalanceResponse payload."""

    return models.CommerceCreditBalanceResponse(
        object="commerce_credit_balance",
        balance=Balance(
            amount=0,
            amount_formatted="0.00",
            currency=currency,
            currency_symbol="$",
        ),
    )


def resolve_optional_nullable(value: OptionalNullable[RequestValueT]) -> RequestValueT | None:
    """Resolve Clerk optional-nullable values into plain Python values."""

    if value is UNSET:
        return None

    return value


def create_invalid_timestamp_error(*, field: str, timestamp: str) -> ClerkErrors:
    """Create the ClerkErrors exception Clerk returns for a timestamp parameter that is not RFC3339."""

    return create_clerk_error(
        status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
        response_text=f"{field} must be an RFC3339 timestamp.",
        code=ClerkErrorCode.INVALID_FORMAT,
        message=f"{field} is not a valid RFC3339 timestamp: {timestamp}",
    )


def resolve_rfc3339_epoch_ms(value: OptionalNullable[str], *, field: str) -> int | None:
    """Convert an RFC3339 timestamp parameter into the epoch milliseconds Clerk returns."""

    timestamp = resolve_optional_nullable(value)

    if timestamp is None:
        return None

    if RFC3339_TIMESTAMP_PATTERN.fullmatch(timestamp) is None:
        raise create_invalid_timestamp_error(field=field, timestamp=timestamp)

    try:
        parsed = datetime.fromisoformat(timestamp)
    except ValueError as error:
        raise create_invalid_timestamp_error(field=field, timestamp=timestamp) from error

    return (parsed - UNIX_EPOCH) // timedelta(milliseconds=1)


def merge_clerk_metadata(stored: Mapping[str, object], update: Mapping[str, object]) -> dict[str, object]:
    """Deep-merge a metadata update into stored metadata, deleting each key the update sets to null."""

    merged = dict(stored)

    for key, value in update.items():
        match value:
            case None:
                merged.pop(key, None)
            case Mapping():
                current = merged.get(key)
                merged[key] = merge_clerk_metadata(current if isinstance(current, Mapping) else {}, value)
            case _:
                merged[key] = value

    return merged


def get_request_value(request: object, key: str, default: Any = None) -> Any:
    """Read a field from either a Clerk request model or typed dict."""

    if isinstance(request, dict):
        return request.get(key, default)

    if hasattr(request, "model_dump"):
        return request.model_dump(mode="python").get(key, default)

    return getattr(request, key, default)
