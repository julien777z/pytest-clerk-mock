from __future__ import annotations

import ast
import inspect
import json
import re
import textwrap
from collections.abc import Iterable
from email.message import Message
from email.parser import BytesParser
from email.policy import HTTP
from http import HTTPStatus
from types import UnionType
from typing import TYPE_CHECKING, Final, Union, get_args, get_origin, get_type_hints
from urllib.parse import unquote

import httpx
from clerk_backend_api import models, utils
from clerk_backend_api.actortokens import ActorTokens
from clerk_backend_api.basesdk import BaseSDK
from clerk_backend_api.emailaddresses import EmailAddresses
from clerk_backend_api.invitations import Invitations
from clerk_backend_api.jwks_sdk import JwksSDK
from clerk_backend_api.organizationmemberships_sdk import OrganizationMembershipsSDK
from clerk_backend_api.organizations_sdk import OrganizationsSDK
from clerk_backend_api.sessions import Sessions
from clerk_backend_api.signintokens import SignInTokens
from clerk_backend_api.types import BaseModel
from clerk_backend_api.users import Users
from clerk_backend_api.utils.metadata import FieldMetadata
from pydantic.fields import FieldInfo
from pydantic_core import to_json

from pytest_clerk_mock.models.transport import (
    REQUEST_PARAMETER,
    ClerkConnectionFault,
    ClerkFault,
    ClerkRoute,
    ResolvedOperation,
)

if TYPE_CHECKING:
    from pytest_clerk_mock.client import MockClerkClient

CLERK_API_PATH_PREFIX: Final[str] = "/v1"
CLERK_API_HOST_PATTERN: Final[re.Pattern[str]] = re.compile(r"https://api\.clerk\.com/.*")
JSON_MEDIA_TYPE: Final[str] = "application/json"
MULTIPART_MEDIA_TYPE: Final[str] = "multipart/form-data"
ASYNC_METHOD_SUFFIX: Final[str] = "_async"
BUILD_REQUEST_METHOD: Final[str] = "_build_request"
SDK_MODELS_MODULE: Final[str] = "models"
SDK_SERVICES: Final[dict[str, type[BaseSDK]]] = {
    "users": Users,
    "organizations": OrganizationsSDK,
    "organization_memberships": OrganizationMembershipsSDK,
    "email_addresses": EmailAddresses,
    "actor_tokens": ActorTokens,
    "sessions": Sessions,
    "jwks": JwksSDK,
    "sign_in_tokens": SignInTokens,
    "invitations": Invitations,
}

ESCAPED_PATH_PARAMETER_PATTERN: Final[re.Pattern[str]] = re.compile(r"\\\{(\w+)\\\}")


class UnroutedClerkRequestError(Exception):
    """A request no mocked Clerk route serves."""

    def __init__(self, method: str, path: str) -> None:
        super().__init__(f"No mocked Clerk route serves {method} {path}")

        self.method = method
        self.path = path


def compile_clerk_path(path: str) -> re.Pattern[str]:
    """Compile a Clerk path template such as `/v1/users/{user_id}` into a request-path pattern."""

    return re.compile(ESCAPED_PATH_PARAMETER_PATTERN.sub(r"(?P<\1>[^/]+)", re.escape(path)))


def find_build_request_call(function: ast.FunctionDef) -> ast.Call | None:
    """Return the SDK method's `_build_request` call, if it builds one."""

    return next(
        (
            node
            for node in ast.walk(function)
            if isinstance(node, ast.Call) and getattr(node.func, "attr", None) == BUILD_REQUEST_METHOD
        ),
        None,
    )


def is_sdk_model_call(node: ast.expr) -> bool:
    """Return whether an expression constructs an SDK model, as in `models.GetUserRequest(...)`."""

    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and getattr(node.func.value, "id", None) == SDK_MODELS_MODULE
    )


def find_request_model_call(function: ast.FunctionDef) -> ast.Call | None:
    """Return the `request = models.X(...)` call that assembles the request from keyword arguments."""

    return next(
        (
            node.value
            for node in ast.walk(function)
            if isinstance(node, ast.Assign)
            and getattr(node.targets[0], "id", None) == REQUEST_PARAMETER
            and is_sdk_model_call(node.value)
        ),
        None,
    )


