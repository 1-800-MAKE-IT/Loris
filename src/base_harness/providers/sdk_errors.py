"""HTTP statuses of a failed model call, mapped once to catalogue errors for every SDK.

Contract
--------
Internal to ``providers``. Public names:
- ``error_for_status(status: int, message: str, *, provider_name) -> ModelError``, by status:
  - 401, 403 -> ``ModelAuthenticationError``;
  - 404 -> ``ModelNotFoundError``;
  - 408 -> ``ModelConnectionError``;
  - 429 -> ``ModelRateLimitError``;
  - 400, 413, 422, 431 -> ``ModelRequestInvalidError`` (the request is wrong);
  - 500 and above, or below 400 (an error inside a stream that began with HTTP 200) ->
    ``ModelOverloadedError``;
  - any other -> ``ModelError``: an unclassified API error.
- ``connection_error(message, *, provider_name) -> ModelConnectionError``: no response came.
- ``missing_reply_error(*, provider_name) -> ModelResponseInvalidError``: the stream held no
  reply at all.
- ``unreadable_reply_error(*, provider_name) -> ModelResponseInvalidError``: the stream held
  something that is not the format's JSON.

Every message is ``<provider name>: <text>`` and the details hold ``provider_name``.

This module knows no SDK: each format's caller reads the status from its own SDK's exception.
It does NOT raise, retry or log.
"""

from http import HTTPStatus
from typing import Final

from base_harness.errors import (
    ModelAuthenticationError,
    ModelConnectionError,
    ModelError,
    ModelNotFoundError,
    ModelOverloadedError,
    ModelRateLimitError,
    ModelRequestInvalidError,
    ModelResponseInvalidError,
)

_ERROR_TYPES: Final[dict[int, type[ModelError]]] = {
    HTTPStatus.UNAUTHORIZED: ModelAuthenticationError,
    HTTPStatus.FORBIDDEN: ModelAuthenticationError,
    HTTPStatus.NOT_FOUND: ModelNotFoundError,
    HTTPStatus.REQUEST_TIMEOUT: ModelConnectionError,
    HTTPStatus.TOO_MANY_REQUESTS: ModelRateLimitError,
    HTTPStatus.BAD_REQUEST: ModelRequestInvalidError,
    HTTPStatus.CONTENT_TOO_LARGE: ModelRequestInvalidError,
    HTTPStatus.UNPROCESSABLE_CONTENT: ModelRequestInvalidError,
    HTTPStatus.REQUEST_HEADER_FIELDS_TOO_LARGE: ModelRequestInvalidError,
}


# ---- An answered request ----


def error_for_status(status: int, message: str, *, provider_name: str) -> ModelError:
    """Return the catalogue error for a request that the server answered with ``status``."""
    is_server_failure = (
        status >= HTTPStatus.INTERNAL_SERVER_ERROR or status < HTTPStatus.BAD_REQUEST
    )
    error_type = ModelOverloadedError if is_server_failure else _ERROR_TYPES.get(status, ModelError)

    return error_type(f"{provider_name}: {message}", details={"provider_name": provider_name})


# ---- A request without an answer ----


def connection_error(message: str, *, provider_name: str) -> ModelConnectionError:
    """Return the error for a request that never got a response."""
    return ModelConnectionError(
        f"{provider_name}: {message}", details={"provider_name": provider_name}
    )


def missing_reply_error(*, provider_name: str) -> ModelResponseInvalidError:
    """Return the error for a stream that ended without any reply."""
    return ModelResponseInvalidError(
        f"{provider_name}: the reply held no message.", details={"provider_name": provider_name}
    )


def unreadable_reply_error(*, provider_name: str) -> ModelResponseInvalidError:
    """Return the error for a stream that the SDK could not decode."""
    return ModelResponseInvalidError(
        f"{provider_name}: the reply is not valid JSON.", details={"provider_name": provider_name}
    )
