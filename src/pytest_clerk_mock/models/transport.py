import re
from collections.abc import Mapping
from http import HTTPStatus
from typing import Final

import httpx
from clerk_backend_api import models
from clerk_backend_api.types import BaseModel as ClerkBaseModel
from pydantic import BaseModel, ConfigDict

REQUEST_PARAMETER: Final[str] = "request"


class ClerkRoute(BaseModel):
    """One Clerk Backend API operation and the mock service method that serves it."""

    model_config = ConfigDict(frozen=True, arbitrary_types_allowed=True)

    service: str
    operation: str
    method: str
    path: str
    pattern: re.Pattern[str]
    request_model: type[ClerkBaseModel] | None
    takes_request: bool
    request_is_list: bool
    arguments: Mapping[str, tuple[str, ...]]

    def bind(self, request_model: ClerkBaseModel | list[ClerkBaseModel] | None) -> dict[str, object]:
        """Return the service method's keyword arguments for a parsed request model."""

        if self.takes_request:
            return {} if request_model is None else {REQUEST_PARAMETER: request_model}

        arguments: dict[str, object] = {}

        for argument, attribute_path in self.arguments.items():
            value: object = request_model

            for attribute in attribute_path:
                if not isinstance(value, ClerkBaseModel) or attribute not in value.model_fields_set:
                    break

                value = getattr(value, attribute)
            else:
                arguments[argument] = value

        return arguments


class ClerkFaultBase(BaseModel):
    """A failure served for requests matching one method and path."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    method: str
    pattern: re.Pattern[str]
    remaining: int | None = None

    def matches(self, request: httpx.Request) -> bool:
        """Return whether this fault applies to a request."""

        return request.method == self.method and self.pattern.fullmatch(request.url.path) is not None


class ClerkErrorFault(ClerkFaultBase):
    """A Clerk error response served in place of a matching request's answer."""

    status: HTTPStatus
    errors: list[models.ClerkError]
    headers: dict[str, str]


class ClerkConnectionFault(ClerkFaultBase):
    """An httpx transport error raised for a matching request."""

    exception: type[httpx.TransportError]


ClerkFault = ClerkErrorFault | ClerkConnectionFault


class ResolvedOperation(BaseModel):
    """The mock service operation serving a request, and its keyword arguments."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    service: object
    operation: str
    arguments: dict[str, object]