def bind_sdk_arguments(
    call: ast.Call,
    parameters: set[str],
    prefix: tuple[str, ...] = (),
) -> dict[str, tuple[str, ...]]:
    """Map each SDK keyword argument to the attribute path it fills on the request model."""

    arguments: dict[str, tuple[str, ...]] = {}

    for keyword in call.keywords:
        attribute_path = (*prefix, keyword.arg)

        if is_sdk_model_call(keyword.value):
            arguments.update(bind_sdk_arguments(keyword.value, parameters, attribute_path))

            continue

        names = [node.id for node in ast.walk(keyword.value) if isinstance(node, ast.Name)]
        argument = next((name for name in names if name in parameters), None)

        if argument is not None:
            arguments[argument] = attribute_path

    return arguments


def sdk_model_from_annotation(annotation: object) -> tuple[type[BaseModel], bool]:
    """Return the SDK model a request annotation names, and whether the body is a list of them."""

    candidates = get_args(annotation) if get_origin(annotation) in (Union, UnionType) else (annotation,)

    for candidate in candidates:
        if isinstance(candidate, type) and issubclass(candidate, BaseModel):
            return candidate, False

        if get_origin(candidate) is Iterable:
            return sdk_model_from_annotation(get_args(candidate)[0])[0], True

    raise TypeError(f"No Clerk model in request annotation {annotation!r}")


def build_clerk_route(service: str, sdk_class: type[BaseSDK], function: ast.FunctionDef) -> ClerkRoute | None:
    """Read one SDK method's HTTP method, path and request model."""

    build_request = find_build_request_call(function)

    if build_request is None:
        return None

    keywords = {keyword.arg: keyword.value for keyword in build_request.keywords}
    parameters = {argument.arg for argument in function.args.kwonlyargs}
    path = CLERK_API_PATH_PREFIX + ast.literal_eval(keywords["path"])
    takes_request = REQUEST_PARAMETER in parameters
    request_is_list = False

    if takes_request:
        hints = get_type_hints(getattr(sdk_class, function.name))
        request_model, request_is_list = sdk_model_from_annotation(hints[REQUEST_PARAMETER])
        arguments: dict[str, tuple[str, ...]] = {}
    else:
        request_call = find_request_model_call(function)
        request_model = None if request_call is None else getattr(models, request_call.func.attr)
        arguments = {} if request_call is None else bind_sdk_arguments(request_call, parameters)

    return ClerkRoute(
        service=service,
        operation=function.name,
        method=ast.literal_eval(keywords["method"]),
        path=path,
        pattern=compile_clerk_path(path),
        request_model=request_model,
        takes_request=takes_request,
        request_is_list=request_is_list,
        arguments=arguments,
    )


def build_clerk_routes() -> tuple[ClerkRoute, ...]:
    """Build the route table from the operations the mocked Clerk SDK services declare."""

    routes: list[ClerkRoute] = []

    for service, sdk_class in SDK_SERVICES.items():
        class_definition = ast.parse(textwrap.dedent(inspect.getsource(sdk_class))).body[0]

        assert isinstance(class_definition, ast.ClassDef)

        for function in class_definition.body:
            if not isinstance(function, ast.FunctionDef):
                continue

            route = build_clerk_route(service, sdk_class, function)

            if route is not None:
                routes.append(route)

    return tuple(sorted(routes, key=lambda route: route.pattern.groups))


CLERK_ROUTES: Final[tuple[ClerkRoute, ...]] = build_clerk_routes()


def find_field_metadata(field_info: FieldInfo) -> FieldMetadata | None:
    """Return the SDK's serialization metadata for a model field."""

    return next((item for item in field_info.metadata if isinstance(item, FieldMetadata)), None)


def is_list_annotation(annotation: object) -> bool:
    """Return whether a field annotation is a list, optional or not."""

    return get_origin(annotation) is list or any(
        get_origin(argument) is list for argument in get_args(annotation)
    )


def read_multipart_body(request: httpx.Request) -> dict[str, object]:
    """Decode a multipart form body into fields keyed by their form name."""

    header = f"Content-Type: {request.headers['content-type']}\r\n\r\n".encode()
    message = BytesParser(policy=HTTP).parsebytes(header + request.content)
    fields: dict[str, object] = {}

    for part in message.iter_parts():
        assert isinstance(part, Message)

        name = part.get_param("name", header="content-disposition")
        file_name = part.get_filename()
        content = part.get_payload(decode=True)

        if file_name is None:
            fields[name] = content.decode()
        else:
            fields[name] = {"fileName": file_name, "": content, "Content-Type": part.get_content_type()}

    return fields


def read_request_body(request: httpx.Request) -> object:
    """Decode a request body the SDK serialized as JSON or as a multipart form."""

    if not request.content:
        return None

    if request.headers.get("content-type", "").startswith(MULTIPART_MEDIA_TYPE):
        return read_multipart_body(request)

    return json.loads(request.content)


def parse_request_model(
    route: ClerkRoute, request: httpx.Request, match: re.Match[str]
) -> BaseModel | list[BaseModel] | None:
    """Rebuild the request model the SDK serialized into the request's path, query and body."""

    if route.request_model is None:
        return None

    body = read_request_body(request)
    model_fields = route.request_model.model_fields
    metadata = {name: find_field_metadata(field_info) for name, field_info in model_fields.items()}

    if route.request_is_list:
        return [route.request_model.model_validate(item) for item in body]

    if not any(item is not None and (item.path or item.query or item.request) for item in metadata.values()):
        return None if body is None else route.request_model.model_validate(body)

    data: dict[str, object] = {}

    for name, field_info in model_fields.items():
        field_metadata = metadata[name]
        key = field_info.alias or name

        if field_metadata is None:
            continue

        if field_metadata.path:
            data[key] = unquote(match[key])
        elif field_metadata.query and key in request.url.params:
            values = request.url.params.get_list(key)
            data[key] = values if is_list_annotation(field_info.annotation) else values[0]
        elif field_metadata.request and body is not None:
            data[key] = body

    return route.request_model.model_validate(data)


def build_json_response(
    status: int,
    content: str | bytes,
    headers: dict[str, str] | None = None,
) -> httpx.Response:
    """Build a JSON response the SDK parses."""

    return httpx.Response(
        status_code=status,
        content=content,
        headers={"content-type": JSON_MEDIA_TYPE, **(headers or {})},
    )


def build_errors_response(
    status: int, errors: models.ClerkErrorsData, headers: dict[str, str] | None = None
) -> httpx.Response:
    """Build the `{"errors": [...]}` response Clerk returns for a failed request."""

    return build_json_response(status, utils.marshal_json(errors, models.ClerkErrorsData), headers)


def build_result_response(result: object) -> httpx.Response:
    """Build the response serving a service result in Clerk's field names."""

    return build_json_response(HTTPStatus.OK, to_json(result, by_alias=True))


class ClerkMockTransport(httpx.BaseTransport, httpx.AsyncBaseTransport):
    """Serve Clerk Backend API requests from a mock client's in-memory services."""

    def __init__(self, client: MockClerkClient) -> None:
        self.client = client

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        """Serve one synchronous SDK request."""

        request.read()
        resolved = self.resolve(request)

        if isinstance(resolved, httpx.Response):
            return resolved

        try:
            result = getattr(resolved.service, resolved.operation)(**resolved.arguments)
        except models.ClerkErrors as error:
            return build_errors_response(error.raw_response.status_code, error.data)

        return build_result_response(result)

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        """Serve one asynchronous SDK request through the service's `_async` method."""

        await request.aread()
        resolved = self.resolve(request)

        if isinstance(resolved, httpx.Response):
            return resolved

        try:
            operation = getattr(resolved.service, resolved.operation + ASYNC_METHOD_SUFFIX)
            result = await operation(**resolved.arguments)
        except models.ClerkErrors as error:
            return build_errors_response(error.raw_response.status_code, error.data)

        return build_result_response(result)

    def resolve(self, request: httpx.Request) -> httpx.Response | ResolvedOperation:
        """Return the fault response or the service operation that answers a recorded request."""

        self.client.requests.append(request)

        fault = next((fault for fault in self.client.faults if fault.matches(request)), None)

        if fault is not None:
            return self.serve_fault(fault, request)

        for route in CLERK_ROUTES:
            match = route.pattern.fullmatch(request.url.path)

            if route.method != request.method or match is None:
                continue

            return ResolvedOperation(
                service=getattr(self.client, route.service),
                operation=route.operation,
                arguments=route.bind(parse_request_model(route, request, match)),
            )

        raise UnroutedClerkRequestError(request.method, request.url.path)

    def serve_fault(self, fault: ClerkFault, request: httpx.Request) -> httpx.Response:
        """Consume one use of a fault and return its error response or raise its exception."""

        if fault.remaining is not None:
            fault.remaining -= 1

            if fault.remaining == 0:
                self.client.faults.remove(fault)

        if isinstance(fault, ClerkConnectionFault):
            raise fault.exception(
                f"Mocked Clerk fault for {request.method} {request.url.path}", request=request
            )

        return build_errors_response(fault.status, models.ClerkErrorsData(errors=fault.errors), fault.headers)
